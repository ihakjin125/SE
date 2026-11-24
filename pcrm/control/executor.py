# ==============================================================================
# 최초 작성자 : 이학진 (22212050)
# 최초 작성일 : 2026-11-12
# 최종 변경일 : 2026-11-24
# 목적       : U-04 조치 실행기(C-06): 실행 직전 재검사, OS·탭 명령, 효과·복귀 기록
# 개정 이력  :
#   2026-11-12 ver.01 최초 작성
#   2026-11-13 ver.02 탭 복귀 기록 누락 대응 (D-03)
#   2026-11-17 ver.03 앱 복귀 측정 결함 수정 (D-06, D-07)
#   2026-11-24 ver.04 결정 객체를 model.py에서 가져오도록 변경 (TC-DES-02)
# ==============================================================================
"""C-06 조치 실행기 (U-04). 시스템에서 자원 제어 명령을 내보내는 유일한 구성 요소.

- 실행 직전 보호·활성·제어 가능 여부를 다시 검사한다 (NFR-03 이중 검사)
- 강제 실행 옵션은 두지 않는다 (과제 3 2.5.1: 제어 결합·보호 우회 방지)
- 우선순위 변경은 장부에 남겨 비정상 종료 뒤에도 복구한다 (FR-17)
- 작업 집합 재증가(10·60·300초)와 사용자 복귀 지연을 기록한다 (FR-19)
OS 호출은 `ProcessControl`, 탭 명령은 `send` 함수 뒤에 숨겨 단위 시험에서 바꿔 끼운다.
"""
from __future__ import annotations

import collections
import logging
import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Protocol

from pcrm.model import ActionKind, Control, Decision, Kind, MemState, Protection, Target
from pcrm.store.db import Store

log = logging.getLogger(__name__)

EFFECT_OFFSETS_S = (10, 60, 300)
RETURN_WINDOW_S = 1800      # 설계 가정값: 조치 후 이 시간 안의 활성화를 복귀로 본다
EARLY_RETURN_S = 30         # 30초 안의 복귀 = 불필요한 정리
APP_SETTLE_RATIO = 0.05     # 작업 집합 증가가 이 비율 미만이면 다시 채워진 것으로 본다
APP_RETURN_MAX_S = 60


class Status(str, Enum):
    OK = "OK"
    PARTIAL = "PARTIAL"                   # 여러 프로세스·탭 중 일부만 성공
    SKIPPED_PROTECTED = "SKIPPED_PROTECTED"
    SKIPPED_ACTIVE = "SKIPPED_ACTIVE"
    GONE = "GONE"
    DENIED = "DENIED"
    DISCONNECTED = "DISCONNECTED"
    REFUSED = "REFUSED"                   # 확장이 마지막 방어선에서 거부 (DC-03)
    ERROR = "ERROR"
    UNEXECUTED = "UNEXECUTED"             # 모드 A: 판단만 하고 실행하지 않음 (비교 기준선)


class ProcessControl(Protocol):
    lower_to: int

    def alive(self, pid: int, create_time: float) -> bool: ...
    def memory(self, pid: int, create_time: float) -> tuple[int, int] | None: ...
    def trim(self, pid: int, create_time: float) -> None: ...
    def priority(self, pid: int, create_time: float) -> int: ...
    def set_priority(self, pid: int, create_time: float, value: int) -> None: ...
    def is_lower(self, current: int, target: int) -> bool: ...


@dataclass(frozen=True)
class ActionResult:
    action_id: int
    decision: Decision
    status: Status
    before: dict | None = None
    after: dict | None = None
    error: str | None = None
    ts: float = 0.0


@dataclass
class _Pending:
    """복귀를 기다리는 제한 조치."""
    action_id: int
    kind: ActionKind
    ts: float
    tab_ids: set[int] = field(default_factory=set)
    started: float | None = None          # 사용자가 돌아온 시각
    last_ws: int | None = None


class ActionExecutor:
    def __init__(self, lookup: Callable[[str], Target | None], proc: ProcessControl,
                 send: Callable[[dict], dict], store: Store, clock: Callable[[], float],
                 avail_mb: Callable[[], float] = lambda: 0.0, run_id: int | None = None) -> None:
        self._lookup, self._proc, self._send, self._store = lookup, proc, send, store
        self._clock, self._avail = clock, avail_mb
        self.run_id = run_id
        self._next_id = store.max_action_id() + 1
        # (측정 시각, 조치 ID, 경과 초, 대상, 조치 직후 값)
        self._effects: list[tuple[float, int, int, Target, dict]] = []
        self._pending: dict[str, _Pending] = {}       # target_key → 가장 최근 제한 조치
        self._tab_pending: dict[int, str] = {}        # 내린 탭 ID → target_key
        self._tab_events: collections.deque = collections.deque()
        self._lock = threading.Lock()

    # ---- 실행 ----
    def execute(self, d: Decision) -> ActionResult:
        ts = self._clock()
        t = self._lookup(d.target_key)
        if t is None:
            return self._record(d, Status.GONE, ts)
        if d.kind.restricting:                         # 복구는 보호 대상에도 허용
            if t.protection != Protection.ALLOWED:
                return self._record(d, Status.SKIPPED_PROTECTED, ts)
            if t.active or t.audible or t.pinned:
                return self._record(d, Status.SKIPPED_ACTIVE, ts)
            if t.control != Control.OK:
                return self._record(d, Status.DENIED, ts, error=f"control={t.control.value}")
        try:
            if d.kind == ActionKind.DISCARD_TAB:
                return self._discard(d, t, ts)
            if d.kind == ActionKind.TRIM_WS:
                return self._trim(d, t, ts)
            if d.kind == ActionKind.LOWER_PRIO:
                return self._lower(d, t, ts)
            return self._restore(d, t.key, ts)
        except Exception as e:                         # 실행 오류가 제어 루프를 멈추지 않게
            log.exception("execute failed %s", d)
            return self._record(d, Status.ERROR, ts, error=repr(e))

    def _discard(self, d: Decision, t: Target, ts: float) -> ActionResult:
        if t.kind != Kind.TAB:
            return self._record(d, Status.ERROR, ts, error="not a tab")
        tabs = [x for x in t.extra.get("tabs", [])
                if not (x.active or x.audible or x.pinned or x.discarded)]
        if not tabs:
            return self._record(d, Status.SKIPPED_ACTIVE, ts)
        ok, errors, new_ids = 0, [], set()
        for x in tabs:
            r = self._send({"type": "discard", "tab_id": x.tab_id})
            if r.get("ok"):
                ok += 1
                new_ids.add(int(r.get("new_tab_id") or x.tab_id))
            else:
                errors.append(str(r.get("error")))
        if ok == 0:
            err = "; ".join(errors)
            st = (Status.DISCONNECTED if "disconnected" in err or "timeout" in err else
                  Status.REFUSED if "guarded" in err else Status.ERROR)
            return self._record(d, st, ts, error=err)
        res = self._record(d, Status.OK if ok == len(tabs) else Status.PARTIAL, ts,
                           before={"tabs": len(tabs)}, after={"discarded": ok},
                           error="; ".join(errors) or None)
        with self._lock:
            self._supersede(t.key, ts)
            self._pending[t.key] = _Pending(res.action_id, d.kind, ts, new_ids)
            for i in new_ids:
                self._tab_pending[i] = t.key
        return res

    def _mem(self, pids) -> tuple[int, int, int]:
        ws = priv = n = 0
        for pid, ct in pids:
            m = self._proc.memory(pid, ct)
            if m:
                ws, priv, n = ws + m[0], priv + m[1], n + 1
        return ws, priv, n

    def _trim(self, d: Decision, t: Target, ts: float) -> ActionResult:
        pids = [(p, c) for p, c in t.pids if self._proc.alive(p, c)]
        if not pids:
            return self._record(d, Status.GONE, ts)
        ws0, priv0, _ = self._mem(pids)
        before = {"ws": ws0, "private": priv0, "avail_mb": self._avail()}
        ok, errors = 0, []
        for pid, ct in pids:
            try:
                self._proc.trim(pid, ct)
                ok += 1
            except PermissionError as e:               # FR-18: 생략하고 계속
                errors.append(f"{pid}: denied {e}")
            except ProcessLookupError:
                errors.append(f"{pid}: gone")
        if ok == 0:
            return self._record(d, Status.DENIED, ts, before=before, error="; ".join(errors))
        ws1, priv1, _ = self._mem(pids)
        after = {"ws": ws1, "private": priv1, "avail_mb": self._avail()}
        res = self._record(d, Status.OK if ok == len(pids) else Status.PARTIAL, ts,
                           before=before, after=after, error="; ".join(errors) or None)
        tt = Target(t.key, t.kind, t.display, pids=tuple(pids))
        with self._lock:
            for off in EFFECT_OFFSETS_S:
                self._effects.append((ts + off, res.action_id, off, tt, after))
            self._supersede(t.key, ts)
            self._pending[t.key] = _Pending(res.action_id, d.kind, ts)
        return res

    def _lower(self, d: Decision, t: Target, ts: float) -> ActionResult:
        done, before, errors = 0, {}, []
        for pid, ct in t.pids:
            try:
                orig = self._proc.priority(pid, ct)
                if self._proc.is_lower(orig, self._proc.lower_to):
                    continue                           # 이미 낮으면 건드리지 않음
                self._store.ledger_put(pid, ct, t.key, orig, self._proc.lower_to)
                self._proc.set_priority(pid, ct, self._proc.lower_to)
                before[str(pid)] = orig
                done += 1
            except PermissionError as e:
                self._store.ledger_delete(pid, ct)
                errors.append(f"{pid}: denied {e}")
            except ProcessLookupError:
                self._store.ledger_delete(pid, ct)
        st = Status.OK if done else (Status.DENIED if errors else Status.SKIPPED_ACTIVE)
        return self._record(d, st, ts, before={"prio": before},
                            after={"prio": self._proc.lower_to, "count": done},
                            error="; ".join(errors) or None)

    def _sync(self) -> None:
        """장부를 읽기 전에 쌓인 쓰기를 반영한다."""
        try:
            self._store.flush()
        except Exception:
            log.exception("store flush failed")

    def _restore(self, d: Decision, key: str | None, ts: float) -> ActionResult:
        restored, skipped = 0, 0
        self._sync()
        for pid, ct, k, orig, lowered in self._store.ledger_all():
            if key is not None and k != key:
                continue
            try:
                if self._proc.priority(pid, ct) == lowered:   # 사용자가 바꾼 값은 존중
                    self._proc.set_priority(pid, ct, orig)
                    restored += 1
                else:
                    skipped += 1
            except (PermissionError, ProcessLookupError):
                pass
            self._store.ledger_delete(pid, ct)
        return self._record(d, Status.OK, ts, after={"restored": restored, "skipped": skipped})

    def restore_all(self, reason: str = "관리 중지") -> ActionResult | None:
        """중지·종료·다음 시작 시(비정상 종료 대비) 장부의 모든 우선순위를 되돌린다."""
        self._sync()
        if not self._store.ledger_all():
            return None
        d = Decision(ActionKind.RESTORE_PRIO, "*", reason, MemState.NORMAL)
        return self._restore(d, None, self._clock())

    def record_unexecuted(self, d: Decision) -> ActionResult:
        return self._record(d, Status.UNEXECUTED, self._clock())

    def _record(self, d: Decision, status: Status, ts: float, before: dict | None = None,
                after: dict | None = None, error: str | None = None) -> ActionResult:
        aid = self._next_id
        self._next_id += 1
        reason = d.reason + (f" | {error}" if error else "")
        self._store.record_action(aid, ts, self.run_id, d.target_key, d.kind.value,
                                  d.mem_state.name, reason, d.p, status.value, before, after)
        if status not in (Status.OK, Status.PARTIAL, Status.UNEXECUTED):
            log.info("action %s %s %s: %s", d.kind.value, d.target_key, status.value, error)
        return ActionResult(aid, d, status, before, after, error, ts)

    # ---- 효과·복귀 측정 (FR-19) ----
    def on_tab_event(self, msg: dict) -> None:
        """브리지 수신 스레드에서 호출된다. 다음 tick에서 처리하도록 쌓아 둔다."""
        self._tab_events.append(msg)

    def on_usage_events(self, events) -> None:
        """레지스트리의 ACTIVATE 이벤트로 앱 복귀 측정을 시작한다 (탭은 탭 이벤트로 측정)."""
        for ts, key, ev in events:
            if ev.value != "ACTIVATE":
                continue
            with self._lock:
                p = self._pending.get(key)
                if p is None or p.kind != ActionKind.TRIM_WS or p.started is not None:
                    continue
                if ts - p.ts > RETURN_WINDOW_S:
                    del self._pending[key]
                    continue
                p.started = ts
            t = self._lookup(key)
            p.last_ws = self._mem(t.pids)[0] if t else None

    def tick(self, now: float) -> None:
        with self._lock:
            due = [e for e in self._effects if e[0] <= now]
            self._effects = [e for e in self._effects if e[0] > now]
        for _, aid, off, t, _after in due:
            ws, priv, n = self._mem(t.pids)
            self._store.record_effect(aid, off, ws if n else None, priv if n else None,
                                      self._avail())
        self._process_tab_events()
        self._check_app_returns(now)

    def _process_tab_events(self) -> None:
        while self._tab_events:
            m = self._tab_events.popleft()
            tid, ts = m.get("tab_id"), (m.get("ts") or 0) / 1000.0
            with self._lock:
                if m.get("event") == "replaced" and m.get("old_tab_id") in self._tab_pending:
                    self._tab_pending[tid] = self._tab_pending.pop(m["old_tab_id"])
                    continue
                key = self._tab_pending.get(tid)
                p = self._pending.get(key) if key else None
                if p is None:
                    continue
                log.info("tab event %s tab=%s key=%s change=%s", m.get("event"), tid, key,
                         m.get("change"))
                reloading = (m.get("event") == "updated"
                             and m.get("change", {}).get("discarded") is False)
                if (m.get("event") == "activated" or reloading) and p.started is None:
                    if ts - p.ts > RETURN_WINDOW_S:
                        self._drop(key)
                    else:
                        p.started = ts
                elif (m.get("event") == "updated" and p.started is not None
                      and m.get("change", {}).get("status") == "complete"):
                    self._finish(key, p, ts)

    def _check_app_returns(self, now: float) -> None:
        with self._lock:
            waiting = [(k, p) for k, p in self._pending.items()
                       if p.kind == ActionKind.TRIM_WS and p.started is not None]
        for key, p in waiting:
            if now - p.started < 1.0:
                continue          # 활성화된 그 주기에는 아직 다시 채워지는 중인지 알 수 없음 (D-06)
            t = self._lookup(key)
            ws = self._mem(t.pids)[0] if t else 0
            grew = (ws - (p.last_ws or 0)) / max(p.last_ws or 1, 1)
            if grew < APP_SETTLE_RATIO or now - p.started >= APP_RETURN_MAX_S or not t:
                with self._lock:
                    self._finish(key, p, now)
            else:
                p.last_ws = ws

    def _finish(self, key: str, p: _Pending, done_ts: float) -> None:
        """잠금을 잡은 상태에서 호출."""
        latency_ms = round(max(0.0, (done_ts - p.started) * 1000), 1) if p.started else None
        self._store.record_return(p.action_id, p.started or done_ts, latency_ms,
                                  (p.started or done_ts) - p.ts <= EARLY_RETURN_S)
        self._drop(key)

    def _supersede(self, key: str, ts: float) -> None:
        """같은 대상에 새 제한 조치를 하는데 이전 조치의 복귀가 아직 기록되지 않았다면,
        그사이 대상이 다시 쓰였다는 뜻이다(D-03). 시각을 모르면 latency 없이 복귀로 남긴다."""
        p = self._pending.get(key)
        if p is None:
            return
        if p.kind != ActionKind.DISCARD_TAB:
            # 작업 집합은 사용자가 돌아오지 않아도 다시 늘 수 있으므로 복귀로 보지 않는다 (D-07)
            self._drop(key)
            return
        log.info("return not observed for action %s (%s), closing as returned", p.action_id, key)
        self._store.record_return(p.action_id, p.started, None,
                                  p.started is not None and p.started - p.ts <= EARLY_RETURN_S)
        self._drop(key)

    def _drop(self, key: str) -> None:
        p = self._pending.pop(key, None)
        if p:
            for i in p.tab_ids:
                self._tab_pending.pop(i, None)

    def expire(self, now: float) -> None:
        with self._lock:
            for key in [k for k, p in self._pending.items()
                        if p.started is None and now - p.ts > RETURN_WINDOW_S]:
                self._drop(key)
