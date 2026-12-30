#!/usr/bin/env bash
# The whole baseline on one GPU: 8 runs, about 3 to 4 hours. Keep it on one machine.
#
#   bash run_all.sh pilot   # 1 short run of each system, to check the settings
#   bash run_all.sh         # 3 loads, then 6 requests/s again in the other order
#
# If a check fails, the remaining steps still run, and the failed ones are listed at the
# end. A crash stops everything. Run this again to repeat what failed: finished steps are
# skipped, and the files of a failed one are kept in a renamed folder.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
NAME="${NAME:-baseline}"
failed=()

step() {   # name, then settings
    local out="results/raw/$NAME-$1"; shift
    if [[ -s "$out/checks.txt" ]] && ! grep -q '^FAIL' "$out/checks.txt"; then
        echo "Already done: $out"; return
    fi
    if [[ -e "$out" ]]; then mv "$out" "$out-failed-$(date +%Y%m%d-%H%M%S)"; fi
    local status=0
    env "$@" OUT="$out" bash run_baseline.sh || status=$?
    if [[ "$status" == 10 ]]; then
        failed+=("$out")
    elif [[ "$status" != 0 ]]; then
        echo "Stopped: $out crashed. Its files are kept." >&2; exit "$status"
    fi
}

finish() {
    if [[ ${#failed[@]} -gt 0 ]]; then
        printf 'Some checks failed. See checks.txt in: %s\n' "${failed[@]}" >&2; exit 1
    fi
    exit 0
}

if [[ "${1:-}" == pilot ]]; then
    step pilot RATES=3.0 NUM_PROMPTS=300
    finish
fi
step rps6-a RATES=6.0 POLICIES="jitserve vllm"
step rps4.5 RATES=4.5 POLICIES="vllm jitserve"
step rps3 RATES=3.0 POLICIES="jitserve vllm"
step rps6-b RATES=6.0 POLICIES="vllm jitserve"
finish
