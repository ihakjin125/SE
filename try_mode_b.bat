@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
if not exist logs mkdir logs
rem 모드 A로 쌓인 판단 기록을 먼저 저장 (비교용)
python -m pcrm status > logs\before_b.txt 2>&1
python -m pcrm actions -n 50 >> logs\before_b.txt 2>&1
python -m pcrm stop >nul 2>&1
echo ============================================================
echo  모드 B(고정 규칙) 실행 - 허용한 대상만 실제로 조절합니다.
echo  10초마다 상태가 찍히고, 조치가 있으면 "→" 줄이 나옵니다.
echo  끝내려면 Enter (Ctrl+C는 쓰지 마세요)
echo ============================================================
python -m pcrm run --mode B --scenario try_b --enter-to-stop
python -m pcrm actions -n 30 > logs\after_b.txt 2>&1
echo.
echo 종료했습니다. 다시 모드 A로 백그라운드 실행합니다.
python -m pcrm start --mode A
timeout /t 5 >nul
