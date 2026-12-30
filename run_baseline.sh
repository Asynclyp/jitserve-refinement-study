#!/usr/bin/env bash
# Baseline: JITServe against vLLM's default scheduling, at one or more loads.
#
#   bash run_baseline.sh                            # both systems at 6 requests/s
#   RATES="6.0 4.5 3.0" bash run_baseline.sh        # several loads
#   POLICIES="vllm jitserve" bash run_baseline.sh   # the other order
#   REHEARSE=1 NUM_PROMPTS=300 MODEL=/tmp/sim-llama bash run_baseline.sh   # no GPU
#
# It runs JITServe's own load-sweep script, scripts/e2e/benchmark_rps.sh, with the
# settings below. README.md explains them. Each run's exact script and its difference
# from the original are saved next to the results.
set -euo pipefail
{   # read the whole script first, so that editing it can't disturb a running one
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

POLICIES="${POLICIES:-jitserve vllm}"
export RATES="${RATES:-6.0}"
NUM_PROMPTS="${NUM_PROMPTS:-3000}"
MODEL="${MODEL:-meta-llama/Llama-3.1-8B-Instruct}"
TRACE_SEED="${TRACE_SEED:-0}"
export REAL_PROMPTS="${REAL_PROMPTS:-1}"   # 1: send the dataset's own prompts
REHEARSE="${REHEARSE:-0}"                  # 1: simulated GPU, to test the setup only
OUT="${OUT:-$HERE/results/raw/$(date +%Y%m%d-%H%M%S)}"
[[ "$OUT" == /* ]] || OUT="$PWD/$OUT"   # before changing directory below
export VLLM_NO_USAGE_STATS=1

cd "$HERE/JITServe"
if [[ -z "${VIRTUAL_ENV:-}" ]]; then source .venv/bin/activate; fi
if ! grep -q -- --stream-final-only jitserve/server.py; then
    echo "The streaming patch is missing. Run setup.sh first." >&2; exit 1
fi
if curl -s -o /dev/null localhost:8000/health; then
    echo "Port 8000 is already serving. Stop that server first." >&2; exit 1
fi
# Every unfinished request holds a connection open, and hundreds can be waiting.
ulimit -n 65536 2>/dev/null || ulimit -n "$(ulimit -Hn)"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"

# create_trace.py shuffles without a seed but reuses an existing file, so make the
# file first with a fixed seed. Every run then gets the same requests.
trace="traces/lmsys_num_prompts_${NUM_PROMPTS}_request_ratio_1.0_1.0_1.0.json"
rm -f "$trace"
python3 - "$TRACE_SEED" "$NUM_PROMPTS" <<'PY'
import random, runpy, sys
seed, num_prompts = int(sys.argv[1]), sys.argv[2]
random.seed(seed)
sys.argv = ["create_trace.py", "--request_ratio", "1,1,1", "--num_prompts", num_prompts]
runpy.run_path("benchmark/trace/tools/create_trace.py", run_name="__main__")
PY

script="$OUT/benchmark_rps.sh"
server="python3 -m jitserve.server"
[[ "$REHEARSE" == 1 ]] && server="python3 $HERE/rehearsal/sim_server.py"
edits=(-e "s|^policies=.*|policies=($POLICIES)|"
       -e "s|^num_prompts=.*|num_prompts=\"$NUM_PROMPTS\"|"
       -e "s|^output_dir=.*|output_dir=\"$OUT\"|"
       -e "s|^model=.*|model=\"$MODEL\"|"
       -e "s|python3 -m jitserve.server|$server --stream-final-only|"
       # Save one line per request, next to each client's log, and send requests at the
       # times in the Azure trace.
       -e "s|python3 \(benchmark/benchmark_scheduler[a-z_]*.py\)|TOTAL_PROMPTS=\"\$num_prompts\" DEEP_PROMPTS=\"\$num_deep_research\" TOTAL_RATE=\"\$rate\" python3 $HERE/tools/record_requests.py \"\${output_file%.log}.jsonl\" \1|"
       # The length predictor outlives the server and remembers prompts. Stop it after
       # each run, so that every run starts the same way.
       -e 's#^\( *\)echo "Cooling down (30s)..."$#\1pkill -f "^[^ ]*python[0-9.]* -m jitserve.request_analyzer.prediction" || true\n&#'
       # Stop at once if a client fails, instead of paying for the remaining runs.
       -e 's#^ *wait \$\(scheduler\|deepresearch\)_pid$#& || { echo "The \1 client failed. See its log."; kill $server_pid; exit 1; }#')
if [[ "$REHEARSE" == 1 ]]; then edits+=(-e "s|sleep 30|sleep 2|"); fi
sed "${edits[@]}" scripts/e2e/benchmark_rps.sh > "$script"
diff scripts/e2e/benchmark_rps.sh "$script" > "$OUT/benchmark_rps.diff" || true

{
    echo "date: $(date -u +%FT%TZ)"
    echo "study_commit: $(git -C "$HERE" rev-parse HEAD 2>/dev/null || echo unknown)"
    echo "jitserve_commit: $(git rev-parse HEAD 2>/dev/null || echo unknown)"
    echo "rehearsal: $REHEARSE"
    echo "policies: $POLICIES"
    echo "real_prompts: $REAL_PROMPTS"
    echo "arrivals: Azure LLM inference trace 2023, conversation  sha256: $(sha256sum "$HERE/traces/AzureLLMInferenceTrace_conv.csv" | cut -d' ' -f1)"
    echo "rates: $RATES  num_prompts: $NUM_PROMPTS  model: $MODEL"
    echo "cpu: $(lscpu | sed -n 's/^Model name: *//p' | head -1), $(nproc) CPUs"
    echo "open_file_limit: $(ulimit -n)"
    echo "trace_seed: $TRACE_SEED  trace_sha256: $(sha256sum "$trace" | cut -d' ' -f1)"
    nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv 2>/dev/null || echo "gpu: none"
    python3 -m pip freeze 2>/dev/null | grep -iE '^(torch|vllm|transformers|scikit-learn|quantile-forest|numpy)' || true
} | tee "$OUT/environment.txt"
cp "$trace" "$OUT/trace.json"
git diff > "$OUT/jitserve.diff"   # changes to JITServe's own code in this run

# Run in a separate process group and always end it, even on Ctrl-C or failure.
setsid bash "$script" > "$OUT/server.log" 2>&1 &
runner=$!
python3 "$HERE/tools/record_cpu.py" "$runner" > "$OUT/cpu.csv" &
samplers=($!)
trap 'kill -- "-$runner" 2>/dev/null || true; kill "${samplers[@]}" 2>/dev/null || true' EXIT
if command -v nvidia-smi > /dev/null; then
    nvidia-smi --query-gpu=timestamp,utilization.gpu,memory.used,power.draw,clocks.sm \
        --format=csv,noheader,nounits -l 1 > "$OUT/gpu.csv" &
    samplers+=($!)
fi
tail -n +1 -f --pid="$runner" "$OUT/server.log"
wait "$runner"
status=0
python3 "$HERE/tools/summarize.py" "$OUT" | tee "$OUT/summary.md" || status=$?
python3 "$HERE/tools/check_run.py" "$OUT" "$OUT/trace.json" | tee "$OUT/checks.txt" || status=$?
if grep -q '^FAIL' "$OUT/checks.txt"; then exit 10; fi   # run_all.sh carries on after 10
exit "$status"
}
