"""Native Messaging 호스트를 현재 사용자(HKCU)로 Edge에 등록한다. 관리자 권한 불필요.

python setup_edge_host.py            등록
python setup_edge_host.py --remove   등록 해제
"""
import json
import sys
import winreg
from pathlib import Path

NAME = "com.pcrm.spike"
EXT_ID = "ggoiiidnejphoafgmbjkolnbjdhhecmg"  # manifest.json의 key에서 계산한 고정 ID
REG = rf"Software\Microsoft\Edge\NativeMessagingHosts\{NAME}"

here = Path(__file__).resolve().parent
host_dir = here / "host"
bat = host_dir / "host.bat"
manifest = host_dir / f"{NAME}.json"

if "--remove" in sys.argv:
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG)
        print("등록 해제 완료")
    except FileNotFoundError:
        print("등록되어 있지 않음")
    sys.exit(0)

# Edge는 PATH를 모를 수 있으므로 지금 실행 중인 python의 절대 경로를 박아 둔다.
bat.write_text(f'@echo off\r\n"{sys.executable}" -u "{host_dir / "host.py"}" %*\r\n',
               encoding="mbcs")
manifest.write_text(json.dumps({
    "name": NAME,
    "description": "PCRM spike host",
    "path": str(bat),
    "type": "stdio",
    "allowed_origins": [f"chrome-extension://{EXT_ID}/"],
}, indent=2), encoding="utf-8")
with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG) as k:
    winreg.SetValueEx(k, "", 0, winreg.REG_SZ, str(manifest))

print("등록 완료")
print("  레지스트리 : HKCU\\" + REG)
print("  호스트     :", bat)
print("  확장 ID    :", EXT_ID)
print("  확장 폴더  :", here / "extension")
