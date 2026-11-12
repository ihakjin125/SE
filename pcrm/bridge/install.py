"""Native Messaging 호스트를 현재 사용자(HKCU)로 Edge에 등록·해제한다. 관리자 권한 불필요."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from pcrm import config

REG = rf"Software\Microsoft\Edge\NativeMessagingHosts\{config.HOST_NAME}"
SPIKE_REG = r"Software\Microsoft\Edge\NativeMessagingHosts\com.pcrm.spike"
REPO_ROOT = Path(__file__).resolve().parents[2]


def install() -> list[str]:
    import winreg
    d = config.data_dir()
    bat = d / "pcrm_host.bat"
    manifest = d / f"{config.HOST_NAME}.json"
    # Edge가 실행하는 환경에는 PATH·작업 폴더가 다를 수 있어 절대 경로를 박아 둔다.
    bat.write_text(
        "@echo off\r\n"
        f'set "PYTHONPATH={REPO_ROOT}"\r\n'
        f'"{sys.executable}" -u -m pcrm.bridge.host %*\r\n', encoding="mbcs")
    manifest.write_text(json.dumps({
        "name": config.HOST_NAME, "description": "PCRM native messaging host",
        "path": str(bat), "type": "stdio",
        "allowed_origins": [f"chrome-extension://{config.EXTENSION_ID}/"],
    }, indent=2), encoding="utf-8")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG) as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, str(manifest))
    notes = [f"호스트 등록: HKCU\\{REG}", f"  실행 파일: {bat}"]
    try:   # 기술 검증용 호스트는 더 이상 쓰지 않으므로 정리
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, SPIKE_REG)
        notes.append("검증용 호스트(com.pcrm.spike) 등록 해제")
    except FileNotFoundError:
        pass
    return notes


def uninstall() -> list[str]:
    import winreg
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG)
        return ["호스트 등록 해제"]
    except FileNotFoundError:
        return ["등록되어 있지 않음"]
