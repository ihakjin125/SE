"""제어 루프 통합 시험 (수집 → 식별 → 판단 → 실행 → 기록)."""
from __future__ import annotations

import pytest

from pcrm.app import Controller
from pcrm.control.executor import ActionExecutor
from pcrm.control.policy import PolicyEngine, RunMode
from pcrm.model import Protection
from pcrm.observe.collector import ResourceCollector
from pcrm.observe.registry import TargetRegistry
from pcrm.store.db import Store
from tests.fakes import FakeClock, FakeSource, tab, tabs
from tests.test_executor import FakeProc


class Rig:
    def __init__(self, tmp_path, mode):
        self.clock, self.src, self.proc = FakeClock(), FakeSource(), FakeProc()
        self.store = Store(tmp_path / "c.db")
        self.sent = []
        self.tabstate = tabs(tab(1, "news.com"), tab(2, "mail.com", active=True), focused=1)
        self.registry = TargetRegistry()
        self.ex = ActionExecutor(self.registry.lookup, self.proc, self.send, self.store,
                                 self.clock)
        self.ctl = Controller(ResourceCollector(self.src, self.clock), self.registry,
                              self.store, lambda: self.tabstate, clock=self.clock,
                              engine=PolicyEngine(mode=mode), executor=self.ex)

    def allow(self, key):
        self.store.set_protection(key, Protection.ALLOWED)
        self.store.flush()

    def send(self, cmd):
        self.sent.append(cmd)
        return {"ok": True, "new_tab_id": cmd["tab_id"]}

    def steps(self, n, dt=2.0):
        for _ in range(n):
            self.ctl.step(); self.clock.advance(dt)
        self.store.flush()

    def statuses(self):
        self.store.flush()
        return self.store._query("SELECT kind, target_key, status FROM actions")


@pytest.fixture
def rig_b(tmp_path):
    r = Rig(tmp_path, RunMode.B_FIXED); yield r; r.store.close()


@pytest.fixture
def rig_a(tmp_path):
    r = Rig(tmp_path, RunMode.A_OBSERVE); yield r; r.store.close()


def test_new_targets_never_touched(rig_b):
    """FR-09, NFR-03: 허용하지 않은 대상은 30분 넘게 비활성이어도 손대지 않는다."""
    rig_b.steps(1000)                                # 2000초
    assert rig_b.sent == [] and rig_b.statuses() == []


def test_allowed_tab_discarded_after_30min(rig_b):
    """FR-08, FR-15: CLI로 허용하면 다음 평가에서 반영되고, 평상시 30분 비활성 뒤 내린다."""
    rig_b.steps(1)
    rig_b.allow("tab:news.com")   # CLI(python -m pcrm allow)와 같음
    rig_b.steps(890)                                 # 1780초: 아직 30분 미만
    assert rig_b.sent == []
    rig_b.steps(20)
    assert [c["tab_id"] for c in rig_b.sent] == [1]
    assert rig_b.statuses() == [("DISCARD_TAB", "tab:news.com", "OK")]


def test_mode_a_records_without_executing(rig_a):
    """FR-29: 모드 A는 같은 판단을 UNEXECUTED로 기록만 한다."""
    rig_a.steps(1)
    rig_a.allow("tab:news.com")   # CLI(python -m pcrm allow)와 같음
    rig_a.steps(910)
    assert rig_a.sent == []
    assert rig_a.statuses()[0] == ("DISCARD_TAB", "tab:news.com", "UNEXECUTED")


def test_resource_samples_have_state(rig_b):
    rig_b.src.sys = (10.0, 80.0, 1000.0)
    rig_b.steps(12)
    states = rig_b.store._query("SELECT DISTINCT mem_state FROM resource_samples")
    assert ("ELEVATED",) in states


def test_shutdown_restores_priority(rig_b):
    """FR-17: CPU 부하로 낮춘 우선순위를 관리 중지 시 되돌린다."""
    rig_b.src.add(10, "worker.exe", cpu_s=0.0)
    rig_b.steps(1)
    rig_b.allow("app:worker.exe")   # CLI(python -m pcrm allow)와 같음
    rig_b.src.sys = (95.0, 50.0, 1000.0)
    rig_b.proc.ws[10] = 100
    for i in range(30):                               # 4 CPU 중 1개를 계속 사용 → 25%
        rig_b.src.add(10, "worker.exe", cpu_s=2.0 * (i + 1))
        rig_b.ctl.step(); rig_b.clock.advance(2)
    assert rig_b.proc.prio.get(10) == 0x4000
    rig_b.ctl.shutdown()
    assert rig_b.proc.prio.get(10) == 0x20


class FakePredictor:
    def __init__(self, p):
        self.p, self.events = p, []

    def observe(self, events):
        self.events += events

    def maybe_retrain_async(self, now):
        pass

    def predict(self, targets, now, mem, bundle=frozenset()):
        from pcrm.predict.predictor import Prediction
        return Prediction(dict(self.p), "MODEL", 1)

    def grace(self, keys):
        return {k: 1.0 for k in keys}


def test_mode_c_uses_prediction(tmp_path):
    """FR-21, FR-22: 모드 C는 예측 확률이 높은 탭은 오래 비활성이어도 내리지 않는다."""
    r = Rig(tmp_path, RunMode.C_PERSONAL)
    r.tabstate = tabs(tab(1, "news.com"), tab(2, "docs.com"), tab(3, "mail.com", active=True))
    r.ctl.predictor = FakePredictor({"tab:news.com": 0.9, "tab:docs.com": 0.02})
    r.steps(1)
    r.allow("tab:news.com"); r.allow("tab:docs.com")
    r.steps(1000)
    assert [c["tab_id"] for c in r.sent] == [2]
    reason = r.store._query("SELECT reason, p_reuse FROM actions")[0]
    assert "[MODEL]" in reason[0] and reason[1] == 0.02
    assert r.ctl.status()["prediction"]["mode"] == "MODEL"
    r.store.close()
