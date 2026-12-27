@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist "backend\.venv\Scripts\python.exe" exit /b 0
"backend\.venv\Scripts\python.exe" backend\local_preview.py --stop
if not errorlevel 1 exit /b 0
if not defined INSIGHTS_UNATTENDED pause
exit /b 1
