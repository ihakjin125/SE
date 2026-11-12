@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
if not exist logs mkdir logs
echo 실행 중인 PCRM을 멈추고, 선택한 탭을 허용한 뒤 모드 A로 다시 시작합니다.
python -m pcrm stop > logs\apply.txt 2>&1
python -m pcrm allow tab:canvas.yu.ac.kr tab:github.com >> logs\apply.txt 2>&1
python -m pcrm start --mode A >> logs\apply.txt 2>&1
type logs\apply.txt
timeout /t 5 >nul
