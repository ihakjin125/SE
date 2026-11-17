"""실행 구성(Runtime)과 작업 묶음, 화면용 집계 시험 (I-08, FR-07~FR-10, FR-27~FR-30)."""
from __future__ import annotations

import pytest

from pcrm.control.policy import RunMode
from pcrm.model import Protection
from pcrm.observe.collector import ResourceCollector
from pcrm.observe.registry import TargetRegistry
from pcrm.runtime import Runtime
from pcrm.store.db import Store
from tests.fakes import FakeClock, FakeSource, tab, tabs
from tests.test_executor import FakeProc


class FakeBridge:
    def __init__(self):
        self.tabstate = tabs(tab(1, "news.com"), tab(2, "docs.com"), tab(3, "mail.com",
                                                                         active=True))
        self.sent, self.on_event, self.stopped = [], None, False

    def state(self):
        return self.tabstate

    def send(self, cmd):
        """실제 Edge처럼 내린 탭은 discarded 상태가 된다."""
        from dataclasses import replace
        self.sent.append(cmd)
        self.tabstate = replace(self.tabstate, tabs=tuple(
            replace(t, discarded=True) if t.tab_id == cmd["tab_id"] else t
            for t in self.tabstate.tabs))
        return {"ok": True, "new_tab_id": cmd["tab_id"]}

    def stop(self):
        self.stopped = True


@pytest.fixture
def rt(tmp_path):
    clock, src = FakeClock(), FakeSource()
    store = Store(tmp_path / "rt.db")
    br = FakeBridge()
    r = Runtime(store, src, FakeProc(), br, ResourceCollector(src, clock), TargetRegistry(),
                clock=clock)
    r.clock, r.src, r.br = clock, src, br
    yield r
    if not br.stopped:
        r.close()


def steps(rt, n, dt=2.0):
    for _ in range(n):
        with rt.lock:
            rt.ctl.step()
        rt.clock.advance(dt)
    rt.store.flush()


def test_observe_only_until_started(rt):
    """FR-27: 관리 시작 전에는 관찰만 하고 시험(run)을 만들지 않는다."""
    steps(rt, 5)
    assert rt.mode is None and rt.store.run_summaries() == []
    assert rt.store.counts()["usage_events"] >= 0 and rt.store.counts()["targets"] == 3


def test_switch_modes_creates_runs(rt):
    """FR-29: 모드를 바꿀 때마다 이전 시험을 끝내고 새 시험을 만든다."""
    steps(rt, 1)
    a = rt.switch(RunMode.A_OBSERVE, "s1"); steps(rt, 5)
    b = rt.switch(RunMode.B_FIXED, "s1"); steps(rt, 5)
    rt.switch(None)
    rs = {r["run_id"]: r for r in rt.store.run_summaries()}
    assert rs[a]["mode"] == "A" and rs[b]["mode"] == "B"
    assert rs[a]["ended"] is not None and rs[b]["ended"] is not None
    assert rt.mode is None


def test_set_protection_immediate(rt):
    """FR-08: 화면에서 허용하면 저장소와 레지스트리에 바로 반영된다."""
    steps(rt, 1)
    rt.set_protection("tab:news.com", Protection.ALLOWED)
    assert rt.store.protections()["tab:news.com"] == Protection.ALLOWED
    assert rt.registry.lookup("tab:news.com").protection == Protection.ALLOWED


def test_bundle_keeps_members(rt):
    """FR-07, FR-10: 적용 중인 묶음의 구성원은 오래 비활성이어도 정리하지 않는다."""
    steps(rt, 1)
    rt.set_protection("tab:news.com", Protection.ALLOWED)
    rt.set_protection("tab:docs.com", Protection.ALLOWED)
    bid = rt.store.create_bundle("과제")
    rt.store.set_bundle_members(bid, ["tab:news.com", "tab:docs.com"])
    rt.switch_bundle(bid)
    assert rt.ctl.bundle_keys == {"tab:news.com", "tab:docs.com"}
    rt.switch(RunMode.B_FIXED)
    steps(rt, 1000)
    assert rt.br.sent == []
    rt.switch_bundle(None)                          # 묶음 해제 → 다음 평가에서 정리
    steps(rt, 10)
    assert len(rt.br.sent) == 1 and rt.br.sent[0]["tab_id"] in (1, 2)


def test_bundle_crud(rt):
    bid = rt.store.create_bundle("공부")
    rt.store.set_bundle_members(bid, ["app:hwp.exe", "tab:canvas.yu.ac.kr", "app:hwp.exe"])
    rt.store.rename_bundle(bid, "시험공부"); rt.store.flush()
    assert rt.store.bundles() == [(bid, "시험공부", ["app:hwp.exe", "tab:canvas.yu.ac.kr"])]
    rt.store.set_active_bundle(bid); rt.store.flush()
    assert rt.store.active_bundle() == bid
    rt.store.delete_bundle(bid); rt.store.flush()
    assert rt.store.bundles() == [] and rt.store.active_bundle() is None


def test_run_summary_counts(rt):
    """FR-30: 시험별 실행 조치 수, 판단만 한 수, 복귀 수를 따로 집계한다."""
    steps(rt, 1)
    rt.set_protection("tab:news.com", Protection.ALLOWED)
    a = rt.switch(RunMode.A_OBSERVE); steps(rt, 1000)
    b = rt.switch(RunMode.B_FIXED); steps(rt, 1000)
    rs = {r["run_id"]: r for r in rt.store.run_summaries()}
    assert rs[a]["executed"] == 0 and rs[a]["decided_only"] == 1
    assert rs[b]["executed"] == 1 and rs[b]["decided_only"] == 0
    assert rs[b]["mem_avg"] == 50.0


def test_close_restores_and_stops_bridge(rt):
    rt.switch(RunMode.B_FIXED)
    rt.close()
    assert rt.br.stopped and rt.mode is None


def test_alternating_b_c(rt):
    """NFR-07: B·C 교대 시험은 1시간마다 방식을 바꾸고 구간마다 시험을 따로 기록한다."""
    steps(rt, 1)
    rt.start_alternating()
    assert rt.mode == RunMode.B_FIXED
    for _ in range(3 * 1800 + 5):                 # 3시간
        with rt.lock:
            rt._maybe_rotate()
            rt.ctl.step()
        rt.clock.advance(2)
    rt.store.flush()
    modes = [r["mode"] for r in reversed(rt.store.run_summaries())]
    assert modes[:3] == ["B", "C", "B"] and all(r["scenario"] == "abtest"
                                                for r in rt.store.run_summaries())
    cmp = {g["mode"]: g for g in rt.store.mode_comparison("abtest")}
    assert cmp["B"]["runs"] == 2 and cmp["C"]["runs"] >= 1
    rt.switch(None)
    assert rt.alternate is None and rt.mode is None


def test_d08_alternation_starts_with_less_time(rt):
    """D-08: 교대 시험을 다시 시작하면 누적 시간이 적은 방식부터 시작한다."""
    steps(rt, 1)
    rt.start_alternating()
    assert rt.mode == RunMode.B_FIXED
    steps(rt, 900)                                    # B 30분
    rt.switch(None)
    rt.start_alternating()                            # 재시작 → C부터
    assert rt.mode == RunMode.C_PERSONAL
