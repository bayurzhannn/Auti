@echo off
setlocal
cd /d "%~dp0" || goto fail
if not exist ".venv\Scripts\python.exe" (
    echo Setting up NeuroStep. Python 3.11 or newer is required.
    python -m venv .venv || goto fail
)
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "from pathlib import Path as P; import sys; sys.exit(not P('.venv/installed.txt').exists() or P('requirements.txt').read_bytes()!=P('.venv/installed.txt').read_bytes())"
if errorlevel 1 (
    echo Installing packages for NeuroStep...
    "%PY%" -m pip install -r requirements.txt || goto fail
    copy /y /b requirements.txt ".venv\installed.txt" >nul
)
if /i "%~1"=="--paddle-sandbox" (
    "%PY%" serve.py --open --paddle-sandbox --port 8561
) else (
    "%PY%" serve.py --open
)
if not errorlevel 1 exit /b 0
:fail
echo Please check Python, your connection, and docs\README.md.
pause
exit /b 1
