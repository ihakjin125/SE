@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
if not exist logs mkdir logs
python -m pcrm status > logs\status.txt 2>&1
type logs\status.txt
echo.
echo 아무 키나 누르면 닫힙니다.
pause >nul
