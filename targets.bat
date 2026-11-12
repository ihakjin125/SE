@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
if not exist logs mkdir logs
python -m pcrm targets > logs\targets.txt 2>&1
python -m pcrm actions >> logs\targets.txt 2>&1
type logs\targets.txt
echo.
echo 아무 키나 누르면 닫힙니다.
pause >nul
