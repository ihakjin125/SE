"""실행 환경 경로. 모든 데이터는 사용자 로컬 폴더에만 둔다 (NFR-04, 과제 3 2.4.8)."""
from __future__ import annotations

import os
from pathlib import Path

PIPE_ADDRESS = r"\\.\pipe\pcrm"          # 앱 ↔ Native Messaging 호스트 (같은 사용자만)
HOST_NAME = "com.pcrm.host"
EXTENSION_ID = "ggoiiidnejphoafgmbjkolnbjdhhecmg"  # extension/manifest.json의 key로 고정
COLLECT_INTERVAL_S = 2.0                  # FR-01
RECORD_INTERVAL_S = 10.0                  # 자원 표본 저장 주기 (평가 주기 FR-12와 같게)


def data_dir() -> Path:
    base = os.environ.get("PCRM_DATA_DIR") or os.path.join(
        os.environ.get("LOCALAPPDATA", str(Path.home() / ".local" / "share")), "pcrm")
    p = Path(base)
    p.mkdir(parents=True, exist_ok=True)
    return p


def db_path() -> Path:
    return data_dir() / "pcrm.db"


def key_path() -> Path:
    return data_dir() / "bridge.key"


def pid_path() -> Path:
    return data_dir() / "observer.pid"


def status_path() -> Path:
    return data_dir() / "status.json"


def log_path() -> Path:
    return data_dir() / "pcrm.log"
