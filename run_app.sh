#!/usr/bin/env bash
# FrankenFields launcher (macOS / Linux): installs on first run, then opens the app in your browser.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${PORT:-8501}"
if ! command -v uv >/dev/null 2>&1; then
  echo "Installing uv (Python package manager)..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi
if [ ! -x "$ROOT/.venv/bin/streamlit" ]; then
  echo "First run: setting up Python 3.12 and dependencies (a few minutes)..."
  uv venv "$ROOT/.venv" --python 3.12
  uv pip install --python "$ROOT/.venv/bin/python" -e "$ROOT[tabpfn]"
fi
echo "Starting FrankenFields at http://localhost:$PORT"
( sleep 4; command -v open >/dev/null && open "http://localhost:$PORT" || xdg-open "http://localhost:$PORT" >/dev/null 2>&1 || true ) &
exec "$ROOT/.venv/bin/streamlit" run "$ROOT/app/streamlit_app.py" --server.port "$PORT" --server.headless true
