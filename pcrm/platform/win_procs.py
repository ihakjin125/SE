"""Windows 자원 관찰 (C-01이 사용). 기술 검증 C1·C2에서 확인한 방식이다 (DC-01).

- 프로세스별 값: NtQuerySystemInformation(SystemProcessInformation) 1회 조회 (약 5ms)
- 전체 CPU·메모리: psutil
- 전면 창: GetForegroundWindow → GetWindowThreadProcessId
"""
from __future__ import annotations

import ctypes
import struct
from ctypes import wintypes

import psutil

from pcrm.model import ProcRaw

SystemProcessInformation = 5
STATUS_INFO_LENGTH_MISMATCH = 0xC0000004
EPOCH_DIFF_100NS = 116444736000000000  # 1601-01-01 → 1970-01-01 (100ns 단위)

# SYSTEM_PROCESS_INFORMATION (x64) 필드 위치
_OFF_NEXT, _OFF_TIMES, _OFF_NAME, _OFF_PID, _OFF_SESSION, _OFF_WS, _OFF_PRIVATE = (
    0, 32, 56, 80, 100, 144, 200)


def parse_process_buffer(raw: bytes, base_addr: int) -> dict[int, ProcRaw]:
    """버퍼를 해석한다. 이름 포인터는 같은 버퍼 안을 가리키므로 base_addr로 위치를 구한다."""
    out: dict[int, ProcRaw] = {}
    off = 0
    while True:
        nxt, = struct.unpack_from("<I", raw, off + _OFF_NEXT)
        create, user, kernel = struct.unpack_from("<qqq", raw, off + _OFF_TIMES)
        name_len, _, name_ptr = struct.unpack_from("<HHxxxxQ", raw, off + _OFF_NAME)
        pid, = struct.unpack_from("<Q", raw, off + _OFF_PID)
        session, = struct.unpack_from("<I", raw, off + _OFF_SESSION)
        ws, = struct.unpack_from("<Q", raw, off + _OFF_WS)
        private, = struct.unpack_from("<Q", raw, off + _OFF_PRIVATE)
        name = ""
        if name_ptr and name_len:
            s = name_ptr - base_addr
            name = raw[s:s + name_len].decode("utf-16-le", errors="replace")
        if pid == 0:
            name = "System Idle Process"
        out[pid] = ProcRaw(
            pid=pid, name=name,
            create_time=(create - EPOCH_DIFF_100NS) / 1e7 if create else 0.0,
            session_id=session, cpu_s=(user + kernel) / 1e7, ws=ws, private=private)
        if nxt == 0:
            return out
        off += nxt


class WindowsSource:
    """ResourceCollector가 쓰는 관찰 소스의 Windows 구현."""

    def __init__(self) -> None:
        self._ntdll = ctypes.WinDLL("ntdll")
        self._ntdll.NtQuerySystemInformation.argtypes = [
            ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong)]
        self._ntdll.NtQuerySystemInformation.restype = ctypes.c_ulong
        u32 = ctypes.WinDLL("user32")
        u32.GetForegroundWindow.restype = wintypes.HWND
        u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u32.GetWindowThreadProcessId.restype = wintypes.DWORD
        self._u32 = u32
        self._buf_size = 1 << 20
        self.ncpu = psutil.cpu_count() or 1
        psutil.cpu_percent(None)  # 첫 호출은 기준점

    def processes(self) -> dict[int, ProcRaw]:
        while True:
            buf = ctypes.create_string_buffer(self._buf_size)
            need = ctypes.c_ulong()
            st = self._ntdll.NtQuerySystemInformation(
                SystemProcessInformation, buf, self._buf_size, ctypes.byref(need))
            if st == STATUS_INFO_LENGTH_MISMATCH:
                self._buf_size = max(need.value + 65536, self._buf_size * 2)
                continue
            if st != 0:
                raise OSError(f"NtQuerySystemInformation 0x{st:08X}")
            return parse_process_buffer(buf.raw, ctypes.addressof(buf))

    def system(self) -> tuple[float, float, float]:
        vm = psutil.virtual_memory()
        return psutil.cpu_percent(None), vm.percent, vm.available / 2**20

    def foreground_pid(self) -> int | None:
        hwnd = self._u32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = wintypes.DWORD()
        self._u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value or None
