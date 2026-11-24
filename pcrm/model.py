"""구성 요소 사이에서 주고받는 데이터 객체 (과제 3 2.4.4 인터페이스 정의).

구성 요소는 이 객체들만 주고받는다(데이터 결합). 전역 상태는 두지 않는다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, IntEnum


class Kind(str, Enum):
    APP = "app"
    TAB = "tab"


class Protection(str, Enum):
    PROTECTED = "PROTECTED"
    ALLOWED = "ALLOWED"


class Control(str, Enum):
    """대상을 제어할 수 있는지 (NFR-06). 보호 설정과 별개로 판단한다."""
    OK = "OK"
    SYSTEM = "SYSTEM"            # 시스템·서비스 프로세스, 셸
    BROWSER = "BROWSER"          # 브라우저 프로세스 전체는 직접 조절하지 않음
    SELF = "SELF"                # 이 관리 프로그램 자신
    UNSUPPORTED = "UNSUPPORTED"  # edge:// 페이지 등


class UsageEvent(str, Enum):
    ACTIVATE = "ACTIVATE"
    DEACTIVATE = "DEACTIVATE"
    CREATE = "CREATE"
    REMOVE = "REMOVE"


@dataclass(frozen=True)
class ProcRaw:
    """플랫폼에서 읽은 한 프로세스의 원시 값 (누적 CPU 시간 포함)."""
    pid: int
    name: str
    create_time: float
    session_id: int
    cpu_s: float
    ws: int
    private: int


@dataclass(frozen=True)
class ProcInfo:
    pid: int
    name: str
    create_time: float
    session_id: int
    ws: int
    private: int
    cpu_pct: float          # 전체 CPU 용량 대비 % (0~100)


@dataclass(frozen=True)
class Snapshot:
    """I-01: 자원 수집기(C-01)가 2초마다 만드는 측정값."""
    ts: float
    cpu_pct: float
    mem_pct: float
    avail_mb: float
    procs: dict[int, ProcInfo]
    fg_pid: int | None


@dataclass(frozen=True)
class TabInfo:
    """I-02: 확장이 보내는 탭 정보. NFR-04에 따라 URL·제목은 없다."""
    tab_id: int
    window_id: int
    host: str
    active: bool
    audible: bool
    pinned: bool
    discarded: bool
    last_accessed: float | None = None

    @staticmethod
    def from_msg(d: dict) -> "TabInfo":
        return TabInfo(int(d["tab_id"]), int(d["window_id"]), d.get("host") or "",
                       bool(d.get("active")), bool(d.get("audible")), bool(d.get("pinned")),
                       bool(d.get("discarded")), d.get("last_accessed"))


@dataclass(frozen=True)
class TabState:
    """확장이 보낸 마지막 탭 목록과 포커스된 창."""
    tabs: tuple[TabInfo, ...] = ()
    focused_window: int | None = None
    connected: bool = False


@dataclass
class Target:
    """I-03: 앱과 탭을 공통으로 다루는 관리 대상 (추상화).

    앱은 실행 파일 이름 하나에 여러 프로세스가 묶이므로 `pids`를 가진다 (DC-06).
    탭은 같은 호스트의 탭들이 하나의 대상이 되므로 `tab_ids`를 가진다.
    """
    key: str
    kind: Kind
    display: str
    protection: Protection = Protection.PROTECTED
    control: Control = Control.OK
    pids: tuple[tuple[int, float], ...] = ()      # (pid, create_time)
    tab_ids: tuple[int, ...] = ()
    ws_bytes: int = 0
    private_bytes: int = 0
    cpu_pct: float = 0.0
    active: bool = False
    audible: bool = False
    pinned: bool = False
    discarded: bool = False
    idle_s: float = 0.0
    extra: dict = field(default_factory=dict)


def app_key(exe_name: str) -> str:
    return "app:" + exe_name.lower()


def tab_key(host: str) -> str:
    return "tab:" + host.lower()


# ---- I-05: 정책 엔진(C-05) → 조치 실행기(C-06)로 넘기는 결정 ----
# 응용 제어 계층과 서비스 계층이 함께 쓰는 인터페이스 객체이므로 여기에 둔다.
# (실행기가 정책 엔진 모듈을 import하면 하위 계층이 상위 계층에 의존하게 된다: TC-DES-02)

class MemState(IntEnum):
    NORMAL = 0
    ELEVATED = 1
    CRITICAL = 2


class ActionKind(str, Enum):
    DISCARD_TAB = "DISCARD_TAB"
    TRIM_WS = "TRIM_WS"
    LOWER_PRIO = "LOWER_PRIO"
    RESTORE_PRIO = "RESTORE_PRIO"

    @property
    def restricting(self) -> bool:
        return self is not ActionKind.RESTORE_PRIO


@dataclass(frozen=True)
class Decision:
    kind: ActionKind
    target_key: str
    reason: str
    mem_state: MemState
    p: float | None = None
