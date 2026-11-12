"""관찰 모드 실행기: 수집(F1) → 식별(F2) → 기록(F6) 파이프라인 (과제 3 2.4.3).

예측(F3)·판단(F4)·실행(F5) 필터는 아직 연결하지 않았다. 이 단계의 목적은
개인화 학습(F-05, F-06)에 쓸 실제 사용 이력을 미리 쌓는 것이다 (과제 1 "초기 관찰 모드").
어떤 앱·탭에도 제어 명령을 보내지 않는다.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from typing import Callable

from pcrm import config
from pcrm.model import Snapshot, TabState
from pcrm.observe.collector import ResourceCollector
from pcrm.observe.registry import RegistryResult, TargetRegistry
from pcrm.store.db import Store

log = logging.getLogger(__name__)


class Observer:
    def __init__(self, collector: ResourceCollector, registry: TargetRegistry, store: Store,
                 tab_state: Callable[[], TabState],
                 clock: Callable[[], float] = time.time,
                 record_interval: float = config.RECORD_INTERVAL_S) -> None:
        self.collector, self.registry, self.store = collector, registry, store
        self._tab_state = tab_state
        self._clock = clock
        self._record_interval = record_interval
        self._last_record = 0.0
        self.last: tuple[Snapshot, RegistryResult] | None = None
        self.cycles = 0
        self.slow_cycles = 0

    def step(self) -> RegistryResult:
        snap = self.collector.collect()
        tabs = self._tab_state()
        res = self.registry.update(snap, tabs)
        if res.new_targets:
            self.store.add_targets(res.new_targets, snap.ts)
        self.store.record_usage(res.events)
        if snap.ts - self._last_record >= self._record_interval:
            self.store.record_resource(snap.ts, snap.cpu_pct, snap.mem_pct, snap.avail_mb)
            self._last_record = snap.ts
        self.last = (snap, res)
        self.cycles += 1
        return res

    def status(self) -> dict:
        if not self.last:
            return {}
        snap, res = self.last
        apps = [t for t in res.targets if t.kind.value == "app"]
        tabs = [t for t in res.targets if t.kind.value == "tab"]
        return {
            "ts": snap.ts, "pid": os.getpid(), "cycles": self.cycles,
            "slow_cycles": self.slow_cycles,
            "cpu_pct": snap.cpu_pct, "mem_pct": snap.mem_pct, "avail_mb": snap.avail_mb,
            "edge_connected": self._tab_state().connected,
            "apps": len(apps), "tabs": len(tabs), "active": sorted(res.active_keys),
            "top_apps": [[t.display, round(t.ws_bytes / 2**20), t.cpu_pct, t.control.value]
                         for t in sorted(apps, key=lambda t: -t.ws_bytes)[:8]],
        }

    def run(self, stop: threading.Event, interval: float = config.COLLECT_INTERVAL_S,
            on_status: Callable[[dict], None] | None = None) -> None:
        next_t = time.monotonic()
        last_status = 0.0
        while not stop.is_set():
            t0 = time.monotonic()
            try:
                self.step()
            except Exception:
                log.exception("observe step failed")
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


def write_status(st: dict) -> None:
    p = config.status_path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)
