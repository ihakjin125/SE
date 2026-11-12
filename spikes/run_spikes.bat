@echo off
chcp 65001 >nul
cd /d "%~dp0"

set PY=
python -c "import psutil" >nul 2>&1 && set PY=python
if not defined PY if exist "%USERPROFILE%\anaconda3\python.exe" set PY="%USERPROFILE%\anaconda3\python.exe"
if not defined PY (
  echo [오류] psutil이 설치된 Python을 찾지 못했습니다.
  pause
  exit /b 1
)

echo === 1/2 Windows API 검증 (약 20초) ===
%PY% win_api_spike.py
echo.
echo === 2/2 Edge 연결 호스트 등록 ===
%PY% edge\setup_edge_host.py
echo.
echo 다음: Edge에서 edge://extensions 열기 → 개발자 모드 켜기 → 압축 풀린 확장 로드
echo       → %~dp0edge\extension 폴더 선택. 탭을 3개 이상 열어 두세요.
pause
