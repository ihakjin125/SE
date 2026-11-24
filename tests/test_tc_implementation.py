"""과제 4 테스트 케이스 — 대상: 구현 (화이트박스 단위 시험).

코드의 분기·조건·반복을 보고 입력을 골랐다 (강의 SE_07의 문장·분기·조건·다중 조건
커버리지와 반복문 시험). 각 TC 설명에 어떤 코드 경로를 지나게 했는지 적었다.
"""
from __future__ import annotations

import io

import pytest

from pcrm.bridge.protocol import read_msg, write_msg
from pcrm.control.executor import ActionExecutor
from pcrm.control.policy import EvalContext, PolicyEngine, RunMode
from pcrm.model import ActionKind, Decision, Kind, MemState, Protection, Snapshot, Target
from pcrm.observe.collector import ResourceCollector
from pcrm.predict.features import History
from pcrm.predict.personalize import grace_factor
from pcrm.store.db import Store
from tests.fakes import FakeClock, FakeSource, tab as tabinfo
from tests.tc_log import rec
from tests.test_executor import FakeProc


def test_tc_imp_01_collect_branches():
    """TC-IMP-01 ResourceCollector.collect() 분기 커버리지.

    분기 `dt > 0 and p is not None and p.create_time == r.create_time`의 참·거짓을 모두 지나고,
    `max(0.0, …)`의 음수 보정도 지나게 한다.
    """
    T = "TC-IMP-01"
    clock, src = FakeClock(), FakeSource()
    col = ResourceCollector(src, clock)
    src.add(1, "a.exe", cpu_s=10.0)
    s = col.collect()
    rec(T, 1, "첫 수집 (dt = 0 → 거짓 분기)", "0.0", s.procs[1].cpu_pct)
    clock.advance(2); src.add(1, "a.exe", cpu_s=12.0)
    s = col.collect()
    rec(T, 2, "2초 뒤 같은 PID·시작 시각, CPU 시간 +2초 (참 분기, 4코어)", "25.0",
        s.procs[1].cpu_pct)
    clock.advance(2); src.add(1, "b.exe", cpu_s=50.0, create=99.0)
    s = col.collect()
    rec(T, 3, "같은 PID가 다른 시작 시각으로 재사용 (거짓 분기, FR-06)", "0.0", s.procs[1].cpu_pct)
    clock.advance(2); src.add(1, "b.exe", cpu_s=40.0, create=99.0)
    s = col.collect()
    rec(T, 4, "누적 CPU 시간이 줄어든 비정상 값 (음수 보정)", "0.0", s.procs[1].cpu_pct)
    src.add(2, "c.exe", cpu_s=1.0)
    clock.advance(2)
    s = col.collect()
    rec(T, 5, "수집 사이에 새로 생긴 PID 2 (직전 값 없음 → 거짓 분기)", "0.0", s.procs[2].cpu_pct)


def _tab(key, idle):
    t = Target(key=key, kind=Kind.TAB, display=key, protection=Protection.ALLOWED,
               idle_s=idle, tab_ids=(1,))
    return t


def test_tc_imp_02_tab_decision_conditions():
    """TC-IMP-02 PolicyEngine._tab_decision() 다중 조건 커버리지.

    첫 조건문 `not tabs_available or now - last < min_gap`의 두 조건 조합 4가지를 모두 만든다.
    """
    T = "TC-IMP-02"

    def run(available: bool, gap_ok: bool) -> str:
        e = PolicyEngine(mode=RunMode.B_FIXED)
        e._last_tab_action = 0.0 if not gap_ok else float("-inf")
        snap = Snapshot(100.0, 10.0, 50.0, 1000.0, {}, None)   # 평상시: 간격 300초
        d = e._tab_decision(EvalContext(snap, [], None, available), [_tab("tab:a", 4000)], False)
        return "결정 1건" if d else "결정 없음"
    rec(T, 1, "확장 연결됨(참) · 마지막 조치 후 300초 지남(참)", "결정 1건", run(True, True))
    rec(T, 2, "확장 연결됨(참) · 마지막 조치 후 100초(거짓)", "결정 없음", run(True, False))
    rec(T, 3, "확장 끊김(거짓) · 300초 지남(참)", "결정 없음", run(False, True))
    rec(T, 4, "확장 끊김(거짓) · 100초(거짓)", "결정 없음", run(False, False))
    e = PolicyEngine(mode=RunMode.C_PERSONAL)
    snap = Snapshot(100.0, 10.0, 50.0, 1000.0, {}, None)
    cands = [_tab("tab:a", 4000), _tab("tab:b", 2000)]
    d = e._tab_decision(EvalContext(snap, cands, {"tab:a": 0.08, "tab:b": 0.02}, True),
                        cands, True)
    rec(T, 5, "예측 사용(use_p 참): a(비활성 4000s, p=0.08), b(2000s, p=0.02)",
        "tab:b 선택 (낮은 p 우선)", f"{d[0].target_key} 선택 (낮은 p 우선)")


@pytest.fixture
def ex(tmp_path):
    store = Store(tmp_path / "e.db")
    proc = FakeProc()
    current: dict[str, Target] = {}
    e = ActionExecutor(current.get, proc, lambda c: {"ok": True}, store, FakeClock())
    yield e, proc, current
    store.close()


def _app(key, pids):
    return Target(key=key, kind=Kind.APP, display=key, protection=Protection.ALLOWED,
                  pids=tuple((p, 1.0) for p in pids), idle_s=4000)


def test_tc_imp_03_trim_branches(ex):
    """TC-IMP-03 ActionExecutor._trim() 분기 커버리지: 전부 성공 / 일부 권한 거부 / 전부 거부 / 종료."""
    T = "TC-IMP-03"
    e, proc, cur = ex
    d = Decision(ActionKind.TRIM_WS, "app:x", "시험", MemState.CRITICAL)
    for pid in (1, 2, 3, 4):
        proc.ws[pid] = 200 * 2**20
    cur["app:x"] = _app("app:x", [1, 2])
    rec(T, 1, "프로세스 2개 모두 성공", "OK", e.execute(d).status.value)
    cur["app:x"] = _app("app:x", [3, 4]); proc.denied = {4}
    rec(T, 2, "2개 중 1개 권한 거부 (except PermissionError)", "PARTIAL", e.execute(d).status.value)
    proc.denied = {3, 4}
    rec(T, 3, "2개 모두 권한 거부 (ok == 0 분기)", "DENIED", e.execute(d).status.value)
    cur["app:x"] = _app("app:x", [98, 99])
    rec(T, 4, "프로세스가 이미 종료 (pids 비어 있음 분기)", "GONE", e.execute(d).status.value)
    cur["app:x"] = _app("app:x", [1])
    cur["app:x"].protection = Protection.PROTECTED
    rec(T, 5, "실행 직전 보호 대상 (재검사 분기)", "SKIPPED_PROTECTED", e.execute(d).status.value)


def test_tc_imp_04_grace_factor_boundaries():
    """TC-IMP-04 grace_factor() 경계값: g = clamp(1 + 2(e+1)/(n+10), 1, 2)."""
    T = "TC-IMP-04"
    rec(T, 1, "조치 0건, 30초 내 복귀 0건 (기본값)", "1.2", grace_factor(0, 0))
    rec(T, 2, "조치 90건, 복귀 0건 (하한 쪽)", "1.02", grace_factor(90, 0))
    rec(T, 3, "조치 10건, 복귀 4건 (r = 0.25)", "1.5", grace_factor(10, 4))
    rec(T, 4, "조치 10건, 복귀 9건 (r = 0.5, 상한 경계)", "2.0", grace_factor(10, 9))
    rec(T, 5, "조치 10건, 복귀 10건 (상한 초과 → 2.0으로 제한)", "2.0", grace_factor(10, 10))


def _hist(pairs):
    """(deactivate_ts, reactivate_ts | None) 목록으로 이력을 만든다."""
    h = History()
    h.add(0.0, "k", "ACTIVATE")
    for d, a in pairs:
        h.add(d, "k", "DEACTIVATE")
        if a is not None:
            h.add(a, "k", "ACTIVATE")
    return h


def test_tc_imp_05_return_rate_loop():
    """TC-IMP-05 History.past_return_rate() 반복문 시험 (0·1·2·여러 번 반복, 라플라스 평활 (r+1)/(n+2))."""
    T = "TC-IMP-05"
    t = 100_000.0
    rec(T, 1, "반복 0회: 비활성 기록 없음", "0.5", _hist([]).past_return_rate("k", t))
    rec(T, 2, "반복 1회: 비활성 1번, 2분 뒤 복귀", "0.667",
        round(_hist([(1000, 1120)]).past_return_rate("k", t), 3))
    rec(T, 3, "반복 2회: 1번 복귀, 1번 10분 뒤 복귀(5분 초과)", "0.5",
        _hist([(1000, 1120), (2000, 2600)]).past_return_rate("k", t))
    many = [(1000 + 1000 * i, 1000 + 1000 * i + 60) for i in range(50)]
    rec(T, 4, "반복 50회: 모두 1분 뒤 복귀", "0.981",
        round(_hist(many).past_return_rate("k", t), 3))
    rec(T, 5, "경계: 비활성이 t-200초 (5분 창이 아직 안 끝남 → 세지 않음)", "0.5",
        _hist([(t - 200, None)]).past_return_rate("k", t))


def test_tc_imp_06_protocol_statements():
    """TC-IMP-06 Native Messaging read_msg()/write_msg() 문장 커버리지 (모든 return·raise 문)."""
    T = "TC-IMP-06"
    buf = io.BytesIO()
    write_msg(buf, {"type": "ping", "k": "한글"})
    buf.seek(0)
    rec(T, 1, "정상 메시지 (4바이트 길이 + UTF-8 JSON)", "{'type': 'ping', 'k': '한글'}",
        read_msg(buf))
    rec(T, 2, "길이 머리가 4바이트보다 짧음", "None", read_msg(io.BytesIO(b"\x05\x00")))
    rec(T, 3, "본문이 길이보다 짧게 끊김", "None", read_msg(io.BytesIO(b"\x0a\x00\x00\x00{}")))
    try:
        write_msg(io.BytesIO(), {"x": "a" * (1024 * 1024)})
        r = "전송됨"
    except ValueError as e:
        r = f"ValueError({e})"
    rec(T, 4, "1MB를 넘는 메시지 전송", "ValueError(message too large)", r)
    rec(T, 5, "빈 스트림 (확장 종료)", "None", read_msg(io.BytesIO(b"")))
