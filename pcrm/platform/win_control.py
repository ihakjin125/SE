"""Windows 제어 API (C-06만 사용, 정보 은닉). 기술 검증 S4·S5·S6에서 확인한 호출이다.

과제 3은 win_memory.py·win_priority.py 두 파일로 나눴으나, 둘 다 같은 프로세스 핸들·
동일성 확인을 쓰므로 한 파일로 합쳤다 (DC-10).
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

import psutil

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_SET_QUOTA = 0x0100
ACCESS = PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_SET_QUOTA   # EmptyWorkingSet 최소 권한
ERROR_ACCESS_DENIED = 5
BELOW_NORMAL = 0x4000   # psutil.BELOW_NORMAL_PRIORITY_CLASS


class WindowsProcessControl:
    """ProcessControl 구현. 모든 메서드는 (pid, 시작 시각)으로 같은 프로세스인지 먼저 확인한다 (FR-06)."""

    lower_to = BELOW_NORMAL

    def __init__(self) -> None:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        psapi.EmptyWorkingSet.argtypes = [wintypes.HANDLE]
        psapi.EmptyWorkingSet.restype = wintypes.BOOL
        self._k32, self._psapi = k32, psapi

    @staticmethod
    def _proc(pid: int, create_time: float) -> psutil.Process:
        """psutil 예외를 표준 예외로 바꿔 실행기가 psutil을 몰라도 되게 한다."""
        try:
            p = psutil.Process(pid)
            if abs(p.create_time() - create_time) > 1.0:
                raise ProcessLookupError(pid)    # PID가 다른 프로세스에 재사용됨
            return p
        except psutil.NoSuchProcess as e:
            raise ProcessLookupError(pid) from e
        except psutil.AccessDenied as e:
            raise PermissionError(5, "OpenProcess") from e

    def alive(self, pid: int, create_time: float) -> bool:
        try:
            self._proc(pid, create_time)
            return True
        except (psutil.Error, OSError):
            return False

    def memory(self, pid: int, create_time: float) -> tuple[int, int] | None:
        """(작업 집합, 전용 바이트). 없으면 None."""
        try:
            mi = self._proc(pid, create_time).memory_info()
            return mi.rss, mi.private
        except (psutil.Error, OSError):
            return None

    def trim(self, pid: int, create_time: float) -> None:
        self._proc(pid, create_time)
        h = self._k32.OpenProcess(ACCESS, False, pid)
        if not h:
            err = ctypes.get_last_error()
            raise PermissionError(err, "OpenProcess") if err == ERROR_ACCESS_DENIED \
                else OSError(err, "OpenProcess")
        try:
            if not self._psapi.EmptyWorkingSet(h):
                raise OSError(ctypes.get_last_error(), "EmptyWorkingSet")
        finally:
            self._k32.CloseHandle(h)

    def priority(self, pid: int, create_time: float) -> int:
        p = self._proc(pid, create_time)
        try:
            return int(p.nice())
        except psutil.NoSuchProcess as e:
            raise ProcessLookupError(pid) from e
        except psutil.AccessDenied as e:
            raise PermissionError(5, "GetPriorityClass") from e

    def set_priority(self, pid: int, create_time: float, value: int) -> None:
        p = self._proc(pid, create_time)
        try:
            p.nice(value)
        except psutil.NoSuchProcess as e:
            raise ProcessLookupError(pid) from e
        except psutil.AccessDenied as e:
            raise PermissionError(5, "SetPriorityClass") from e

    @staticmethod
    def is_lower(current: int, target: int) -> bool:
        """Windows 우선순위 클래스 값은 크기 순서가 아니므로 순위표로 비교한다."""
        order = {0x40: 0, 0x4000: 1, 0x20: 2, 0x8000: 3, 0x80: 4, 0x100: 5}
        return order.get(current, 2) <= order.get(target, 1)
