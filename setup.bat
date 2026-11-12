@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
if not exist logs mkdir logs
echo [1/3] 필요한 패키지 설치
python -m pip install -q -r requirements-dev.txt
echo [2/3] 단위 시험 실행 (결과: logs\test_windows.txt)
python -m pytest -v > logs\test_windows.txt 2>&1
type logs\test_windows.txt | findstr /R "passed failed error"
echo [3/3] Edge 연결 프로그램 등록
python -m pcrm install-host > logs\install_host.txt 2>&1
type logs\install_host.txt
echo.
echo 완료. 아무 키나 누르면 닫힙니다.
pause >nul
