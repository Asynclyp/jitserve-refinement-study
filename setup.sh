#!/usr/bin/env bash
# Get JITServe at the version this repo points to, add the streaming option and
# install it.
#
#   bash setup.sh
#
# Needs uv (https://docs.astral.sh/uv/) and a CUDA 12 machine. The model is gated, so
# log in first with `huggingface-cli login`. SKIP_INSTALL=1 only gets the code.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

# JITServe is a git submodule. This stops with an error, and changes nothing, if
# local edits in JITServe/ are in the way of a new version.
git submodule update --init JITServe
cd JITServe
patch=../patches/stream-final-only.patch
if git apply --reverse --check "$patch" 2>/dev/null; then
    echo "The streaming patch is already applied."
else
    git apply "$patch"
    echo "Applied the streaming patch."
fi
[[ "${SKIP_INSTALL:-0}" == 1 ]] && exit 0

bash scripts/setup_vllm.sh
source .venv/bin/activate
# Newer pyarrow needs NumPy 2, but this vLLM needs NumPy 1. Without the limit, the
# benchmark client fails to start.
uv pip install psutil pandas "pyarrow<20"
python -c "import datasets, pandas, psutil, vllm, jitserve; print('Install OK')"
python assets/download_qrf.py
