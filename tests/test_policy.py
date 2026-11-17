"""U-03 정책 엔진 단위 시험 (과제 3 UT-03-1~7 + 추가)."""
from __future__ import annotations

from pcrm.control.policy import (ActionKind, CpuState, EvalContext, MemState, PolicyEngine,
                                 RunMode)
from pcrm.model import Control, Kind, Protection, Snapshot, Target


def snap(mem=50.0, cpu=10.0, ts=0.0):
    return Snapshot(ts, cpu, mem, 1000.0, {}, None)


def tab(key, idle, **kw):
    return Target(key=key, kind=Kind.TAB, display=key, protection=kw.pop("protection",
                  Protection.ALLOWED), idle_s=idle, tab_ids=(1,), **kw)


def app(key, idle=0, ws=100, cpu=0.0, **kw):
    return Target(key=key, kind=Kind.APP, display=key, protection=kw.pop("protection",
                  Protection.ALLOWED), idle_s=idle, ws_bytes=ws * 2**20, cpu_pct=cpu, **kw)


def ctx(s, targets, p=None, tabs=True, **kw):
    return EvalContext(s, targets, p, tabs, **kw)


def run_mem(engine, seq):
    for i, m in enumerate(seq):
        engine.sm.update_state(snap(mem=m, ts=i))
    return engine.sm.mem


def test_ut_03_1_two_consecutive():
    """UT-03-1 (FR-13): 76, 74, 76, 77 → 4번째에서만 ELEVATED."""
    e = PolicyEngine()
    states = []
    for i, m in enumerate([76, 74, 76, 77]):
        e.sm.update_state(snap(mem=m, ts=i)); states.append(e.sm.mem)
    assert states == [MemState.NORMAL] * 3 + [MemState.ELEVATED]


def test_ut_03_2_step_down_one_level():
    """UT-03-2 (FR-14): CRITICAL에서 60% 2회 → ELEVATED (NORMAL 아님)."""
    e = PolicyEngine()
    assert run_mem(e, [90, 90]) == MemState.CRITICAL
    assert run_mem(e, [60, 60]) == MemState.ELEVATED
    assert run_mem(e, [60, 60]) == MemState.NORMAL


def test_hysteresis_between_thresholds():
    """FR-14: ELEVATED에서 72%는 내려가는 기준(70%) 위이므로 유지."""
    e = PolicyEngine()
    run_mem(e, [80, 80])
    assert run_mem(e, [72] * 10) == MemState.ELEVATED


def test_ut_03_3_protected_never_restricted():
    """UT-03-3 (NFR-03, FR-11): 보호 대상만 있는 CRITICAL·CPU HIGH 상황 100회 평가 → 제한 결정 0건."""
    e = PolicyEngine()
    targets = [tab("tab:a", 99999, protection=Protection.PROTECTED),
               app("app:b", 99999, ws=900, cpu=50, protection=Protection.PROTECTED)]
    total = []
    for i in range(100):
        total += e.evaluate(ctx(snap(mem=95, cpu=99, ts=i * 10), targets))
    assert [d for d in total if d.kind.restricting] == []


def test_active_audible_pinned_and_control_excluded():
    """FR-11, NFR-06: 활성·재생·고정 탭, 시스템·브라우저 앱은 후보가 아니다."""
    e = PolicyEngine()
    run_mem(e, [95, 95])
    targets = [tab("tab:a", 9999, active=True), tab("tab:b", 9999, audible=True),
               tab("tab:c", 9999, pinned=True),
               app("app:edge", 9999, ws=900, control=Control.BROWSER),
               app("app:dwm", 9999, ws=900, control=Control.SYSTEM)]
    assert e.evaluate(ctx(snap(mem=95, ts=100), targets)) == []


def test_ut_03_4_rate_limit():
    """UT-03-4 (FR-15): ELEVATED, 조건 충족 탭 5개, 60초 동안 10초마다 평가 6회 → 1건."""
    e = PolicyEngine()
    run_mem(e, [80, 80])
    targets = [tab(f"tab:{i}", 2000 + i) for i in range(5)]
    out = []
    for i in range(6):
        out += e.evaluate(ctx(snap(mem=80, ts=100 + i * 10), targets))
    assert [d.kind for d in out] == [ActionKind.DISCARD_TAB]
    assert out[0].target_key == "tab:4"          # 고정 규칙: 가장 오래 비활성


def test_ut_03_5_b_vs_c_order():
    """UT-03-5 (FR-22, FR-29): 같은 입력에서 B는 비활성 순, C는 p 오름차순."""
    targets = [tab("tab:old", 5000), tab("tab:new", 2000)]
    p = {"tab:old": 0.05, "tab:new": 0.01}
    b, c = PolicyEngine(mode=RunMode.B_FIXED), PolicyEngine(mode=RunMode.C_PERSONAL)
    db = b.evaluate(ctx(snap(ts=1000), targets, p))
    dc = c.evaluate(ctx(snap(ts=1000), targets, p))
    assert db[0].target_key == "tab:old" and dc[0].target_key == "tab:new"
    assert "[MODEL]" in dc[0].reason and dc[0].p == 0.01


def test_c_mode_skips_likely_reuse():
    """FR-21, FR-22: C 모드는 재사용 확률이 기준 이상이면 오래 비활성이어도 내리지 않는다."""
    c = PolicyEngine(mode=RunMode.C_PERSONAL)
    assert c.evaluate(ctx(snap(ts=1000), [tab("tab:a", 9999)], {"tab:a": 0.5})) == []


def test_ut_03_6_fallback():
    """UT-03-6 (FR-25): p 없음 + 모드 C → B와 같은 결정, reason에 FALLBACK."""
    targets = [tab("tab:old", 5000), tab("tab:new", 2000)]
    db = PolicyEngine(mode=RunMode.B_FIXED).evaluate(ctx(snap(ts=1000), targets))
    dc = PolicyEngine(mode=RunMode.C_PERSONAL).evaluate(ctx(snap(ts=1000), targets, None))
    assert [d.target_key for d in db] == [d.target_key for d in dc]
    assert "[FALLBACK]" in dc[0].reason and dc[0].p is None


def test_ut_03_7_mode_a_records_only():
    """UT-03-7 (FR-29): 모드 A는 빈 목록을 반환하고 미실행 결정만 남긴다."""
    e = PolicyEngine(mode=RunMode.A_OBSERVE)
    assert e.evaluate(ctx(snap(ts=1000), [tab("tab:a", 5000)])) == []
    assert [d.kind for d in e.unexecuted] == [ActionKind.DISCARD_TAB]


def test_tabs_skipped_when_disconnected():
    """FR-18: 확장 연결이 끊기면 탭 결정을 만들지 않는다."""
    e = PolicyEngine()
    assert e.evaluate(ctx(snap(ts=1000), [tab("tab:a", 5000)], tabs=False)) == []


def test_normal_state_tab_threshold():
    """평상시: 비활성 30분 미만 탭은 내리지 않음, 30분 이상이면 내림."""
    e = PolicyEngine()
    assert e.evaluate(ctx(snap(ts=1000), [tab("tab:a", 1799)])) == []
    assert len(e.evaluate(ctx(snap(ts=1010), [tab("tab:a", 1800)]))) == 1


def test_trim_only_when_elevated_and_regrow_skip():
    """FR-16: 앱 작업 집합 줄이기는 ELEVATED 이상에서만, 재증가율 높은 앱은 보류, 앱별 10분 간격."""
    e = PolicyEngine()
    big, small = app("app:big", 2000, ws=800), app("app:small", 2000, ws=100)
    assert e.evaluate(ctx(snap(mem=60, ts=0), [big, small], tabs=False)) == []
    run_mem(e, [80, 80])
    regrow = {"app:big": 0.9}.get
    d = e.evaluate(ctx(snap(mem=80, ts=10), [big, small], tabs=False,
                       regrow_ratio=lambda k: regrow(k, 0.0)))
    assert [x.target_key for x in d] == ["app:small"]
    d = e.evaluate(ctx(snap(mem=80, ts=20), [big, small], tabs=False,
                       regrow_ratio=lambda k: regrow(k, 0.0)))
    assert d == []                                # small은 10분 간격, big은 재증가 보류


def test_cpu_lower_and_restore():
    """FR-17: CPU 90% 2회 → 백그라운드 CPU 앱 낮춤, 70% 미만 2회 → 복구."""
    e = PolicyEngine()
    worker, idle = app("app:worker", 0, cpu=30), app("app:idle", 0, cpu=1)
    out = []
    for i, c in enumerate([95, 95]):
        out += e.evaluate(ctx(snap(cpu=c, ts=i), [worker, idle], tabs=False))
    assert [(d.kind, d.target_key) for d in out] == [(ActionKind.LOWER_PRIO, "app:worker")]
    assert e.sm.cpu == CpuState.HIGH
    out = []
    for i, c in enumerate([50, 50]):
        out += e.evaluate(ctx(snap(cpu=c, ts=10 + i), [worker, idle], tabs=False))
    assert [(d.kind, d.target_key) for d in out] == [(ActionKind.RESTORE_PRIO, "app:worker")]
    assert e.lowered == frozenset()


def test_restore_when_user_returns_or_protects():
    """FR-17: 낮춘 앱을 사용자가 다시 쓰거나 보호로 바꾸면 즉시 복구."""
    e = PolicyEngine()
    w = app("app:w", 0, cpu=30)
    for i in range(2):
        e.evaluate(ctx(snap(cpu=95, ts=i), [w], tabs=False))
    w2 = app("app:w", 0, cpu=30, active=True)
    d = e.evaluate(ctx(snap(cpu=95, ts=3), [w2], tabs=False))
    assert [(x.kind, x.reason) for x in d] == [(ActionKind.RESTORE_PRIO, "사용자 복귀")]
    for i in range(2):
        e.evaluate(ctx(snap(cpu=95, ts=5 + i), [w], tabs=False))
    assert e.on_protection_changed("app:w", Protection.PROTECTED)[0].kind == ActionKind.RESTORE_PRIO


def test_on_stop_restores_all():
    e = PolicyEngine()
    for i in range(2):
        e.evaluate(ctx(snap(cpu=95, ts=i), [app("app:w", cpu=30)], tabs=False))
    assert [d.target_key for d in e.on_stop()] == ["app:w"] and e.lowered == frozenset()


def test_personal_grace_delays():
    """FR-24: C 모드에서 유예 배수 2.0이면 비활성 기준이 두 배가 된다."""
    c = PolicyEngine(mode=RunMode.C_PERSONAL)
    t = tab("tab:a", 2000)
    assert c.evaluate(ctx(snap(ts=1000), [t], {"tab:a": 0.01}, grace={"tab:a": 2.0})) == []
    t = tab("tab:a", 3600)
    assert len(c.evaluate(ctx(snap(ts=2000), [t], {"tab:a": 0.01}, grace={"tab:a": 2.0}))) == 1


def test_mode_a_no_repeated_decision():
    """D-01 회귀 시험: 모드 A는 같은 탭에 대한 결정을 반복하지 않고, 사용자가 돌아온 뒤에만 다시 판단한다."""
    e = PolicyEngine(mode=RunMode.A_OBSERVE)
    run_mem(e, [90, 90])
    n = 0
    for i in range(30):                                   # 5분 동안 10초마다
        e.evaluate(ctx(snap(mem=90, ts=100 + i * 10), [tab("tab:a", 1000 + i * 10)]))
        n += len(e.unexecuted)
    assert n == 1
    e.evaluate(ctx(snap(mem=90, ts=500), [tab("tab:a", 0, active=True)]))   # 사용자 복귀
    e.evaluate(ctx(snap(mem=90, ts=1000), [tab("tab:a", 400)]))
    assert [d.target_key for d in e.unexecuted] == ["tab:a"]


def test_d05_no_discardable_tab_no_decision():
    """D-05 회귀 시험: 호스트의 탭이 모두 '창에서 보이는 탭'이면 결정을 만들지 않는다 (SKIPPED_ACTIVE 반복 방지)."""
    e = PolicyEngine()
    t = tab("tab:a", 5000)
    t.extra["discardable"] = 0
    assert e.evaluate(ctx(snap(ts=1000), [t])) == []
    t.extra["discardable"] = 1
    assert len(e.evaluate(ctx(snap(ts=2000), [t]))) == 1


def test_dc22_small_app_not_trimmed():
    """DC-22: 작업 집합이 50MB 미만인 앱은 줄이지 않는다."""
    e = PolicyEngine()
    run_mem(e, [90, 90])
    assert e.evaluate(ctx(snap(mem=90, ts=100), [app("app:tiny", 99999, ws=7)], tabs=False)) == []
