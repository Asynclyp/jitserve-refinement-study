#!/usr/bin/env bash
# The whole baseline on one GPU: 8 runs, about 2.5 hours. Keep it on one machine.
#
#   bash run_all.sh pilot   # 1 short run of each system, to check the settings
#   bash run_all.sh         # 3 loads, then 6 requests/s again in the other order
#
# If a step fails, fix it and run this again. Finished steps are skipped.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
NAME="${NAME:-baseline}"

step() {   # name, then settings
    local out="results/raw/$NAME-$1"; shift
    if [[ -s "$out/checks.txt" ]] && ! grep -q '^FAIL' "$out/checks.txt"; then
        echo "Already done: $out"; return
    fi
    rm -rf "$out"
    env "$@" OUT="$out" bash run_baseline.sh
}

if [[ "${1:-}" == pilot ]]; then
    step pilot RATES=3.0 NUM_PROMPTS=300
    exit
fi
step rps6-a RATES=6.0 POLICIES="jitserve vllm"
step rps4.5 RATES=4.5 POLICIES="vllm jitserve"
step rps3 RATES=3.0 POLICIES="jitserve vllm"
step rps6-b RATES=6.0 POLICIES="vllm jitserve"
