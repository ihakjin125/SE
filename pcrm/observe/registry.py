# ==============================================================================
# 최초 작성자 : 이학진 (22212050)
# 최초 작성일 : 2026-11-12
# 최종 변경일 : 2026-11-17
# 목적       : U-01 대상 레지스트리(C-02): 앱·탭을 관리 대상으로 묶고 사용 이벤트 생성
# 개정 이력  :
#   2026-11-12 ver.01 최초 작성
#   2026-11-12 ver.02 정책 엔진 연결용 lookup 추가
#   2026-11-17 ver.03 내릴 수 있는 탭 수 집계 (D-05)
# ==============================================================================
"""C-02 대상 레지스트리 (U-01). FR-02, FR-05, FR-06, FR-09, FR-23의 근거 기록.

프로세스와 탭을 공통 `Target`으로 묶고, 사용자가 "지금 쓰고 있는" 대상(활성 집합)을
판단해 사용 이벤트(ACTIVATE/DEACTIVATE/CREATE/REMOVE)를 만든다. 저장은 하지 않고
결과만 돌려준다(저장은 호출자가 C-08에 맡김).

- 앱 대상 키: 실행 파일 이름 (`app:code.exe`) — 여러 프로세스를 한 대상으로 묶는다 (DC-06)
- 탭 대상 키: 호스트 이름 (`tab:github.com`) — 같은 호스트의 탭을 한 대상으로 묶는다
- 처음 보는 대상은 사용자가 허용하기 전까지 보호 (FR-09)
- 활성 집합: 전면 창의 앱 + (Edge가 전면이면) 포커스된 Edge 창의 활성 탭
"""
from __future__ import annotations

from dataclasses import dataclass, field

from pcrm.model import (Control, Kind, Protection, Snapshot, TabState, Target, UsageEvent,
                        app_key, tab_key)

BROWSER_EXES = {"msedge.exe"}
# 사용자 세션에서 돌지만 제어하면 안 되는 Windows 구성 요소 (NFR-06)
SYSTEM_EXES = {
    "system", "system idle process", "registry", "secure system", "memory compression",
    "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe",
    "svchost.exe", "dwm.exe", "fontdrvhost.exe", "sihost.exe", "ctfmon.exe", "explorer.exe",
    "taskhostw.exe", "runtimebroker.exe", "shellexperiencehost.exe",
    "startmenuexperiencehost.exe", "searchhost.exe", "textinputhost.exe", "conhost.exe",
    "dllhost.exe", "audiodg.exe", "lockapp.exe", "securityhealthsystray.exe", "msmpeng.exe",
    "applicationframehost.exe", "systemsettings.exe", "smartscreen.exe", "vmmemwsl", "vmmem",
}

Event = tuple[float, str, UsageEvent]


@dataclass
class RegistryResult:
    targets: list[Target]
    events: list[Event]
    new_targets: list[Target]                    # 처음 본 대상 (저장소에 보호 상태로 등록)
    active_keys: frozenset[str] = field(default_factory=frozenset)


class TargetRegistry:
    def __init__(self, protections: dict[str, Protection] | None = None,
                 self_pids: set[int] | None = None,
                 last_active: dict[str, float] | None = None) -> None:
        self._protection: dict[str, Protection] = dict(protections or {})
        self._self_pids = set(self_pids or ())
        self._first_seen: dict[str, float] = {}
        self._last_active: dict[str, float] = dict(last_active or {})   # DC-14
        self._present: set[str] = set()
        self._active: frozenset[str] = frozenset()
        self._started = False
        self._current: dict[str, Target] = {}

    def lookup(self, key: str) -> Target | None:
        """가장 최근 갱신 시점의 대상 (실행기의 실행 직전 재검사용)."""
        return self._current.get(key)

    # ---- 사용자 설정 (FR-08) ----
    def set_protection(self, key: str, p: Protection) -> None:
        self._protection[key] = p

    def protection(self, key: str) -> Protection:
        return self._protection.get(key, Protection.PROTECTED)

    # ---- 갱신 ----
    def update(self, snap: Snapshot, tabs: TabState) -> RegistryResult:
        ts = snap.ts
        targets = self._app_targets(snap) + self._tab_targets(tabs)
        by_key = {t.key: t for t in targets}

        fg_name = snap.procs[snap.fg_pid].name if snap.fg_pid in snap.procs else None
        active: set[str] = set()
        if fg_name:
            active.add(app_key(fg_name))
            if fg_name.lower() in BROWSER_EXES and tabs.connected:
                for tab in tabs.tabs:
                    if tab.active and tab.window_id == tabs.focused_window and tab.host:
                        active.add(tab_key(tab.host))

        new: list[Target] = []
        for t in targets:
            if t.key not in self._first_seen:
                self._first_seen[t.key] = ts
            la = t.extra.get("last_accessed")
            if la and t.key not in active and la > self._last_active.get(t.key, 0.0):
                self._last_active[t.key] = min(la, ts)   # Edge가 아는 마지막 사용 시각
            if t.key not in self._protection:
                self._protection[t.key] = Protection.PROTECTED   # FR-09
                new.append(t)
            t.protection = self._protection[t.key]
            if t.key in active:
                self._last_active[t.key] = ts
            t.active = t.key in active
            t.idle_s = round(ts - self._last_active.get(t.key, self._first_seen[t.key]), 1)

        events: list[Event] = []
        present = set(by_key)
        if not tabs.connected:
            # 확장 연결이 끊기면 탭의 존재 여부를 알 수 없다. REMOVE를 만들지 않고 이전 값을 유지.
            present |= {k for k in self._present if k.startswith("tab:")}
        if self._started:
            events += [(ts, k, UsageEvent.CREATE) for k in sorted(present - self._present)]
            events += [(ts, k, UsageEvent.REMOVE) for k in sorted(self._present - present)]
        events += [(ts, k, UsageEvent.DEACTIVATE) for k in sorted(self._active - active)]
        events += [(ts, k, UsageEvent.ACTIVATE) for k in sorted(active - self._active)]
        self._present, self._active, self._started = present, frozenset(active), True

        targets.sort(key=lambda t: (t.kind != Kind.APP, -t.ws_bytes, t.key))
        self._current = by_key
        return RegistryResult(targets, events, new, self._active)

    def _app_targets(self, snap: Snapshot) -> list[Target]:
        groups: dict[str, Target] = {}
        for p in snap.procs.values():
            if p.session_id == 0 or p.pid in (0, 4) or not p.name:
                continue   # 서비스·커널 영역은 대상 목록에서 제외
            key = app_key(p.name)
            t = groups.get(key)
            if t is None:
                t = groups[key] = Target(key=key, kind=Kind.APP, display=p.name,
                                         control=self._control(p.name))
            t.pids += ((p.pid, p.create_time),)
            t.ws_bytes += p.ws
            t.private_bytes += p.private
            t.cpu_pct = round(t.cpu_pct + p.cpu_pct, 2)
            if p.pid in self._self_pids:
                t.control = Control.SELF
        return list(groups.values())

    @staticmethod
    def _control(name: str) -> Control:
        n = name.lower()
        if n in BROWSER_EXES:
            return Control.BROWSER
        if n in SYSTEM_EXES:
            return Control.SYSTEM
        return Control.OK

    @staticmethod
    def _tab_targets(tabs: TabState) -> list[Target]:
        if not tabs.connected:
            return []
        groups: dict[str, Target] = {}
        for tab in tabs.tabs:
            if not tab.host:
                continue   # edge:// 등 호스트가 없는 탭은 대상이 아님 (DC-04)
            key = tab_key(tab.host)
            t = groups.get(key)
            if t is None:
                t = groups[key] = Target(key=key, kind=Kind.TAB, display=tab.host,
                                         discarded=True, extra={"tabs": []})
            t.tab_ids += (tab.tab_id,)
            t.extra["tabs"].append(tab)
            # 창마다 보이는 탭(active)·재생·고정·이미 내린 탭은 내릴 수 없다 (D-05)
            safe = not (tab.active or tab.audible or tab.pinned or tab.discarded)
            t.extra["discardable"] = t.extra.get("discardable", 0) + int(safe)
            if tab.last_accessed:
                t.extra["last_accessed"] = max(t.extra.get("last_accessed", 0.0),
                                               tab.last_accessed / 1000.0)
            t.audible = t.audible or tab.audible
            t.pinned = t.pinned or tab.pinned
            t.discarded = t.discarded and tab.discarded
        return list(groups.values())
