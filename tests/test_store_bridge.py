"""C-08 저장소, U-02 연결 브리지, 관찰 파이프라인 시험."""
from __future__ import annotations

import io
import os
import secrets
import sys
import tempfile
import threading
import time

import pytest

from pcrm.app import Observer
from pcrm.bridge.host import Relay
from pcrm.bridge.protocol import read_msg, write_msg
from pcrm.bridge.server import BridgeServer
from pcrm.model import Kind, Protection, Target, TabState, UsageEvent
from pcrm.observe.collector import ResourceCollector
from pcrm.observe.registry import TargetRegistry
from pcrm.store.db import Store
from tests.fakes import FakeClock, FakeSource


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db")
    yield s
    s.close()


# ---- 저장소 ----
def test_store_targets_and_protection(store):
    """UT-08-1 (FR-08, FR-09): 대상 등록은 보호 상태, 허용으로 바꾸면 다시 읽을 때 유지."""
    store.add_targets([Target("app:a.exe", Kind.APP, "a.exe")], 1.0)
    store.add_targets([Target("app:a.exe", Kind.APP, "a.exe")], 2.0)   # 중복 무시
    store.flush()
    assert store.protections() == {"app:a.exe": Protection.PROTECTED}
    store.set_protection("app:a.exe", Protection.ALLOWED); store.flush()
    assert store.protections() == {"app:a.exe": Protection.ALLOWED}


def test_store_usage_and_reset(store):
    """UT-08-2 (FR-20, NFR-04): 사용 이벤트 저장·집계, 초기화하면 이력만 지워진다."""
    store.add_targets([Target("app:a.exe", Kind.APP, "a.exe")], 1.0)
    store.record_usage([(10.0, "app:a.exe", UsageEvent.ACTIVATE),
                        (20.0, "app:a.exe", UsageEvent.DEACTIVATE),
                        (30.0, "app:a.exe", UsageEvent.ACTIVATE)])
    store.record_resource(10.0, 5.0, 60.0, 4000.0)
    store.flush()
    assert store.usage_summary(0) == [("app:a.exe", 2)]
    assert store.counts()["resource_samples"] == 1
    assert store.last_active_times() == {"app:a.exe": 30.0}
    store.reset_history(); store.flush()
    c = store.counts()
    assert c["usage_events"] == 0 and c["resource_samples"] == 0 and c["targets"] == 1


def test_store_writer_survives_bad_write(store):
    """UT-08-3: 잘못된 쓰기가 있어도 기록 스레드는 계속 동작하고 오류는 flush에서 보고된다."""
    store._submit(lambda c: c.execute("INSERT INTO nope VALUES (1)"))
    with pytest.raises(Exception):
        store.flush()
    store.record_resource(1.0, 1.0, 1.0, 1.0); store.flush()
    assert store.counts()["resource_samples"] == 1


# ---- 메시지 형식 ----
def test_native_message_framing():
    """UT-02-1 (I-06): 4바이트 길이 + UTF-8 JSON, 한글 포함 왕복."""
    buf = io.BytesIO()
    write_msg(buf, {"type": "tabs", "host": "네이버.com"})
    buf.seek(0)
    assert read_msg(buf) == {"type": "tabs", "host": "네이버.com"}
    assert read_msg(buf) is None


# ---- 브리지: 서버 ↔ 호스트 중계 (Linux에서는 AF_UNIX로 같은 코드 경로를 시험) ----
class FakeBrowser:
    """확장 역할: 호스트의 stdin으로 메시지를 넣고 stdout으로 나오는 메시지를 읽는다."""

    def __init__(self) -> None:
        r1, w1 = os.pipe(); r2, w2 = os.pipe()
        self.to_host = os.fdopen(w1, "wb"); self.host_in = os.fdopen(r1, "rb")
        self.host_out = os.fdopen(w2, "wb"); self.from_host = os.fdopen(r2, "rb")

    def send(self, msg: dict) -> None:
        write_msg(self.to_host, msg)

    def recv(self) -> dict | None:
        return read_msg(self.from_host)


def wait_for(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def pipe_address() -> tuple[str, str]:
    """Windows에서는 실제와 같은 named pipe, 그 밖에서는 AF_UNIX로 같은 코드 경로를 시험한다."""
    if sys.platform == "win32":
        return rf"\\.\pipe\pcrm-test-{secrets.token_hex(4)}", "AF_PIPE"
    return os.path.join(tempfile.mkdtemp(), "pcrm.sock"), "AF_UNIX"


def test_bridge_relay_end_to_end(tmp_path):
    """UT-02-2 (FR-04, FR-18, I-06): 탭 목록 수신, 명령 왕복, 연결 끊김 시 즉시 실패."""
    key = secrets.token_bytes(32)
    key_file = tmp_path / "k"; key_file.write_bytes(key)
    addr, fam = pipe_address()
    server = BridgeServer(addr, key, family=fam); server.start()
    br = FakeBrowser()
    relay = Relay(br.host_out, addr, key_file, family=fam, retry_s=0.1)
    t = threading.Thread(target=relay.run, args=(br.host_in,), daemon=True); t.start()

    assert br.recv() == {"type": "get_tabs"}          # 서버가 접속 직후 탭 목록 요청
    br.send({"type": "tabs", "focused_window": 7, "tabs": [
        {"tab_id": 1, "window_id": 7, "host": "github.com", "active": True,
         "audible": False, "pinned": False, "discarded": False}]})
    assert wait_for(server.is_connected)
    st = server.state()
    assert st.focused_window == 7 and st.tabs[0].host == "github.com"

    result = {}
    th = threading.Thread(target=lambda: result.update(server.send({"type": "discard", "tab_id": 1})))
    th.start()
    cmd = br.recv()
    assert cmd["type"] == "discard" and cmd["tab_id"] == 1
    br.send({"type": "discard_result", "req_id": cmd["req_id"], "ok": True, "new_tab_id": 9})
    th.join(3)
    assert result["ok"] and result["new_tab_id"] == 9

    br.to_host.close()                                 # 브라우저 종료 → 호스트 종료 → 연결 끊김
    t.join(3)
    assert wait_for(lambda: not server.is_connected())
    assert server.send({"type": "discard", "tab_id": 1}) == {"ok": False,
                                                              "error": "bridge disconnected"}
    server.stop()


def test_bridge_rejects_wrong_key(tmp_path):
    """UT-02-3: 키가 다른 접속은 거부되고 서버는 계속 동작한다."""
    from multiprocessing.connection import AuthenticationError, Client
    addr, fam = pipe_address()
    server = BridgeServer(addr, b"right" * 8, family=fam); server.start()
    with pytest.raises((AuthenticationError, EOFError, ConnectionError, OSError)):
        Client(addr, family=fam, authkey=b"wrong" * 8)
    assert not server.is_connected()
    server.stop()


# ---- 관찰 파이프라인 ----
def test_observer_step_records(tmp_path):
    """UT-OBS-1: 한 주기에 신규 대상 등록, 사용 이벤트 저장, 10초마다 자원 표본 저장."""
    src, clock = FakeSource(), FakeClock()
    src.add(10, "a.exe"); src.fg = 10
    store = Store(tmp_path / "o.db")
    obs = Observer(ResourceCollector(src, clock), TargetRegistry(), store, TabState, clock=clock)
    for _ in range(6):        # 2초 × 6 = 12초
        obs.step(); clock.advance(2)
    store.flush()
    c = store.counts()
    assert c["targets"] == 1 and c["usage_events"] == 1 and c["resource_samples"] == 2
    st = obs.status()
    assert st["active"] == ["app:a.exe"] and st["apps"] == 1
    store.close()
