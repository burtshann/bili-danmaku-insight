@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
if exist "backend\.venv\Scripts\python.exe" goto deps
py -3.12 -V >nul 2>&1
if errorlevel 1 goto fallback
py -3.12 -m venv backend\.venv
if errorlevel 1 goto fail
goto deps
:fallback
python -c "import sys; sys.exit(sys.version_info < (3,11))" >nul 2>&1
if errorlevel 1 (
    echo Install Python 3.12 x64 from python.org and enable Add Python to PATH.
    goto fail
)
python -m venv backend\.venv
if errorlevel 1 goto fail
:deps
set "PY=backend\.venv\Scripts\python.exe"
"%PY%" -m pip install -r backend\requirements.txt
if errorlevel 1 goto fail
if exist "frontend\package.json" (
    call npm.cmd --prefix frontend ci
    if errorlevel 1 goto fail
    call npm.cmd --prefix frontend run build -- --mode localpreview
    if errorlevel 1 goto fail
)
"%PY%" backend\local_preview.py --check
if errorlevel 1 goto fail
echo Setup complete. Use Start-Insights.cmd to open the dashboard.
exit /b 0
:fail
echo Setup failed. Check Python, internet access and folder permissions, then retry.
if not defined INSIGHTS_UNATTENDED pause
exit /b 1
