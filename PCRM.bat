@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
where pythonw >nul 2>&1
if %errorlevel%==0 (
  start "" pythonw -m pcrm gui
) else (
  start "" python -m pcrm gui
)
