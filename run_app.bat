@echo off
REM FrankenFields launcher (Windows): installs on first run, then opens the app in your browser.
cd /d "%~dp0"
where uv >nul 2>nul || powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
if not exist ".venv\Scripts\streamlit.exe" (
  uv venv .venv --python 3.12
  uv pip install --python .venv\Scripts\python.exe -e ".[tabpfn]"
)
start "" http://localhost:8501
.venv\Scripts\streamlit.exe run app\streamlit_app.py --server.port 8501 --server.headless true
