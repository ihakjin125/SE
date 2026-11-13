@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
if not exist logs mkdir logs
echo [1/4] PCRM 잠시 중지
python -m pcrm stop
echo [2/4] 패키지 설치 (scikit-learn, 처음 한 번은 1~2분 걸릴 수 있음)
python -m pip install -q -r requirements-dev.txt
echo [3/4] 단위 시험 (결과: logs\test_windows.txt)
python -m pytest -v > logs\test_windows.txt 2>&1
type logs\test_windows.txt | findstr /R "passed failed error"
echo [4/4] 재사용 예측 모델 학습 (결과: logs\train.txt)
python -m pcrm train > logs\train.txt 2>&1
type logs\train.txt
python -m pcrm start --mode A
echo.
echo 끝났습니다. 아무 키나 누르면 닫힙니다.
pause >nul
