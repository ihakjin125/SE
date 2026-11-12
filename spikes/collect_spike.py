"""WBS 2.1 추가 검증: 프로세스별 수집 비용 (FR-01, FR-02, NFR-01).

1차 검증(win_api_spike)에서 psutil로 348개 프로세스의 CPU·메모리를 읽는 데 6.5초가 걸려
2초 수집 주기(FR-01)를 지킬 수 없었다. 권한이 없는 프로세스마다 psutil이 전체 프로세스
목록을 다시 조회하는 느린 경로로 빠지기 때문으로 추정된다.

대안: NtQuerySystemInformation(SystemProcessInformation) 한 번으로 모든 프로세스의
작업 집합·전용 바이트·CPU 시간·시작 시각을 얻는다. 이 스크립트는
  C1 방식별 소요 시간 (psutil 개별 조회 / psutil process_iter attrs / NtQuery 1회)
  C2 NtQuery 값이 psutil 값과 일치하는지 (접근 가능한 프로세스 기준)
  C3 NtQuery 방식으로 2초마다 20회 수집할 때 이 스크립트 자체의 CPU 사용률
을 측정해 spikes/results/collect_spike_<시각>.json에 남긴다.
"""
from __future__ import annotations

import ctypes
import json
import struct
import sys
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

import psutil

RESULTS_DIR = Path(__file__).resolve().parent / "results"
SystemProcessInformation = 5
STATUS_INFO_LENGTH_MISMATCH = 0xC0000004
EPOCH_DIFF_100NS = 116444736000000000  # 1601-01-01 → 1970-01-01

ntdll = ctypes.WinDLL("ntdll")
ntdll.NtQuerySystemInformation.argtypes = [ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong,
                                           ctypes.POINTER(ctypes.c_ulong)]
ntdll.NtQuerySystemInformation.restype = ctypes.c_ulong
_buf_size = 1 << 20


def nt_processes() -> dict[int, dict]:
    """SYSTEM_PROCESS_INFORMATION(x64) 배열을 한 번에 읽어 pid → 정보 사전으로 변환."""
    global _buf_size
    while True:
        buf = ctypes.create_string_buffer(_buf_size)
        need = ctypes.c_ulong()
        st = ntdll.NtQuerySystemInformation(SystemProcessInformation, buf, _buf_size,
                                            ctypes.byref(need))
        if st == STATUS_INFO_LENGTH_MISMATCH:
            _buf_size = max(need.value + 65536, _buf_size * 2)
            continue
        if st != 0:
            raise OSError(f"NtQuerySystemInformation 0x{st:08X}")
        break
    raw = buf.raw
    base = ctypes.addressof(buf)
    out: dict[int, dict] = {}
    off = 0
    while True:
        nxt, = struct.unpack_from("<I", raw, off)
        create, user, kernel = struct.unpack_from("<qqq", raw, off + 32)
        name_len, _, name_ptr = struct.unpack_from("<HHxxxxQ", raw, off + 56)
        pid, = struct.unpack_from("<Q", raw, off + 80)
        ws, = struct.unpack_from("<Q", raw, off + 144)
        private, = struct.unpack_from("<Q", raw, off + 200)
        name = ""
        if name_ptr and name_len:
            name = raw[name_ptr - base: name_ptr - base + name_len].decode("utf-16-le")
        out[pid] = {
            "name": name or ("System Idle Process" if pid == 0 else ""),
            "create_time": (create - EPOCH_DIFF_100NS) / 1e7 if create else 0.0,
            "cpu_s": (user + kernel) / 1e7,
            "ws": ws, "private": private,
        }
        if nxt == 0:
            break
        off += nxt
    return out


def time_psutil_each() -> tuple[float, int]:
    t = time.perf_counter()
    n = 0
    for p in psutil.process_iter():
        try:
            p.cpu_times(); p.memory_info(); n += 1
        except psutil.Error:
            pass
    return (time.perf_counter() - t) * 1000, n


def time_psutil_attrs() -> tuple[float, int]:
    t = time.perf_counter()
    n = sum(1 for _ in psutil.process_iter(["name", "cpu_times", "memory_info", "create_time"]))
    return (time.perf_counter() - t) * 1000, n


def time_nt() -> tuple[float, int]:
    t = time.perf_counter()
    n = len(nt_processes())
    return (time.perf_counter() - t) * 1000, n


def run() -> dict:
    out: dict = {"started": datetime.now().isoformat(timespec="seconds"), "checks": {}}
    c = out["checks"]
    vm = psutil.virtual_memory()
    c["env"] = {"mem_pct": vm.percent, "avail_mb": round(vm.available / 2**20),
                "logical_cpus": psutil.cpu_count()}

    # C1 방식별 소요 시간 (각 3회)
    c["C1_ms"] = {}
    for label, fn in (("nt_query", time_nt), ("psutil_attrs", time_psutil_attrs),
                      ("psutil_each", time_psutil_each)):
        runs = [fn() for _ in range(3)]
        c["C1_ms"][label] = {"ms": [round(r[0], 1) for r in runs], "processes": runs[-1][1]}

    # C2 값 일치 확인
    nt = nt_processes()
    checked = mismatched = 0
    examples = []
    for p in psutil.process_iter(["pid"]):
        info = nt.get(p.pid)
        if info is None:
            continue
        try:
            with p.oneshot():
                mi = p.memory_info(); ct = p.create_time(); nm = p.name()
        except psutil.Error:
            continue
        checked += 1
        ok = (abs(ct - info["create_time"]) < 1.0 and nm.lower() == info["name"].lower()
              and abs(mi.rss - info["ws"]) <= max(4 * 2**20, 0.1 * mi.rss))
        if not ok:
            mismatched += 1
            if len(examples) < 5:
                examples.append({"pid": p.pid, "psutil": [nm, ct, mi.rss],
                                 "nt": [info["name"], info["create_time"], info["ws"]]})
    c["C2_consistency"] = {"checked": checked, "mismatched": mismatched, "examples": examples}

    # C3 2초 주기 20회 수집 시 자체 CPU 사용률
    me = psutil.Process()
    cpu0 = sum(me.cpu_times()[:2]); wall0 = time.perf_counter()
    prev = nt_processes(); prev_t = time.perf_counter()
    for _ in range(20):
        time.sleep(2)
        cur = nt_processes(); now = time.perf_counter()
        dt = now - prev_t
        # 프로세스별 CPU% (PID+시작 시각이 같을 때만 차분)
        top = sorted(((v["cpu_s"] - prev[k]["cpu_s"]) / dt * 100 / psutil.cpu_count(), v["name"])
                     for k, v in cur.items()
                     if k in prev and k != 0 and prev[k]["create_time"] == v["create_time"])[-3:]
        prev, prev_t = cur, now
    wall = time.perf_counter() - wall0
    cpu = sum(me.cpu_times()[:2]) - cpu0
    c["C3_self_cost"] = {
        "cycles": 20, "wall_s": round(wall, 1),
        "self_cpu_pct_of_total": round(cpu / wall * 100 / psutil.cpu_count(), 3),
        "self_rss_mb": round(me.memory_info().rss / 2**20, 1),
        "last_top3_cpu": [[round(x, 1), n] for x, n in top],
    }
    out["finished"] = datetime.now().isoformat(timespec="seconds")
    return out


if __name__ == "__main__":
    RESULTS_DIR.mkdir(exist_ok=True)
    try:
        r = run()
    except Exception as e:
        import traceback
        r = {"fatal": repr(e), "trace": traceback.format_exc()}
    path = RESULTS_DIR / f"collect_spike_{datetime.now():%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    if "fatal" in r:
        print("실패:", r["fatal"])
    else:
        c = r["checks"]
        print("C1 소요(ms):", json.dumps(c["C1_ms"], ensure_ascii=False))
        print("C2 일치:", c["C2_consistency"]["checked"] - c["C2_consistency"]["mismatched"],
              "/", c["C2_consistency"]["checked"])
        print("C3 자체 CPU:", c["C3_self_cost"]["self_cpu_pct_of_total"], "%")
    print("결과 파일:", path)
