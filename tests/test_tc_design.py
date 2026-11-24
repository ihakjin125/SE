"""과제 4 테스트 케이스 — 대상: 설계 (통합 시험).

과제 3의 설계 산출물(상태 전이표, 계층 구조, 인터페이스 I-01~I-06, 시퀀스 UC-07,
예측기 교체 구조, 데이터 설계)이 구현에서도 설계대로 지켜지는지 확인한다.
"""
from __future__ import annotations

import ast
import json
import sqlite3
import threading
from pathlib import Path

from pcrm.bridge.protocol import decode, encode
from pcrm.bridge.server import BridgeServer
from pcrm.control.executor import ActionExecutor
from pcrm.control.policy import EvalContext, PolicyEngine, RunMode, StateMachine, PolicyConfig
from pcrm.model import ActionKind, Decision, Kind, MemState, Protection, Snapshot, Target
from pcrm.store.db import Store
from tests.fakes import FakeClock
from tests.tc_log import rec
from tests.test_executor import FakeProc

ROOT = Path(__file__).resolve().parent.parent


def test_tc_des_01_state_transition_table():
    """TC-DES-01 (U-03 상태 전이표): 표의 모든 전이와 '한 번에 한 단계씩 내려감'."""
    T = "TC-DES-01"
    cases = [
        ("NORMAL에서 mem ≥ 75% 2회", [75, 75], [], "ELEVATED"),
        ("NORMAL에서 mem ≥ 85% 2회 (두 단계 상승)", [86, 86], [], "CRITICAL"),
        ("ELEVATED에서 mem ≥ 85% 2회", [76, 76], [85, 85], "CRITICAL"),
        ("ELEVATED에서 mem < 70% 2회", [76, 76], [65, 65], "NORMAL"),
        ("CRITICAL에서 mem < 80% 2회", [90, 90], [75, 75], "ELEVATED"),
        ("CRITICAL에서 mem 50% 2회 (바로 NORMAL로 가지 않음)", [90, 90], [50, 50], "ELEVATED"),
        ("ELEVATED에서 72% 10회 (두 기준 사이: 유지)", [76, 76], [72] * 10, "ELEVATED"),
    ]
    for i, (desc, pre, seq, exp) in enumerate(cases, 1):
        sm = StateMachine(PolicyConfig())
        for j, m in enumerate(pre + seq):
            sm.update_state(Snapshot(float(j), 10.0, m, 1000.0, {}, None))
        rec(T, i, desc, exp, sm.mem.name)


# 과제 3 그림 3-1의 계층 (위 → 아래). 공용 데이터 객체(model)와 설정(config)은 모든 계층이 쓴다.
LAYERS = {
    "표현": ["pcrm.ui"],
    "응용 제어": ["pcrm.control.policy", "pcrm.predict"],
    "서비스": ["pcrm.control.executor", "pcrm.observe", "pcrm.bridge"],
    "데이터·플랫폼": ["pcrm.store", "pcrm.platform"],
}
ORDER = list(LAYERS)


def _layer(mod: str) -> int | None:
    for i, name in enumerate(ORDER):
        if any(mod == p or mod.startswith(p + ".") for p in LAYERS[name]):
            return i
    return None


def upward_imports(root: Path) -> list[str]:
    """하위 계층 모듈이 상위 계층 모듈을 import하는 경우를 찾는다."""
    bad = []
    for f in sorted((root / "pcrm").rglob("*.py")):
        mod = ".".join(f.relative_to(root).with_suffix("").parts)
        me = _layer(mod)
        if me is None:
            continue
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("pcrm"):
                other = _layer(node.module)
                if other is not None and other < me:
                    bad.append(f"{mod} → {node.module}")
    return bad


def test_tc_des_02_layer_dependencies():
    """TC-DES-02 (2.4.1 계층 모델): 상위 → 하위 한 방향으로만 의존한다."""
    T = "TC-DES-02"
    bad = upward_imports(ROOT)
    for i, name in enumerate(ORDER[1:], 2):
        mine = [b for b in bad if _layer(b.split(" → ")[0]) == ORDER.index(name)]
        rec(T, i - 1, f"'{name}' 계층 모듈의 import 문 정적 분석", "상위 계층 import 0건",
            "상위 계층 import 0건" if not mine else "; ".join(mine))


def _target(key, kind=Kind.TAB, **kw):
    from tests.fakes import tab as tabinfo
    t = Target(key=key, kind=kind, display=key, protection=kw.get("protection", Protection.ALLOWED),
               tab_ids=(1,), idle_s=4000, pids=((10, 1.0),) if kind == Kind.APP else ())
    t.extra["tabs"] = [tabinfo(1, key[4:])]
    return t


def test_tc_des_03_sequence_uc07(tmp_path):
    """TC-DES-03 (시퀀스 UC-07): 판단 → 실행 직전 재검사 → 확장 명령 → 결과 기록 순서."""
    T = "TC-DES-03"
    store, clock = Store(tmp_path / "s.db"), FakeClock()
    current = {"tab:a.com": _target("tab:a.com")}
    sent = []

    def send(cmd):
        sent.append(cmd)
        return {"ok": True, "new_tab_id": cmd["tab_id"]}
    ex = ActionExecutor(current.get, FakeProc(), send, store, clock)
    eng = PolicyEngine(mode=RunMode.B_FIXED)
    snaps = [Snapshot(clock() + i, 10.0, 90.0, 500.0, {}, None) for i in range(3)]
    decisions = []
    for s in snaps[:2]:
        decisions += eng.evaluate(EvalContext(s, list(current.values()), None, True))
    rec(T, 1, "C-05 evaluate() 2회: 허용 탭 비활성 4,000초", "DISCARD_TAB 1건",
        f"{decisions[0].kind.value} {len(decisions)}건" if decisions else "결정 없음")
    r1 = ex.execute(decisions[0])
    rec(T, 2, "C-06 execute(): 재검사 통과 → C-04 send(discard)", "명령 1건, 결과 OK",
        f"명령 {len(sent)}건, 결과 {r1.status.value}")
    current["tab:a.com"].protection = Protection.PROTECTED      # 판단과 실행 사이에 보호로 전환
    r2 = ex.execute(decisions[0])
    rec(T, 3, "판단 뒤 실행 전에 사용자가 보호로 전환", "명령 추가 0건, SKIPPED_PROTECTED",
        f"명령 추가 {len(sent) - 1}건, {r2.status.value}")
    store.flush()
    rows = store._query("SELECT kind, status FROM actions ORDER BY action_id")
    rec(T, 4, "C-08 기록 확인", "[('DISCARD_TAB', 'OK'), ('DISCARD_TAB', 'SKIPPED_PROTECTED')]",
        rows)
    store.close()


def test_tc_des_04_bridge_interface(tmp_path):
    """TC-DES-04 (I-06 클라이언트-서버, I-02 탭 정보): 인증·중계·끊김 처리."""
    from multiprocessing.connection import Client
    T = "TC-DES-04"
    key = b"k" * 32
    srv = BridgeServer(("127.0.0.1", 0), key)
    srv.start()
    c = Client(srv.address, authkey=key)
    rec(T, 1, "올바른 키로 접속 후 서버가 보내는 첫 메시지", "{'type': 'get_tabs'}",
        decode(c.recv_bytes()))
    c.send_bytes(encode({"type": "tabs", "focused_window": 1, "tabs": [
        {"tab_id": 7, "window_id": 1, "host": "a.com", "active": False, "audible": False,
         "pinned": False, "discarded": False}]}))
    for _ in range(100):
        if srv.state().connected:
            break
        threading.Event().wait(0.01)
    st = srv.state()
    rec(T, 2, "확장 → 탭 목록(I-02) 전송", "연결됨, 탭 1개(a.com)",
        f"{'연결됨' if st.connected else '끊김'}, 탭 {len(st.tabs)}개({st.tabs[0].host})")

    def reply():
        m = decode(c.recv_bytes())
        c.send_bytes(encode({"type": "discard_result", "req_id": m["req_id"], "ok": True,
                             "new_tab_id": 8}))
    threading.Thread(target=reply, daemon=True).start()
    r = srv.send({"type": "discard", "tab_id": 7})
    rec(T, 3, "앱 → discard 명령, 확장이 같은 req_id로 응답", "ok=True, new_tab_id=8",
        f"ok={r.get('ok')}, new_tab_id={r.get('new_tab_id')}")
    try:
        Client(srv.address, authkey=b"x" * 32)
        wrong = "접속됨"
    except Exception:
        wrong = "거부"
    rec(T, 4, "틀린 키로 접속 시도", "거부", wrong)
    c.close()
    for _ in range(100):
        if not srv.state().connected:
            break
        threading.Event().wait(0.01)
    r = srv.send({"type": "discard", "tab_id": 7})
    rec(T, 5, "확장 연결 끊긴 뒤 명령", "즉시 실패: bridge disconnected",
        f"즉시 실패: {r.get('error')}" if not r.get("ok") else "성공")
    srv.stop()


def test_tc_des_05_predictor_swap():
    """TC-DES-05 (2.5.1 예측기 교체 구조, FR-25): 예측이 있든 없든 같은 Decision 인터페이스."""
    T = "TC-DES-05"
    targets = [_target("tab:a.com"), _target("tab:b.com")]
    s = [Snapshot(float(i), 10.0, 90.0, 500.0, {}, None) for i in range(2)]

    def first(mode, p):
        e = PolicyEngine(mode=mode)
        d = (e.evaluate(EvalContext(s[0], targets, p, True))
             + e.evaluate(EvalContext(s[1], targets, p, True)))
        return d[0] if d else None
    d = first(RunMode.C_PERSONAL, None)
    rec(T, 1, "모드 C, 예측 없음(p=None)", "Decision, 이유에 [FALLBACK]",
        f"{type(d).__name__}, 이유에 {'[FALLBACK]' if '[FALLBACK]' in d.reason else d.reason}")
    d = first(RunMode.C_PERSONAL, {"tab:a.com": 0.3, "tab:b.com": 0.05})
    rec(T, 2, "모드 C, 예측 a=0.30·b=0.05", "Decision(b.com), 이유에 [MODEL]",
        f"{type(d).__name__}({d.target_key[4:]}), 이유에 "
        f"{'[MODEL]' if '[MODEL]' in d.reason else d.reason}")
    d = first(RunMode.B_FIXED, {"tab:a.com": 0.3, "tab:b.com": 0.05})
    rec(T, 3, "모드 B에 같은 예측을 넣음", "예측 무시 (p 없음)",
        "예측 무시 (p 없음)" if d.p is None else f"p={d.p}")
    rec(T, 4, "정책 엔진의 결정 타입이 실행기와 공유하는 인터페이스 객체인가",
        "pcrm.model.Decision", f"{type(d).__module__}.{type(d).__name__}")


DESIGN_TABLES = {   # 과제 3 2.4.5 데이터 설계
    "targets": {"target_key", "kind", "protection"},
    "usage_events": {"ts", "target_key", "event"},
    "resource_samples": {"ts", "cpu_pct", "mem_pct", "mem_state"},
    "actions": {"action_id", "ts", "target_key", "kind", "reason", "status", "before", "after"},
    "action_effects": {"action_id", "offset_s", "ws_bytes"},
    "returns": {"action_id", "latency_ms", "within_30s"},
    "prio_ledger": {"pid", "create_time", "original", "lowered_to"},
    "model_versions": {"version", "precision", "recall", "f1"},
}


def test_tc_des_06_data_design(tmp_path):
    """TC-DES-06 (2.4.5 데이터 설계): 설계한 테이블과 핵심 열이 저장소에 있다."""
    T = "TC-DES-06"
    Store(tmp_path / "d.db").close()
    con = sqlite3.connect(tmp_path / "d.db")
    for i, (tbl, cols) in enumerate(DESIGN_TABLES.items(), 1):
        have = {r[1] for r in con.execute(f"PRAGMA table_info({tbl})")}
        missing = sorted(cols - have)
        rec(T, i, f"테이블 {tbl}의 설계 열 {len(cols)}개", "누락 0개",
            "누락 0개" if not missing else f"누락 {missing}")
    con.close()
