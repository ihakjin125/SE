"""제어 루프: 수집(F1) → 식별(F2) → 예측(F3) → 판단(F4) → 실행(F5) → 기록(F6) (과제 3 2.4.3).

- 수집·식별·기록은 2초마다, 판단·실행은 10초마다 또는 묶음 전환 시 (FR-12)
- 실행 모드 A(판단만 기록)·B(고정 규칙)·C(개인화)를 같은 코드로 돌린다 (FR-29, NFR-07)
- 정책 엔진·실행기가 없으면 관찰만 한다 (초기 관찰 모드)
예측기(F3, U-05)에 채택된 모델이 없으면 C 모드는 고정 규칙으로 대체되고 결정 이유에 FALLBACK이 남는다 (FR-25).
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from typing import Callable

from pcrm import config
from pcrm.control.executor import ActionExecutor
from pcrm.control.policy import EvalContext, PolicyEngine, RunMode
from pcrm.model import Kind, Protection, Snapshot, TabState
from pcrm.observe.collector import ResourceCollector
from pcrm.observe.registry import RegistryResult, TargetRegistry
from pcrm.store.db import Store

log = logging.getLogger(__name__)


class Controller:
    def __init__(self, collector: ResourceCollector, registry: TargetRegistry, store: Store,
                 tab_state: Callable[[], TabState],
                 clock: Callable[[], float] = time.time,
                 record_interval: float = config.RECORD_INTERVAL_S,
                 engine: PolicyEngine | None = None,
                 executor: ActionExecutor | None = None,
                 predictor=None,
                 run_id: int | None = None) -> None:
        self.collector, self.registry, self.store = collector, registry, store
        self.engine, self.executor = engine, executor
        self.predictor = predictor
        self.prediction = None
        self._tab_state = tab_state
        self._clock = clock
        self._record_interval = record_interval
        self._last_record = float("-inf")
        self._last_eval = float("-inf")
        self.run_id = run_id
        self.last: tuple[Snapshot, RegistryResult] | None = None
        self.cycles = 0
        self.slow_cycles = 0
        self.recent: list[dict] = []       # 최근 결정 (화면·상태 표시용)
        self.bundle_keys: frozenset[str] = frozenset()   # 적용 중인 작업 묶음 (FR-07, FR-10)

    @property
    def mode(self) -> str:
        return self.engine.mode.value if self.engine else "OBSERVE"

    def step(self) -> RegistryResult:
        snap = self.collector.collect()
        tabs = self._tab_state()
        res = self.registry.update(snap, tabs)
        if res.new_targets:
            self.store.add_targets(res.new_targets, snap.ts)
        self.store.record_usage(res.events)
        if self.predictor:
            self.predictor.observe(res.events)
            self.predictor.maybe_retrain_async(snap.ts)
        if self.executor:
            self.executor.on_usage_events(res.events)
            self.executor.tick(snap.ts)
        if self.engine and (snap.ts - self._last_eval >= self._record_interval
                            or self.engine.bundle_switch_pending):
            self._evaluate(snap, res, tabs)
            self._last_eval = snap.ts
        if snap.ts - self._last_record >= self._record_interval:
            ms = self.engine.sm.mem.name if self.engine else None
            cs = self.engine.sm.cpu.name if self.engine else None
            self.store.record_resource(snap.ts, snap.cpu_pct, snap.mem_pct, snap.avail_mb,
                                       ms, cs, self.run_id)
            self._last_record = snap.ts
        self.last = (snap, res)
        self.cycles += 1
        return res

    def _sync_protections(self) -> None:
        """다른 프로세스(CLI·화면)가 바꾼 보호 설정을 반영한다 (FR-08)."""
        for key, p in self.store.protections().items():
            if self.registry.protection(key) != p:
                self.registry.set_protection(key, p)
                t = self.registry.lookup(key)
                if t:
                    t.protection = p
                for d in self.engine.on_protection_changed(key, p):
                    self._apply(d)

    def _evaluate(self, snap: Snapshot, res: RegistryResult, tabs: TabState) -> None:
        self._sync_protections()
        p, grace = None, {}
        if self.predictor:                  # A·B 모드에서도 예측값을 남겨 C와 비교할 수 있게 함
            try:
                self.prediction = self.predictor.predict(res.targets, snap.ts, snap.mem_pct,
                                                         self.bundle_keys)
                p = self.prediction.p
                if self.engine.mode == RunMode.C_PERSONAL and p is not None:
                    grace = self.predictor.grace(
                        [t.key for t in res.targets if t.protection == Protection.ALLOWED])
            except Exception:
                log.exception("predict failed → FALLBACK")
                p = None
        ctx = EvalContext(snap, res.targets, p, tabs.connected, grace=grace,
                          regrow_ratio=self.store.regrow_ratio, bundle=self.bundle_keys)
        decisions = self.engine.evaluate(ctx)
        if self.engine.mode == RunMode.A_OBSERVE:
            for d in self.engine.unexecuted:
                self.executor.record_unexecuted(d)
                self._remember(d, "UNEXECUTED")
            return
        for d in decisions:
            self._apply(d)

    def _apply(self, d) -> None:
        if self.engine.mode == RunMode.A_OBSERVE:
            self.executor.record_unexecuted(d)
            self._remember(d, "UNEXECUTED")
            return
        r = self.executor.execute(d)
        self._remember(d, r.status.value)

    def _remember(self, d, status: str) -> None:
        self.recent = ([{"ts": self._clock(), "kind": d.kind.value, "target": d.target_key,
                         "status": status, "reason": d.reason}] + self.recent)[:10]

    def shutdown(self) -> None:
        """관리 중지: 낮춘 우선순위를 모두 되돌린다 (FR-17)."""
        if self.engine and self.executor:
            for d in self.engine.on_stop():
                self._apply(d)
            self.executor.restore_all()

    def status(self) -> dict:
        if not self.last:
            return {}
        snap, res = self.last
        apps = [t for t in res.targets if t.kind == Kind.APP]
        tabs = [t for t in res.targets if t.kind == Kind.TAB]
        allowed = [t.key for t in res.targets if t.protection == Protection.ALLOWED]
        return {
            "ts": snap.ts, "pid": os.getpid(), "cycles": self.cycles, "mode": self.mode,
            "run_id": self.run_id, "slow_cycles": self.slow_cycles,
            "mem_state": self.engine.sm.mem.name if self.engine else None,
            "cpu_state": self.engine.sm.cpu.name if self.engine else None,
            "cpu_pct": snap.cpu_pct, "mem_pct": snap.mem_pct, "avail_mb": snap.avail_mb,
            "edge_connected": self._tab_state().connected,
            "apps": len(apps), "tabs": len(tabs), "allowed": allowed,
            "active": sorted(res.active_keys),
            "top_apps": [[t.display, round(t.ws_bytes / 2**20), t.cpu_pct, t.control.value]
                         for t in sorted(apps, key=lambda t: -t.ws_bytes)[:8]],
            "targets": [{"key": t.key, "mb": round(t.ws_bytes / 2**20),
                         "cpu": t.cpu_pct, "idle_s": t.idle_s, "control": t.control.value,
                         "protection": t.protection.value, "active": t.active,
                         "audible": t.audible, "discarded": t.discarded,
                         "in_bundle": t.key in self.bundle_keys,
                         "p": (self.prediction.p or {}).get(t.key) if self.prediction else None}
                        for t in res.targets if t.control.value in ("OK", "BROWSER")],
            "recent": self.recent,
            "prediction": None if not self.prediction else {
                "mode": self.prediction.mode, "version": self.prediction.model_version,
                "p": {k: v for k, v in (self.prediction.p or {}).items()
                      if k in allowed or k.startswith("tab:")}},
            "model": None if not getattr(self.predictor, "last_report", None) else
                self.predictor.last_report.reason,
        }

    def run(self, stop: threading.Event, interval: float = config.COLLECT_INTERVAL_S,
            on_status: Callable[[dict], None] | None = None) -> None:
        next_t = time.monotonic()
        last_status = float("-inf")
        while not stop.is_set():
            t0 = time.monotonic()
            try:
                self.step()
            except Exception:
                log.exception("control step failed")
            took = time.monotonic() - t0
            if took > interval * 0.5:
                self.slow_cycles += 1
                log.warning("slow cycle %.0fms", took * 1000)
            if on_status and t0 - last_status >= self._record_interval:
                last_status = t0
                on_status(self.status())
            next_t += interval
            stop.wait(max(0.0, next_t - time.monotonic()))
            if time.monotonic() - next_t > interval * 5:   # 절전 복귀 등으로 크게 밀리면 재정렬
                next_t = time.monotonic()


Observer = Controller   # 관찰 전용으로 쓰던 이름 (엔진·실행기 없이 생성)


def write_status(st: dict) -> None:
    p = config.status_path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)
