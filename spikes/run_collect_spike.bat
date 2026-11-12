@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 수집 방식 비교 중입니다 (약 1분). 창을 닫지 말고 기다려 주세요.
python collect_spike.py
echo.
echo 끝났습니다. 아무 키나 누르면 창이 닫힙니다.
pause >nul
