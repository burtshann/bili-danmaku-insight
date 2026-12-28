@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PY=backend\.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo Missing Python environment. Run Install-Insights.cmd first.
    goto fail
)
"%PY%" -m pip check
if errorlevel 1 goto fail
"%PY%" backend\local_preview.py --check
if errorlevel 1 goto fail
if not defined INSIGHTS_UNATTENDED pause
exit /b 0
:fail
if not defined INSIGHTS_UNATTENDED pause
exit /b 1
