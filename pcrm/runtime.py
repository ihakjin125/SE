"""실행 구성 (과제 3 2.4.8 배치). CLI(`python -m pcrm run`)와 관리 화면이 같은 구성을 쓴다.

오래 유지되는 부분(저장소·브리지·수집·레지스트리·예측기)과 시험 단위로 바뀌는 부분
(정책 엔진·실행기·run_id)을 나눈다. 관리 화면에서 모드를 바꾸거나 관리를 중지해도
수집과 사용 이력 기록은 끊기지 않는다 (중지 = 관찰만 하는 상태).
"""
from __future__ import annotations

import logging
import os
import threading
import time
from typing import Callable

from pcrm import config
from pcrm.app import Controller
from pcrm.control.executor import ActionExecutor
from pcrm.control.policy import PolicyEngine, RunMode
from pcrm.model import Protection
from pcrm.store.db import Store

log = logging.getLogger(__name__)
ALTERNATE_EVERY_S = 3600.0


class Runtime:
    def __init__(self, store: Store, source, proc_control, bridge, collector, registry,
                 predictor=None, clock: Callable[[], float] = time.time) -> None:
        self.store, self.source, self.proc = store, source, proc_control
        self.bridge, self.registry, self.predictor = bridge, registry, predictor
        self._clock = clock
        self.ctl = Controller(collector, registry, store, bridge.state, clock=clock,
                              predictor=predictor)
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self.on_status: Callable[[dict], None] | None = None
        self.status_every = config.RECORD_INTERVAL_S      # 화면은 2초로 줄여 실시간 표시
        self.ctl.bundle_keys = self.store.active_bundle_members()
        # B·C 교대 시험 (NFR-07): 같은 기간에 두 방식을 번갈아 돌려 날짜별 사용 패턴 차이를 줄인다
        self.alternate: tuple[RunMode, ...] | None = None
        self.alternate_every_s = ALTERNATE_EVERY_S
        self._segment_start = 0.0
        self._scenario = "daily"

    @staticmethod
    def for_windows() -> "Runtime":
        from pcrm.bridge.server import BridgeServer, load_or_create_key
        from pcrm.observe.collector import ResourceCollector
        from pcrm.observe.registry import TargetRegistry
        from pcrm.platform.win_control import WindowsProcessControl
        from pcrm.platform.win_procs import WindowsSource
        from pcrm.predict.predictor import ReusePredictor
        store = Store(config.db_path())
        registry = TargetRegistry(store.protections(), self_pids={os.getpid()},
                                  last_active=store.last_active_times())
        bridge = BridgeServer(config.PIPE_ADDRESS, load_or_create_key(config.key_path()))
        source = WindowsSource()
        rt = Runtime(store, source, WindowsProcessControl(), bridge, ResourceCollector(source),
                     registry, ReusePredictor(store, config.data_dir() / "model.json",
                                                   retrain_in_child=True))
        bridge.start()
        return rt

    # ---- 시험(관리) 시작·전환·중지 (I-08) ----
    @property
    def mode(self) -> RunMode | None:
        return self.ctl.engine.mode if self.ctl.engine else None

    def start_alternating(self, modes: tuple[RunMode, ...] = (RunMode.B_FIXED,
                                                              RunMode.C_PERSONAL),
                          scenario: str = "abtest") -> int | None:
        """여러 방식을 정해진 간격으로 번갈아 실행한다. 구간마다 별도 시험(run)으로 기록."""
        with self.lock:
            self.alternate = modes
            # 다시 시작할 때 항상 B부터 하면 B에 시간이 몰리므로, 누적 시간이 적은 방식부터 (D-08)
            hours = {g["mode"]: g["hours"] for g in self.store.mode_comparison(scenario)}
            first = min(modes, key=lambda m: (hours.get(m.value, 0.0), modes.index(m)))
            return self._switch(first, scenario)

    def switch(self, mode: RunMode | None, scenario: str = "daily") -> int | None:
        """현재 시험을 끝내고(낮춘 우선순위 복구) 새 모드로 시작한다. None이면 관찰만."""
        with self.lock:
            self.alternate = None
            return self._switch(mode, scenario)

    def _maybe_rotate(self) -> None:
        if not self.alternate or self.ctl.engine is None:
            return
        if self._clock() - self._segment_start < self.alternate_every_s:
            return
        i = self.alternate.index(self.ctl.engine.mode) if self.ctl.engine.mode in \
            self.alternate else -1
        nxt = self.alternate[(i + 1) % len(self.alternate)]
        log.info("alternate %s -> %s", self.ctl.engine.mode.value, nxt.value)
        self._switch(nxt, self._scenario)

    def _switch(self, mode: RunMode | None, scenario: str) -> int | None:
        with self.lock:
            self._end_run()
            if mode is None:
                return None
            run_id = self.store.next_run_id()
            self._segment_start, self._scenario = self._clock(), scenario
            self.store.start_run(run_id, mode.value, scenario, self._clock())
            self.store.flush()
            ex = ActionExecutor(self.registry.lookup, self.proc, self.bridge.send, self.store,
                                self._clock, avail_mb=lambda: self.source.system()[2],
                                run_id=run_id)
            if r := ex.restore_all("시작 시 복구"):      # 지난번 비정상 종료 대비 (FR-17)
                log.info("restored priorities from ledger: %s", r.after)
            self.bridge.on_event = ex.on_tab_event
            self.ctl.engine, self.ctl.executor, self.ctl.run_id = (
                PolicyEngine(mode=mode), ex, run_id)
            self.ctl.recent = []
            log.info("run start mode=%s run_id=%s", mode.value, run_id)
            return run_id

    def _end_run(self) -> None:
        if self.ctl.engine is None:
            return
        try:
            self.ctl.shutdown()
        except Exception:
            log.exception("shutdown restore failed")
        self.store.end_run(self.ctl.run_id, self._clock())
        self.store.flush()
        log.info("run end run_id=%s", self.ctl.run_id)
        self.ctl.engine = self.ctl.executor = self.ctl.run_id = None
        self.bridge.on_event = None

    # ---- 사용자 명령 ----
    def set_protection(self, key: str, p: Protection) -> None:
        """FR-08: 화면에서 바꾼 설정은 저장하고 다음 평가를 기다리지 않고 반영한다."""
        with self.lock:
            self.store.set_protection(key, p)
            self.store.flush()
            self.registry.set_protection(key, p)
            t = self.registry.lookup(key)
            if t:
                t.protection = p
            if self.ctl.engine:
                for d in self.ctl.engine.on_protection_changed(key, p):
                    self.ctl._apply(d)

    def switch_bundle(self, bundle_id: int | None) -> None:
        """FR-10: 묶음을 바꾸면 다음 주기를 기다리지 않고 재평가한다."""
        with self.lock:
            self.store.set_active_bundle(bundle_id)
            self.store.flush()
            self.ctl.bundle_keys = self.store.active_bundle_members()
            if self.ctl.engine:
                self.ctl.engine.on_bundle_switch()

    # ---- 루프 ----
    def start_loop(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="control", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        interval = config.COLLECT_INTERVAL_S
        next_t = time.monotonic()
        last_status = float("-inf")
        while not self.stop_event.is_set():
            t0 = time.monotonic()
            with self.lock:
                try:
                    self._maybe_rotate()
                    self.ctl.step()
                except Exception:
                    log.exception("control step failed")
                due = t0 - last_status >= self.status_every
                st = self.ctl.status() if self.on_status and due else None
            took = time.monotonic() - t0
            if took > interval * 0.5:
                self.ctl.slow_cycles += 1
                log.warning("slow cycle %.0fms", took * 1000)
            if st is not None and self.on_status:
                last_status = t0
                try:
                    self.on_status(st)
                except Exception:
                    log.exception("status callback failed")
            next_t += interval
            self.stop_event.wait(max(0.0, next_t - time.monotonic()))
            if time.monotonic() - next_t > interval * 5:
                next_t = time.monotonic()

    def close(self) -> None:
        self.stop_event.set()
        if self._thread:
            self._thread.join(5)
        with self.lock:
            self._end_run()
        self.bridge.stop()
        self.store.close()
