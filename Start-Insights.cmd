@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PY=backend\.venv\Scripts\python.exe"
if not exist "%PY%" goto setup
if exist "frontend\dist\index.html" goto launch
:setup
call Install-Insights.cmd
if errorlevel 1 exit /b 1
:launch
set "OPEN=--open"
if defined INSIGHTS_UNATTENDED set "OPEN="
"%PY%" backend\local_preview.py %OPEN%
if not errorlevel 1 exit /b 0
echo Startup failed. Run Check-Insights.cmd or reinstall with Install-Insights.cmd.
if not defined INSIGHTS_UNATTENDED pause
exit /b 1
