"""U-01 자원 수집·대상 식별 유닛 단위 시험 (UT-01-x)."""
from __future__ import annotations

import struct

from pcrm.model import Control, Kind, Protection, TabState, UsageEvent
from pcrm.observe.collector import ResourceCollector
from pcrm.observe.registry import TargetRegistry
from pcrm.platform.win_procs import EPOCH_DIFF_100NS, parse_process_buffer
from tests.fakes import FakeClock, FakeSource, tab, tabs


def make(src=None, clock=None):
    src = src or FakeSource()
    clock = clock or FakeClock()
    return src, clock, ResourceCollector(src, clock)


def ev(res, kind):
    return sorted(k for _, k, e in res.events if e == kind)


# ---- 수집기 (C-01) ----
def test_cpu_percent_from_delta():
    """UT-01-1 (FR-02): 2초 동안 CPU 시간 2초 증가, 논리 CPU 4개 → 25%."""
    src, clock, col = make()
    src.add(10, "a.exe", cpu_s=5.0)
    assert col.collect().procs[10].cpu_pct == 0.0     # 첫 수집은 기준점
    clock.advance(2); src.add(10, "a.exe", cpu_s=7.0)
    assert col.collect().procs[10].cpu_pct == 25.0


def test_pid_reuse_not_mixed():
    """UT-01-2 (FR-06): 같은 PID라도 시작 시각이 다르면 다른 프로세스로 본다."""
    src, clock, col = make()
    src.add(10, "a.exe", cpu_s=100.0, create=1.0)
    col.collect()
    clock.advance(2); src.add(10, "b.exe", cpu_s=1.0, create=2.0)
    p = col.collect().procs[10]
    assert p.name == "b.exe" and p.cpu_pct == 0.0


def test_snapshot_fields():
    """UT-01-3 (FR-01, FR-03): 전체 CPU·메모리와 전면 PID가 Snapshot에 담긴다."""
    src, clock, col = make()
    src.add(10, "a.exe"); src.fg = 10; src.sys = (33.0, 81.5, 2048.04)
    s = col.collect()
    assert (s.cpu_pct, s.mem_pct, s.avail_mb, s.fg_pid) == (33.0, 81.5, 2048.0, 10)


def test_parse_nt_buffer():
    """UT-01-4 (DC-01): SYSTEM_PROCESS_INFORMATION 구조 해석 (2개 항목, 이름 포인터)."""
    entry = 256
    buf = bytearray(entry * 2 + 64)
    base = 0x10000
    name = "code.exe".encode("utf-16-le")
    buf[entry * 2:entry * 2 + len(name)] = name
    ft = int(1_700_000_000 * 1e7) + EPOCH_DIFF_100NS
    for i, (pid, nxt) in enumerate(((0, entry), (1234, 0))):
        o = i * entry
        struct.pack_into("<I", buf, o, nxt)
        struct.pack_into("<qqq", buf, o + 32, ft if pid else 0, 20_000_000, 10_000_000)
        if pid:
            struct.pack_into("<HHxxxxQ", buf, o + 56, len(name), len(name), base + entry * 2)
        struct.pack_into("<Q", buf, o + 80, pid)
        struct.pack_into("<I", buf, o + 100, 1)
        struct.pack_into("<Q", buf, o + 144, 50 * 2**20)
        struct.pack_into("<Q", buf, o + 200, 60 * 2**20)
    out = parse_process_buffer(bytes(buf), base)
    p = out[1234]
    assert p.name == "code.exe" and p.session_id == 1
    assert abs(p.create_time - 1_700_000_000) < 1e-3 and p.cpu_s == 3.0
    assert (p.ws, p.private) == (50 * 2**20, 60 * 2**20)
    assert out[0].name == "System Idle Process"


# ---- 대상 레지스트리 (C-02) ----
def test_new_targets_protected_by_default():
    """UT-01-5 (FR-09): 처음 보는 대상은 보호 상태로 등록된다."""
    src, clock, col = make()
    src.add(10, "game.exe")
    reg = TargetRegistry()
    res = reg.update(col.collect(), TabState())
    assert [t.key for t in res.new_targets] == ["app:game.exe"]
    assert res.targets[0].protection == Protection.PROTECTED
    res2 = reg.update(col.collect(), TabState())
    assert res2.new_targets == []


def test_saved_protection_kept():
    """UT-01-6 (FR-08): 저장된 허용 설정은 그대로 적용된다."""
    src, clock, col = make()
    src.add(10, "game.exe")
    reg = TargetRegistry({"app:game.exe": Protection.ALLOWED})
    res = reg.update(col.collect(), TabState())
    assert res.new_targets == [] and res.targets[0].protection == Protection.ALLOWED


def test_app_grouping_and_control():
    """UT-01-7 (FR-02, NFR-06, DC-06): 같은 실행 파일은 한 대상, 시스템·브라우저·자기 자신 구분."""
    src, clock, col = make()
    src.add(10, "Code.exe", ws=100); src.add(11, "code.exe", ws=50)
    src.add(20, "msedge.exe"); src.add(30, "explorer.exe"); src.add(40, "pythonw.exe")
    src.add(50, "svchost.exe", session=0); src.add(4, "System", session=0)
    res = TargetRegistry(self_pids={40}).update(col.collect(), TabState())
    by = {t.key: t for t in res.targets}
    assert by["app:code.exe"].ws_bytes == 150 and len(by["app:code.exe"].pids) == 2
    assert by["app:msedge.exe"].control == Control.BROWSER
    assert by["app:explorer.exe"].control == Control.SYSTEM
    assert by["app:pythonw.exe"].control == Control.SELF
    assert "app:svchost.exe" not in by and "app:system" not in by   # 세션 0 제외


def test_activate_deactivate_and_idle():
    """UT-01-8 (FR-23 근거): 전면 앱이 바뀌면 이전 앱 DEACTIVATE, 새 앱 ACTIVATE, 비활성 시간 증가."""
    src, clock, col = make()
    src.add(10, "a.exe"); src.add(20, "b.exe"); src.fg = 10
    reg = TargetRegistry()
    r1 = reg.update(col.collect(), TabState())
    assert ev(r1, UsageEvent.ACTIVATE) == ["app:a.exe"]
    clock.advance(2); src.fg = 20
    r2 = reg.update(col.collect(), TabState())
    assert ev(r2, UsageEvent.DEACTIVATE) == ["app:a.exe"]
    assert ev(r2, UsageEvent.ACTIVATE) == ["app:b.exe"]
    clock.advance(30)
    r3 = reg.update(col.collect(), TabState())
    idle = {t.key: t.idle_s for t in r3.targets}
    assert idle["app:a.exe"] == 32.0 and idle["app:b.exe"] == 0.0   # a는 t=0에 마지막 사용
    assert r3.events == []


def test_create_remove_events():
    """UT-01-9: 앱이 새로 뜨거나 사라지면 CREATE/REMOVE (첫 갱신은 기준점이라 생략)."""
    src, clock, col = make()
    src.add(10, "a.exe")
    reg = TargetRegistry()
    assert ev(reg.update(col.collect(), TabState()), UsageEvent.CREATE) == []
    src.add(20, "b.exe"); del src.procs[10]
    r = reg.update(col.collect(), TabState())
    assert ev(r, UsageEvent.CREATE) == ["app:b.exe"]
    assert ev(r, UsageEvent.REMOVE) == ["app:a.exe"]


def test_tab_active_only_when_edge_foreground_and_focused():
    """UT-01-10 (FR-04, FR-05): 탭은 Edge가 전면이고 포커스된 창의 활성 탭일 때만 사용 중."""
    src, clock, col = make()
    src.add(10, "msedge.exe"); src.add(20, "code.exe")
    st = tabs(tab(1, "github.com", active=True, window=1),
              tab(2, "youtube.com", active=True, window=2),
              tab(3, "naver.com", window=1), tab(4, ""), focused=1)
    reg = TargetRegistry()
    src.fg = 20
    r = reg.update(col.collect(), st)
    assert ev(r, UsageEvent.ACTIVATE) == ["app:code.exe"]
    keys = {t.key for t in r.targets if t.kind == Kind.TAB}
    assert keys == {"tab:github.com", "tab:youtube.com", "tab:naver.com"}   # 호스트 없는 탭 제외
    src.fg = 10
    r = reg.update(col.collect(), st)
    assert ev(r, UsageEvent.ACTIVATE) == ["app:msedge.exe", "tab:github.com"]


def test_same_host_tabs_grouped():
    """UT-01-11: 같은 호스트 탭은 한 대상, 재생·고정은 하나라도 있으면 참."""
    src, clock, col = make()
    st = tabs(tab(1, "youtube.com", audible=True), tab(2, "youtube.com", pinned=True))
    t = [t for t in TargetRegistry().update(col.collect(), st).targets if t.kind == Kind.TAB][0]
    assert t.tab_ids == (1, 2) and t.audible and t.pinned and not t.discarded


def test_disconnect_does_not_remove_tabs():
    """UT-01-12 (FR-18): 확장 연결이 끊겨도 탭 REMOVE를 만들지 않고, 다시 연결돼도 CREATE를 만들지 않는다."""
    src, clock, col = make()
    reg = TargetRegistry()
    st = tabs(tab(1, "github.com"))
    reg.update(col.collect(), st)
    r = reg.update(col.collect(), TabState(connected=False))
    assert r.events == []
    r = reg.update(col.collect(), st)
    assert r.events == []


def test_idle_continues_after_restart():
    """UT-01-13 (DC-14): 저장된 마지막 사용 시각이 있으면 재시작 후에도 비활성 시간이 이어진다."""
    src, clock, col = make()
    src.add(10, "a.exe")
    reg = TargetRegistry(last_active={"app:a.exe": clock.t - 3600})
    t = reg.update(col.collect(), TabState()).targets[0]
    assert t.idle_s == 3600.0


def test_d05_discardable_count():
    """D-05: 다른 창에서 보이는 탭(active)은 내릴 수 있는 탭으로 세지 않는다."""
    src, clock, col = make()
    st = tabs(tab(1, "github.com", active=True, window=2), tab(2, "a.com"), focused=1)
    by = {t.key: t for t in TargetRegistry().update(col.collect(), st).targets}
    assert by["tab:github.com"].extra["discardable"] == 0
    assert by["tab:a.com"].extra["discardable"] == 1
    assert not by["tab:github.com"].active      # Edge가 전면이 아니므로 '사용 중'은 아님
