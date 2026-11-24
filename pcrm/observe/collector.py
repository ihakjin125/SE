# ==============================================================================
# 최초 작성자 : 이학진 (22212050)
# 최초 작성일 : 2026-11-12
# 최종 변경일 : 2026-11-12
# 목적       : U-01 자원 수집기(C-01): 2초마다 전체·프로세스별 CPU·메모리와 전면 창 수집
# 개정 이력  :
#   2026-11-12 ver.01 최초 작성 (관찰 모드)
# ==============================================================================
"""C-01 자원 수집기 (U-01). FR-01~FR-03, FR-06.

`collect()`는 2초마다 호출되어 Snapshot 하나를 만든다. 프로세스별 CPU%는 직전 수집과의
누적 CPU 시간 차이로 계산하며, PID와 시작 시각이 모두 같을 때만 같은 프로세스로 본다
(PID 재사용으로 인한 식별 오류 방지, FR-06).
"""
from __future__ import annotations

import time
from typing import Callable, Protocol

from pcrm.model import ProcInfo, ProcRaw, Snapshot


class Source(Protocol):
    ncpu: int

    def processes(self) -> dict[int, ProcRaw]: ...
    def system(self) -> tuple[float, float, float]: ...   # cpu_pct, mem_pct, avail_mb
    def foreground_pid(self) -> int | None: ...


class ResourceCollector:
    def __init__(self, source: Source, clock: Callable[[], float] = time.time) -> None:
        self._src = source
        self._clock = clock
        self._prev: dict[int, ProcRaw] = {}
        self._prev_ts: float | None = None

    def collect(self) -> Snapshot:
        ts = self._clock()
        raw = self._src.processes()
        cpu, mem, avail = self._src.system()
        dt = ts - self._prev_ts if self._prev_ts is not None else 0.0
        procs: dict[int, ProcInfo] = {}
        for pid, r in raw.items():
            p = self._prev.get(pid)
            if dt > 0 and p is not None and p.create_time == r.create_time:
                pct = max(0.0, (r.cpu_s - p.cpu_s) / dt / self._src.ncpu * 100)
            else:
                pct = 0.0  # 처음 본 프로세스는 다음 수집부터 계산
            procs[pid] = ProcInfo(pid, r.name, r.create_time, r.session_id, r.ws, r.private,
                                  round(pct, 2))
        self._prev, self._prev_ts = raw, ts
        return Snapshot(ts=ts, cpu_pct=cpu, mem_pct=mem, avail_mb=round(avail, 1),
                        procs=procs, fg_pid=self._src.foreground_pid())
