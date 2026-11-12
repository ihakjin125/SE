"""Windows 실제 환경 시험 (UT-W-x). Windows가 아니면 건너뛴다."""
from __future__ import annotations

import os
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows 전용")


def test_windows_source_reads_self():
    """UT-W-1 (FR-02, DC-01): NtQuery 결과에 이 프로세스가 올바른 이름·작업 집합으로 나온다."""
    import psutil
    from pcrm.platform.win_procs import WindowsSource
    src = WindowsSource()
    procs = src.processes()
    me = procs[os.getpid()]
    assert me.name.lower() == psutil.Process().name().lower()
    assert me.ws > 0 and me.session_id > 0
    assert abs(me.create_time - psutil.Process().create_time()) < 1.0
    assert len(procs) > 50


def test_windows_source_system_and_foreground():
    """UT-W-2 (FR-01, FR-03): 전체 CPU·메모리 값 범위, 전면 창 PID."""
    from pcrm.platform.win_procs import WindowsSource
    src = WindowsSource()
    cpu, mem, avail = src.system()
    assert 0 <= cpu <= 100 and 0 < mem <= 100 and avail > 0
    fg = src.foreground_pid()
    assert fg is None or fg in src.processes()


def test_collect_speed():
    """UT-W-3 (NFR-01): 수집 1회가 2초 주기의 10%(200ms) 안에 끝난다."""
    import time
    from pcrm.observe.collector import ResourceCollector
    from pcrm.platform.win_procs import WindowsSource
    col = ResourceCollector(WindowsSource())
    col.collect()
    t = time.perf_counter()
    for _ in range(5):
        col.collect()
    assert (time.perf_counter() - t) / 5 < 0.2
