@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
"backend\.venv\Scripts\python.exe" "backend\local_preview.py" --open
if errorlevel 1 pause
