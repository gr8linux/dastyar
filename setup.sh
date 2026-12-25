#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if ! command -v ollama >/dev/null; then
  echo 'Install Ollama first: https://ollama.com/download/linux' >&2
  exit 1
fi
if ! curl --noproxy '*' -fsS http://127.0.0.1:11434/api/tags >/dev/null; then
  echo 'Start Ollama locally (ollama serve), then rerun setup.sh.' >&2
  exit 1
fi
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python download_models.py "${DASTYAR_STT:-small}"
OLLAMA_HOST=127.0.0.1:11434 ollama pull "${DASTYAR_LLM:-qwen3:1.7b}"
echo 'Setup complete. Run: .venv/bin/python dastyar.py voice'
