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


@pytest.fixture
def child():
    """100MB를 점유한 테스트 앱 (실제 앱 대신 사용, 과제 1 위험 대응)."""
    import subprocess
    code = ("import sys,time\nb=bytearray(100*1024*1024)\n"
            "for i in range(0,len(b),4096): b[i]=1\nprint('ready',flush=True)\nsys.stdin.read()")
    p = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, text=True,
                         creationflags=subprocess.CREATE_NO_WINDOW)
    assert p.stdout.readline().strip() == "ready"
    yield p
    p.stdin.close(); p.wait(5)


def test_trim_real_process(child):
    """UT-04-2 실제 (FR-16): EmptyWorkingSet 후 작업 집합이 크게 줄고 전용 바이트는 그대로."""
    import psutil
    from pcrm.platform.win_control import WindowsProcessControl
    ct = psutil.Process(child.pid).create_time()
    ctl = WindowsProcessControl()
    ws0, pr0 = ctl.memory(child.pid, ct)
    ctl.trim(child.pid, ct)
    ws1, pr1 = ctl.memory(child.pid, ct)
    assert ws0 > 90 * 2**20 and ws1 < ws0 / 4
    assert abs(pr1 - pr0) < 8 * 2**20


def test_priority_real_process(child):
    """UT-04-4 실제 (FR-17): BELOW_NORMAL로 낮추고 원래 값으로 복구."""
    import psutil
    from pcrm.platform.win_control import WindowsProcessControl
    ct = psutil.Process(child.pid).create_time()
    ctl = WindowsProcessControl()
    orig = ctl.priority(child.pid, ct)
    ctl.set_priority(child.pid, ct, ctl.lower_to)
    assert ctl.priority(child.pid, ct) == psutil.BELOW_NORMAL_PRIORITY_CLASS
    assert ctl.is_lower(ctl.priority(child.pid, ct), ctl.lower_to)
    ctl.set_priority(child.pid, ct, orig)
    assert ctl.priority(child.pid, ct) == orig


def test_identity_and_denied(child):
    """UT-04-3 실제 (FR-06, FR-18): 시작 시각이 다르면 없는 것으로, 시스템 프로세스는 PermissionError."""
    import psutil
    from pcrm.platform.win_control import WindowsProcessControl
    ctl = WindowsProcessControl()
    ct = psutil.Process(child.pid).create_time()
    assert ctl.alive(child.pid, ct) and not ctl.alive(child.pid, ct - 100)
    with pytest.raises(ProcessLookupError):
        ctl.trim(child.pid, ct - 100)
    lsass = next(p for p in psutil.process_iter(["name"]) if p.info["name"] == "lsass.exe")
    with pytest.raises(PermissionError):
        ctl.trim(lsass.pid, lsass.create_time())
