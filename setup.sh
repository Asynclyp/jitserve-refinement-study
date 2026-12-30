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
# The download script hides its own errors, so load the length predictor to be sure.
predictor=0_qrf_lmsys_chat_llama3_8b.pkl
if [[ ! -s assets/qrf/qrf_model/$predictor || ! -s assets/qrf/qrf_vectorizer/$predictor ]]; then
    python assets/download_qrf.py
fi
python - <<'PY' || { echo "The length predictor is missing or can't be loaded." >&2; exit 1; }
from jitserve.request_analyzer import prediction as p
p.load_model(p.DEFAULT_MODEL_PATH, p.DEFAULT_TOKENIZER_PATH)
print("Length predictor OK")
PY
