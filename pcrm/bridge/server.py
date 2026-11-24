# ==============================================================================
# 최초 작성자 : 이학진 (22212050)
# 최초 작성일 : 2026-11-12
# 최종 변경일 : 2026-11-12
# 목적       : U-02 연결 브리지(C-04) 앱 쪽 서버: 확장과 탭 목록·명령 중계
# 개정 이력  :
#   2026-11-12 ver.01 최초 작성 (관찰 모드)
# ==============================================================================
"""C-04 연결 브리지의 앱 쪽 (클라이언트-서버 모델의 서버, U-02).

Native Messaging 호스트(`pcrm.bridge.host`)가 named pipe로 접속해 확장의 메시지를 중계한다.
- 확장이 보낸 최신 탭 목록을 `TabState`로 보관 (FR-04)
- `send()`로 명령을 보내고 같은 req_id의 결과를 기다림 (I-06)
- 연결이 끊기면 `connected=False`가 되고 탭 명령은 즉시 실패로 돌려준다 (FR-18)
접속은 같은 사용자만 읽을 수 있는 키 파일의 authkey로 인증한다.
"""
from __future__ import annotations

import itertools
import logging
import secrets
import threading
from multiprocessing.connection import Connection, Listener
from pathlib import Path

from pcrm.bridge.protocol import decode, encode
from pcrm.model import TabInfo, TabState

log = logging.getLogger(__name__)


def load_or_create_key(path: Path) -> bytes:
    if path.exists():
        return path.read_bytes()
    key = secrets.token_bytes(32)
    path.write_bytes(key)
    return key


class BridgeServer:
    def __init__(self, address: str, authkey: bytes, family: str | None = None) -> None:
        self._listener = Listener(address, family=family, authkey=authkey)
        self.address = self._listener.address
        self._lock = threading.Lock()
        self._conn: Connection | None = None
        self._state = TabState()
        self._waiters: dict[int, tuple[threading.Event, list]] = {}
        self._ids = itertools.count(1)
        self._stopped = False
        self.on_event = None   # 탭 이벤트 콜백 (복귀 지연 측정용, 이후 단계에서 사용)

    def start(self) -> None:
        threading.Thread(target=self._accept_loop, name="bridge-accept", daemon=True).start()

    def stop(self) -> None:
        self._stopped = True
        with self._lock:
            conn, self._conn = self._conn, None
        if conn:
            conn.close()
        try:
            self._listener.close()
        except OSError:
            pass

    # ---- 조회 ----
    def state(self) -> TabState:
        with self._lock:
            return self._state

    def is_connected(self) -> bool:
        return self.state().connected

    # ---- 명령 (I-06) ----
    def send(self, cmd: dict, timeout: float = 3.0) -> dict:
        with self._lock:
            conn = self._conn
        if conn is None or not self._state.connected:
            return {"ok": False, "error": "bridge disconnected"}
        req_id = next(self._ids)
        ev, box = threading.Event(), []
        self._waiters[req_id] = (ev, box)
        try:
            conn.send_bytes(encode({**cmd, "req_id": req_id}))
        except OSError as e:
            self._waiters.pop(req_id, None)
            return {"ok": False, "error": f"send failed: {e}"}
        if not ev.wait(timeout):
            self._waiters.pop(req_id, None)
            return {"ok": False, "error": "timeout"}
        return box[0]

    # ---- 내부 ----
    def _accept_loop(self) -> None:
        while not self._stopped:
            try:
                conn = self._listener.accept()
            except Exception as e:   # 인증 실패·종료 등
                if self._stopped:
                    return
                log.warning("bridge accept failed: %r", e)
                continue
            log.info("bridge connected")
            with self._lock:
                old, self._conn = self._conn, conn
            if old:
                old.close()
            threading.Thread(target=self._recv_loop, args=(conn,), name="bridge-recv",
                             daemon=True).start()

    def _recv_loop(self, conn: Connection) -> None:
        try:
            conn.send_bytes(encode({"type": "get_tabs"}))
            while True:
                self._handle(decode(conn.recv_bytes()))
        except (EOFError, OSError):
            pass
        except Exception:
            log.exception("bridge receive error")
        finally:
            conn.close()
            with self._lock:
                if self._conn is conn:
                    self._conn = None
                    self._state = TabState(connected=False)
            for ev, box in list(self._waiters.values()):
                box.append({"ok": False, "error": "bridge disconnected"})
                ev.set()
            self._waiters.clear()
            log.info("bridge disconnected")

    def _handle(self, msg: dict) -> None:
        t = msg.get("type")
        if t == "host_bye":      # 브라우저가 닫혀 호스트가 종료됨
            raise EOFError
        if t == "tabs":
            tabs = tuple(TabInfo.from_msg(d) for d in msg.get("tabs", []))
            with self._lock:
                self._state = TabState(tabs, msg.get("focused_window"), True)
        elif "req_id" in msg and msg["req_id"] in self._waiters:
            ev, box = self._waiters.pop(msg["req_id"])
            box.append(msg)
            ev.set()
        elif t == "event" and self.on_event:
            self.on_event(msg)
