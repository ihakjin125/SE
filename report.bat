@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
if not exist logs mkdir logs
echo 수집 현황과 모델을 확인합니다 (관리 화면은 그대로 켜두세요, 1분 정도).
python -m pcrm report > logs\report.txt 2>&1
python -m pcrm train > logs\train.txt 2>&1
echo 끝났습니다.
timeout /t 5 >nul
