"""과제 4 테스트 케이스 — 대상: 요구사항 (블랙박스, 시스템 수준).

내부 구현을 보지 않고 과제 2의 요구사항 문장만으로 입력과 예상 출력을 정했다.
제어 루프 전체(수집 → 식별 → 판단 → 실행 → 기록)를 가짜 Windows·Edge로 돌려
요구사항이 말하는 외부 동작만 확인한다. 실제 PC에서 하는 요구사항 시험은
pcrm/acceptance.py (TC-REQ-02~07)에 있다.
"""
from __future__ import annotations

import pytest

from pcrm.control.policy import RunMode, StateMachine, PolicyConfig
from pcrm.model import Snapshot
from tests.fakes import tab, tabs
from tests.tc_log import rec
from tests.test_controller import Rig


def _states(seq):
    sm = StateMachine(PolicyConfig())
    for i, m in enumerate(seq):
        sm.update_state(Snapshot(float(i), 10.0, m, 1000.0, {}, None))
    return sm.mem.name


def test_tc_req_01_memory_state_boundaries():
    """TC-REQ-01 (FR-13·FR-14): 동치 분할·경계값 분석. 상태는 '연속 2회'에서만 바뀐다."""
    T = "TC-REQ-01"
    rec(T, 1, "메모리 74.9%, 74.9% (75% 바로 아래 경계)", "NORMAL", _states([74.9, 74.9]))
    rec(T, 2, "메모리 75.0%, 75.0% (부담 증가 경계)", "ELEVATED", _states([75.0, 75.0]))
    rec(T, 3, "메모리 75.0%, 74.9% (1회만 넘음)", "NORMAL", _states([75.0, 74.9]))
    rec(T, 4, "메모리 85.0%, 85.0% (자원 부족 경계)", "CRITICAL", _states([85.0, 85.0]))
    rec(T, 5, "85% 2회 후 80.0%, 80.0% (회복 경계, 80% 미만 아님)", "CRITICAL",
        _states([85, 85, 80.0, 80.0]))
    rec(T, 6, "85% 2회 후 79.9%, 79.9%", "ELEVATED", _states([85, 85, 79.9, 79.9]))
    rec(T, 7, "75% 2회 후 69.9%, 69.9%", "NORMAL", _states([75, 75, 69.9, 69.9]))
    rec(T, 8, "잘못된 입력: 메모리 -5%, 150% (범위 밖)", "CRITICAL",
        _states([-5, 150, 150]))


@pytest.fixture
def rig(tmp_path):
    r = Rig(tmp_path, RunMode.B_FIXED)
    yield r
    r.store.close()


def test_tc_req_08_tab_discard_rules(rig):
    """TC-REQ-08 (FR-09·FR-11·FR-15): 평상시 탭은 허용 + 비활성 30분 이상일 때만 내린다."""
    T = "TC-REQ-08"
    rig.tabstate = tabs(tab(1, "news.com"), tab(2, "mail.com"),
                        tab(3, "music.com", audible=True), tab(4, "docs.com", active=True))
    rig.steps(1)
    prot = rig.store.protections()
    rec(T, 1, "처음 나타난 탭 4개 (사용자가 아직 허용하지 않음)", "4개 모두 보호",
        f"{sum(1 for k in ('news.com', 'mail.com', 'music.com', 'docs.com') if prot['tab:' + k].value == 'PROTECTED')}개 모두 보호")
    for k in ("news.com", "music.com", "docs.com"):
        rig.allow("tab:" + k)
    rig.steps(895)                                    # 1,790초
    rec(T, 2, "허용 탭 news.com 비활성 1,790초 (30분 미만)", "내림 0건", f"내림 {len(rig.sent)}건")
    rig.steps(10)                                     # 1,810초
    rec(T, 3, "허용 탭 news.com 비활성 1,810초 (30분 이상)", "탭 1(news.com) 내림",
        f"탭 {rig.sent[0]['tab_id']}(news.com) 내림" if rig.sent else "내림 없음")
    rig.steps(1000)
    done = {r[1] for r in rig.statuses() if r[2] == "OK"}
    rec(T, 4, "보호 탭 mail.com 비활성 3,800초", "조치 없음",
        "조치 없음" if "tab:mail.com" not in done else "내림")
    rec(T, 5, "허용됐지만 소리 재생 중인 music.com", "조치 없음",
        "조치 없음" if "tab:music.com" not in done else "내림")
    rec(T, 6, "허용됐지만 창에 보이는 탭 docs.com", "조치 없음",
        "조치 없음" if "tab:docs.com" not in done else "내림")


def test_tc_req_09_cpu_priority(rig):
    """TC-REQ-09 (FR-17): CPU 90% 연속 2회 → 허용 백그라운드 작업 우선순위 낮춤, 복구 조건에서 되돌림."""
    T = "TC-REQ-09"
    rig.src.add(10, "worker.exe", cpu_s=0.0)
    rig.proc.ws[10] = 100
    rig.steps(1)
    rig.allow("app:worker.exe")

    def run(cpu, n):                                  # n = 평가 횟수 (평가는 10초마다, FR-12)
        for _ in range(5 * n):
            w = rig.src.procs[10]
            rig.src.add(10, "worker.exe", cpu_s=w.cpu_s + 2.0)   # 4코어 중 1개 사용 = 25%
            rig.src.sys = (cpu, 50.0, 1000.0)
            rig.ctl.step(); rig.clock.advance(2)
        return "낮춤" if rig.proc.prio.get(10) == 0x4000 else "보통"

    rec(T, 1, "평가 시점 전체 CPU 89.9% 10회 (경계 바로 아래)", "보통", run(89.9, 10))
    rec(T, 2, "평가 시점 전체 CPU 90.0% 1회", "보통", run(90.0, 1))
    rec(T, 3, "평가 시점 전체 CPU 90.0% 연속 2회째", "낮춤", run(90.0, 1))
    rec(T, 4, "평가 시점 전체 CPU 70.0% 2회 (70% 미만 아님)", "낮춤", run(70.0, 2))
    rec(T, 5, "평가 시점 전체 CPU 69.9% 2회", "보통", run(69.9, 2))
    run(95.0, 2)
    rig.ctl.shutdown()
    rec(T, 6, "다시 낮춘 상태에서 관리 중지", "보통",
        "낮춤" if rig.proc.prio.get(10) == 0x4000 else "보통")


def test_tc_req_10_disconnected_bridge(tmp_path):
    """TC-REQ-10 (FR-18): Edge 연결이 끊기면 탭 제어를 멈추고, 앱 관리는 계속한다 (오류 추측)."""
    T = "TC-REQ-10"
    r = Rig(tmp_path, RunMode.B_FIXED)
    r.src.add(20, "big.exe", ws=400 * 2**20)
    r.proc.ws[20] = 400 * 2**20
    r.steps(1)
    r.allow("tab:news.com"); r.allow("app:big.exe")
    r.tabstate = tabs(tab(1, "news.com"), connected=False)
    r.src.sys = (10.0, 90.0, 500.0)                   # 자원 부족
    r.steps(1000)
    kinds = {row[0] for row in r.statuses() if row[2] == "OK"}
    rec(T, 1, "연결 끊김 + 허용 탭 비활성 2,000초", "탭 명령 0건", f"탭 명령 {len(r.sent)}건")
    rec(T, 2, "연결 끊김 + 허용 앱 비활성 2,000초·자원 부족", "앱 작업 집합 줄임 실행",
        "앱 작업 집합 줄임 실행" if "TRIM_WS" in kinds else "실행 안 됨")
    n = r.store._query("SELECT COUNT(*) FROM resource_samples")[0][0]
    rec(T, 3, "연결 끊김 중 2,000초 동안의 자원 기록 (10초 간격)", "200건 이상",
        "200건 이상" if n >= 200 else f"{n}건")
    r.store.close()
