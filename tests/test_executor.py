"""U-04 조치 실행기 단위 시험 (과제 3 UT-04-1~7 + 추가)."""
from __future__ import annotations

import json

import pytest

from pcrm.control.executor import ActionExecutor, Status
from pcrm.control.policy import ActionKind, Decision, MemState
from pcrm.model import Control, Kind, Protection, Target, UsageEvent
from pcrm.store.db import Store
from tests.fakes import FakeClock, tab as tabinfo

NORMAL, BELOW = 0x20, 0x4000


class FakeProc:
    lower_to = BELOW

    def __init__(self) -> None:
        self.ws: dict[int, int] = {}
        self.prio: dict[int, int] = {}
        self.denied: set[int] = set()
        self.calls: list[tuple] = []

    def alive(self, pid, ct):
        return pid in self.ws

    def memory(self, pid, ct):
        return (self.ws[pid], self.ws[pid]) if pid in self.ws else None

    def trim(self, pid, ct):
        self.calls.append(("trim", pid))
        if pid in self.denied:
            raise PermissionError(5, "OpenProcess")
        if pid not in self.ws:
            raise ProcessLookupError(pid)
        self.ws[pid] = 1 * 2**20

    def priority(self, pid, ct):
        if pid not in self.ws:
            raise ProcessLookupError(pid)
        return self.prio.get(pid, NORMAL)

    def set_priority(self, pid, ct, v):
        self.calls.append(("prio", pid, v))
        if pid in self.denied:
            raise PermissionError(5, "SetPriorityClass")
        self.prio[pid] = v

    @staticmethod
    def is_lower(cur, target):
        order = {0x40: 0, 0x4000: 1, 0x20: 2}
        return order.get(cur, 2) <= order.get(target, 1)


class Env:
    def __init__(self, tmp_path):
        self.clock = FakeClock(10_000.0)
        self.proc = FakeProc()
        self.store = Store(tmp_path / "x.db")
        self.targets: dict[str, Target] = {}
        self.sent: list[dict] = []
        self.reply = lambda cmd: {"ok": True, "new_tab_id": cmd["tab_id"] + 100}
        self.ex = self.make()

    def make(self):
        return ActionExecutor(self.targets.get, self.proc, self.send, self.store, self.clock,
                              avail_mb=lambda: 4000.0)

    def send(self, cmd):
        self.sent.append(cmd)
        return self.reply(cmd)

    def app(self, key="app:a.exe", pids=(1,), mb=200, **kw):
        for p in pids:
            self.proc.ws[p] = mb * 2**20
        t = Target(key, Kind.APP, key, protection=kw.pop("protection", Protection.ALLOWED),
                   pids=tuple((p, 1.0) for p in pids), **kw)
        self.targets[key] = t
        return t

    def tab(self, key="tab:a.com", ids=(1,), **kw):
        infos = [tabinfo(i, key[4:]) for i in ids]
        t = Target(key, Kind.TAB, key, protection=kw.pop("protection", Protection.ALLOWED),
                   tab_ids=tuple(ids), extra={"tabs": infos}, **kw)
        self.targets[key] = t
        return t

    def rows(self, sql):
        self.store.flush()
        return self.store._query(sql)


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path)
    yield e
    e.store.close()


def dec(kind, key):
    return Decision(kind, key, "test", MemState.ELEVATED)


def test_ut_04_1_protected_after_decision(env):
    """UT-04-1 (NFR-03): 판단 뒤 사용자가 보호로 바꾼 대상 → SKIPPED_PROTECTED, API 호출 0회."""
    env.app(protection=Protection.PROTECTED)
    r = env.ex.execute(dec(ActionKind.TRIM_WS, "app:a.exe"))
    assert r.status == Status.SKIPPED_PROTECTED and env.proc.calls == []
    env.tab(protection=Protection.PROTECTED)
    assert env.ex.execute(dec(ActionKind.DISCARD_TAB, "tab:a.com")).status == \
        Status.SKIPPED_PROTECTED and env.sent == []


def test_recheck_active_and_control(env):
    """NFR-03, NFR-06: 실행 직전에 활성·재생이면 생략, 브라우저 등 제어 불가면 DENIED."""
    env.app(active=True)
    assert env.ex.execute(dec(ActionKind.TRIM_WS, "app:a.exe")).status == Status.SKIPPED_ACTIVE
    env.app(key="app:msedge.exe", control=Control.BROWSER)
    assert env.ex.execute(dec(ActionKind.TRIM_WS, "app:msedge.exe")).status == Status.DENIED
    assert env.proc.calls == []


def test_ut_04_2_trim_and_effects(env):
    """UT-04-2 (FR-16, FR-19, DC-05): 작업 집합 감소, 가용 RAM·전용 바이트 기록, 10·60·300초 효과 3건."""
    env.app(pids=(1, 2), mb=200)
    r = env.ex.execute(dec(ActionKind.TRIM_WS, "app:a.exe"))
    assert r.status == Status.OK and r.after["ws"] < r.before["ws"]
    assert set(r.before) == {"ws", "private", "avail_mb"}
    env.proc.ws[1] = 150 * 2**20                     # 다시 늘어남
    for s in (10, 60, 300):
        env.clock.t = r.ts + s
        env.ex.tick(env.clock.t)
    rows = env.rows("SELECT offset_s, ws_bytes FROM action_effects ORDER BY offset_s")
    assert [o for o, _ in rows] == [10, 60, 300]
    ratio = env.store.regrow_ratio("app:a.exe")
    assert 0.3 < ratio < 0.4                          # 398MB 줄였고 149MB 다시 늘어남


def test_ut_04_3_denied_continues(env):
    """UT-04-3 (FR-18): 권한 없는 프로세스는 DENIED, 예외 없이 계속. 일부만 성공하면 PARTIAL."""
    env.app(pids=(1,)); env.proc.denied = {1}
    assert env.ex.execute(dec(ActionKind.TRIM_WS, "app:a.exe")).status == Status.DENIED
    env.app(pids=(1, 2))
    assert env.ex.execute(dec(ActionKind.TRIM_WS, "app:a.exe")).status == Status.PARTIAL


def test_gone_target(env):
    """FR-06: 사라진 대상 → GONE."""
    assert env.ex.execute(dec(ActionKind.TRIM_WS, "app:none")).status == Status.GONE
    t = env.app(); env.proc.ws.clear()
    assert env.ex.execute(dec(ActionKind.TRIM_WS, t.key)).status == Status.GONE


def test_ut_04_4_lower_and_restore_all(env):
    """UT-04-4 (FR-17): LOWER_PRIO 후 restore_all → 원래 우선순위, 장부 비어 있음."""
    env.app(pids=(1, 2))
    r = env.ex.execute(dec(ActionKind.LOWER_PRIO, "app:a.exe"))
    assert r.status == Status.OK and env.proc.prio == {1: BELOW, 2: BELOW}
    env.ex.restore_all()
    assert env.proc.prio == {1: NORMAL, 2: NORMAL}
    assert env.rows("SELECT COUNT(*) FROM prio_ledger") == [(0,)]


def test_restore_respects_user_change(env):
    """FR-17: 사용자가 그사이 우선순위를 바꿨다면 되돌리지 않는다."""
    env.app(pids=(1,))
    env.ex.execute(dec(ActionKind.LOWER_PRIO, "app:a.exe"))
    env.proc.prio[1] = 0x8000                        # 사용자가 ABOVE_NORMAL로 변경
    r = env.ex.execute(dec(ActionKind.RESTORE_PRIO, "app:a.exe"))
    assert env.proc.prio[1] == 0x8000 and r.after == {"restored": 0, "skipped": 1}


def test_ut_04_5_restore_after_crash(env):
    """UT-04-5 (FR-17): 낮춘 뒤 비정상 종료 → 새 실행기가 DB 장부로 복구."""
    env.app(pids=(1,))
    env.ex.execute(dec(ActionKind.LOWER_PRIO, "app:a.exe"))
    env.store.flush()
    fresh = env.make()                               # 프로그램 재시작
    fresh.restore_all("시작 시 복구")
    assert env.proc.prio[1] == NORMAL


def test_lower_skips_already_low(env):
    env.app(pids=(1,)); env.proc.prio[1] = 0x40      # IDLE
    r = env.ex.execute(dec(ActionKind.LOWER_PRIO, "app:a.exe"))
    assert r.status == Status.SKIPPED_ACTIVE and ("prio", 1, BELOW) not in env.proc.calls


def test_ut_04_6_disconnected(env):
    """UT-04-6 (FR-18): 브리지 연결이 끊긴 상태의 DISCARD_TAB → DISCONNECTED 기록."""
    env.tab()
    env.reply = lambda cmd: {"ok": False, "error": "bridge disconnected"}
    assert env.ex.execute(dec(ActionKind.DISCARD_TAB, "tab:a.com")).status == Status.DISCONNECTED
    env.reply = lambda cmd: {"ok": False, "error": "guarded: active"}
    assert env.ex.execute(dec(ActionKind.DISCARD_TAB, "tab:a.com")).status == Status.REFUSED
    assert env.rows("SELECT status FROM actions ORDER BY action_id") == [
        ("DISCONNECTED",), ("REFUSED",)]


def test_discard_only_safe_tabs_of_host(env):
    """DC-03, DC-06: 같은 호스트라도 활성·재생·고정 탭에는 명령을 보내지 않는다."""
    t = env.tab(ids=(1, 2, 3))
    t.extra["tabs"] = [tabinfo(1, "a.com"), tabinfo(2, "a.com", audible=True),
                       tabinfo(3, "a.com", pinned=True)]
    r = env.ex.execute(dec(ActionKind.DISCARD_TAB, "tab:a.com"))
    assert r.status == Status.OK and [c["tab_id"] for c in env.sent] == [1]


def test_ut_04_7_tab_return_within_30s(env):
    """UT-04-7 (FR-19): 탭을 내린 뒤 20초 후 활성화, 1.5초 뒤 로드 완료 → within_30s, 지연 1500ms."""
    env.tab(ids=(5,))
    r = env.ex.execute(dec(ActionKind.DISCARD_TAB, "tab:a.com"))
    ms = int(r.ts * 1000)
    env.ex.on_tab_event({"event": "activated", "tab_id": 105, "ts": ms + 20_000})
    env.ex.on_tab_event({"event": "updated", "tab_id": 105, "change": {"status": "complete"},
                         "ts": ms + 21_500})
    env.ex.tick(r.ts + 22)
    assert env.rows("SELECT action_id, latency_ms, within_30s FROM returns") == [
        (r.action_id, 1500.0, 1)]


def test_app_return_latency(env):
    """FR-19: 작업 집합을 줄인 앱으로 돌아오면 다시 채워질 때까지 시간을 기록한다 (2초 해상도, DC-09)."""
    env.app(pids=(1,), mb=200)
    r = env.ex.execute(dec(ActionKind.TRIM_WS, "app:a.exe"))
    t0 = r.ts + 100
    env.ex.on_usage_events([(t0, "app:a.exe", UsageEvent.ACTIVATE)])
    env.proc.ws[1] = 120 * 2**20; env.ex.tick(t0 + 2)       # 아직 증가 중
    env.proc.ws[1] = 200 * 2**20; env.ex.tick(t0 + 4)       # 계속 증가
    env.ex.tick(t0 + 6)                                     # 증가 멈춤 → 완료
    rows = env.rows("SELECT latency_ms, within_30s FROM returns")
    assert rows == [(6000.0, 0)]


def test_action_log_has_reason_and_state(env):
    """FR-27, FR-28: 조치마다 이유·상태·전후 값이 저장된다."""
    env.app()
    env.ex.execute(Decision(ActionKind.TRIM_WS, "app:a.exe", "ELEVATED 비활성 2000s",
                            MemState.ELEVATED, 0.03))
    (kind, state, reason, p, status, before), = env.rows(
        "SELECT kind, state, reason, p_reuse, status, before FROM actions")
    assert (kind, state, status, p) == ("TRIM_WS", "ELEVATED", "OK", 0.03)
    assert "비활성" in reason and json.loads(before)["ws"] == 200 * 2**20


def test_d03_missed_return_closed_on_next_action(env):
    """D-03 회귀 시험: 복귀를 관찰하지 못한 채 같은 대상을 다시 내리면, 이전 조치는 '복귀(시각 미상)'로 남는다."""
    env.tab(ids=(5,))
    r1 = env.ex.execute(dec(ActionKind.DISCARD_TAB, "tab:a.com"))
    env.tab(ids=(105,))                                   # 그사이 다시 로드됨 (이벤트 놓침)
    r2 = env.ex.execute(dec(ActionKind.DISCARD_TAB, "tab:a.com"))
    assert r2.status == Status.OK
    assert env.rows("SELECT action_id, latency_ms FROM returns") == [(r1.action_id, None)]


def test_return_started_by_reload_event(env):
    """D-03: activated 이벤트 없이 discarded:false 변경만 와도 복귀 측정을 시작한다."""
    env.tab(ids=(5,))
    r = env.ex.execute(dec(ActionKind.DISCARD_TAB, "tab:a.com"))
    ms = int(r.ts * 1000)
    env.ex.on_tab_event({"event": "updated", "tab_id": 105, "change": {"discarded": False},
                         "ts": ms + 10_000})
    env.ex.on_tab_event({"event": "updated", "tab_id": 105, "change": {"status": "complete"},
                         "ts": ms + 10_800})
    env.ex.tick(r.ts + 12)
    assert env.rows("SELECT latency_ms, within_30s FROM returns") == [(800.0, 1)]


def test_d06_app_return_not_zero_latency(env):
    """D-06 회귀 시험: 활성화된 그 주기에 바로 '복귀 완료'로 기록하지 않는다 (지연 0초 방지)."""
    env.app(pids=(1,), mb=200)
    r = env.ex.execute(dec(ActionKind.TRIM_WS, "app:a.exe"))
    t0 = r.ts + 100
    env.ex.on_usage_events([(t0, "app:a.exe", UsageEvent.ACTIVATE)])
    env.ex.tick(t0)                                   # 같은 주기
    assert env.rows("SELECT COUNT(*) FROM returns") == [(0,)]
    env.ex.tick(t0 + 2)                               # 다음 주기: 증가 없음 → 2초로 기록
    assert env.rows("SELECT latency_ms FROM returns") == [(2000.0,)]


def test_d07_trim_superseded_is_not_return(env):
    """D-07 회귀 시험: 같은 앱을 다시 줄여도 이전 조치를 '복귀'로 기록하지 않는다."""
    env.app(pids=(1,), mb=200)
    env.ex.execute(dec(ActionKind.TRIM_WS, "app:a.exe"))
    env.proc.ws[1] = 200 * 2**20
    env.ex.execute(dec(ActionKind.TRIM_WS, "app:a.exe"))
    assert env.rows("SELECT COUNT(*) FROM returns") == [(0,)]
