"""C-04 연결 브리지의 중계 프로세스 (Native Messaging 호스트, 과제 3 2.4.8 `pcrm_host`).

Edge가 확장 연결 시 이 프로그램을 실행한다. 표준 입출력(확장) ↔ named pipe(데스크톱 앱)를
그대로 중계할 뿐 판단은 하지 않는다. 앱이 꺼져 있으면 2초마다 다시 접속을 시도하고,
그동안 확장에서 온 메시지는 버린다(탭 제어는 앱이 연결되어야만 가능, FR-18).
표준 출력은 메시지 전용이므로 print를 쓰지 않는다.
"""
from __future__ import annotations

import logging
import sys
import threading
import time
from multiprocessing.connection import Client, Connection
from pathlib import Path
from typing import BinaryIO

from pcrm.bridge.protocol import decode, encode, read_msg, write_msg

log = logging.getLogger("pcrm.host")


class Relay:
    def __init__(self, out: BinaryIO, address: str, key_file: Path,
                 family: str | None = None, retry_s: float = 2.0) -> None:
        self._out = out
        self._out_lock = threading.Lock()
        self._address, self._key_file, self._family = address, key_file, family
        self._retry_s = retry_s
        self._conn: Connection | None = None
        self._lock = threading.Lock()
        self._done = threading.Event()

    def to_browser(self, msg: dict) -> None:
        with self._out_lock:
            write_msg(self._out, msg)

    def to_app(self, msg: dict) -> bool:
        with self._lock:
            conn = self._conn
        if conn is None:
            return False
        try:
            conn.send_bytes(encode(msg))
            return True
        except OSError:
            return False

    def connect_loop(self) -> None:
        while not self._done.is_set():
            try:
                key = self._key_file.read_bytes()
                conn = Client(self._address, family=self._family, authkey=key)
            except (OSError, EOFError) as e:
                log.debug("app not reachable: %r", e)
                self._done.wait(self._retry_s)
                continue
            except Exception as e:   # 인증 실패 등
                log.warning("app connect failed: %r", e)
                self._done.wait(self._retry_s)
                continue
            log.info("connected to app")
            with self._lock:
                self._conn = conn
            try:
                while True:
                    self.to_browser(decode(conn.recv_bytes()))
            except (EOFError, OSError):
                log.info("app disconnected")
            finally:
                with self._lock:
                    self._conn = None
                conn.close()

    def run(self, inp: BinaryIO) -> None:
        threading.Thread(target=self.connect_loop, name="host-connect", daemon=True).start()
        try:
            while True:
                msg = read_msg(inp)
                if msg is None:
                    break   # 브라우저가 연결을 닫음
                self.to_app(msg)
        finally:
            self._done.set()
            self.to_app({"type": "host_bye"})   # 앱이 바로 '연결 끊김'으로 처리하도록 알림


def main() -> None:
    from pcrm import config
    logging.basicConfig(filename=config.data_dir() / "host.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    log.info("host start args=%s", sys.argv[1:])
    Relay(sys.stdout.buffer, config.PIPE_ADDRESS, config.key_path()).run(sys.stdin.buffer)
    log.info("host exit")
    time.sleep(0.1)


if __name__ == "__main__":
    main()
