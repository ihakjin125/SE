@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
if not exist logs mkdir logs
echo 요구사항 시험을 합니다. 관리 화면(PCRM)은 켜 둔 채로 평소처럼 쓰세요.
echo 약 11분 걸립니다. 이 창은 닫지 마세요.
python -m pcrm acceptance > logs\acceptance.txt 2>&1
python -m pytest -v -p no:cacheprovider > logs\test_windows_tc.txt 2>&1
echo 끝났습니다.
timeout /t 5 >nul
