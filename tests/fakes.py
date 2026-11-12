"""시험용 가짜 구성 요소 (Windows 없이 단위 시험을 돌리기 위함)."""
from __future__ import annotations

from pcrm.model import ProcRaw, TabInfo, TabState


class FakeClock:
    def __init__(self, t: float = 1000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, s: float) -> None:
        self.t += s


class FakeSource:
    ncpu = 4

    def __init__(self) -> None:
        self.procs: dict[int, ProcRaw] = {}
        self.sys = (10.0, 50.0, 8000.0)
        self.fg: int | None = None

    def add(self, pid: int, name: str, cpu_s: float = 0.0, ws: int = 100 * 2**20,
            create: float = 1.0, session: int = 1, private: int | None = None) -> None:
        self.procs[pid] = ProcRaw(pid, name, create, session, cpu_s, ws,
                                  ws if private is None else private)

    def processes(self) -> dict[int, ProcRaw]:
        return dict(self.procs)

    def system(self) -> tuple[float, float, float]:
        return self.sys

    def foreground_pid(self) -> int | None:
        return self.fg


def tab(tab_id: int, host: str, active: bool = False, window: int = 1, **kw) -> TabInfo:
    return TabInfo(tab_id, window, host, active, kw.get("audible", False),
                   kw.get("pinned", False), kw.get("discarded", False))


def tabs(*items: TabInfo, focused: int | None = 1, connected: bool = True) -> TabState:
    return TabState(tuple(items), focused, connected)
