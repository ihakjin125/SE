@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
if not exist logs mkdir logs
echo [1/3] 관리 화면 패키지 설치 (PySide6, 처음 한 번은 1~2분)
python -m pip install -q -r requirements-dev.txt
echo [2/3] 단위 시험 (결과: logs\test_windows.txt)
python -m pytest -v > logs\test_windows.txt 2>&1
type logs\test_windows.txt | findstr /R "passed failed error"
echo [3/3] 관리 화면 실행 (백그라운드 PCRM은 화면이 넘겨받습니다)
call PCRM.bat
timeout /t 5 >nul
