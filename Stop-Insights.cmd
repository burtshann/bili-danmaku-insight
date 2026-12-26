@echo off
setlocal
cd /d "%~dp0"
"backend\.venv\Scripts\python.exe" "backend\local_preview.py" --stop
if errorlevel 1 pause
