"""WBS 2.1 기술 검증: 자원 수집·전면 창·작업 집합 줄이기·우선순위 변경 API 확인.

실행: python spikes/win_api_spike.py
결과: spikes/results/win_api_spike_<시각>.json (+ 콘솔 요약)

확인 항목
  S1 환경        Python·psutil 버전, 논리 CPU 수, 전체 RAM
  S2 수집        psutil 전체/프로세스별 CPU·메모리 수집 시간 (FR-01, FR-02, NFR-01)
  S3 전면 창     GetForegroundWindow → PID → 프로세스 이름 (FR-03)
  S4 작업 집합   테스트 앱에 EmptyWorkingSet 요청 → 직후/5초/10초 재측정, 가용 RAM·커밋 변화,
                 다시 접근할 때의 지연(복귀 지연 대리 지표) (FR-16, FR-19)
  S5 우선순위    BELOW_NORMAL 변경 → 확인 → 원래 값 복구 (FR-17)
  S6 권한 거부   System(PID 4) 등 보호 프로세스에 제어 시도 시 오류 코드 (FR-18, NFR-06)
  S7 식별        PID + 시작 시각으로 동일 프로세스 확인 (FR-06)
"""
from __future__ import annotations

import ctypes
import json
import os
import platform
import subprocess
import sys
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

RESULTS_DIR = Path(__file__).resolve().parent / "results"
TEST_ALLOC_MB = 300

# 테스트 앱: 메모리를 할당해 모두 건드린 뒤, 표준 입력 명령으로 다시 접근 시간을 측정한다.
CHILD_CODE = r"""
import sys, time
n = %d * 1024 * 1024
b = bytearray(n)
def touch():
    t = time.perf_counter()
    for i in range(0, n, 4096):
        b[i] = (b[i] + 1) & 255
    return (time.perf_counter() - t) * 1000
touch()
print("ready", flush=True)
for line in sys.stdin:
    cmd = line.strip()
    if cmd == "touch":
        print("%%.2f" %% touch(), flush=True)
    elif cmd == "exit":
        break
""" % TEST_ALLOC_MB

PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_SET_QUOTA = 0x0100
PROCESS_SET_INFORMATION = 0x0200


def mb(x: float) -> float:
    return round(x / 1024 / 1024, 1)


def win_api():
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL
    psapi.EmptyWorkingSet.argtypes = [wintypes.HANDLE]
    psapi.EmptyWorkingSet.restype = wintypes.BOOL
    u32.GetForegroundWindow.restype = wintypes.HWND
    u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u32.GetWindowThreadProcessId.restype = wintypes.DWORD
    return k32, u32, psapi


def empty_working_set(k32, psapi, pid: int) -> dict:
    h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_SET_QUOTA, False, pid)
    if not h:
        return {"ok": False, "stage": "OpenProcess", "error": ctypes.get_last_error()}
    try:
        t = time.perf_counter()
        ok = bool(psapi.EmptyWorkingSet(h))
        err = 0 if ok else ctypes.get_last_error()
        return {"ok": ok, "stage": "EmptyWorkingSet", "error": err,
                "call_ms": round((time.perf_counter() - t) * 1000, 2)}
    finally:
        k32.CloseHandle(h)


def run() -> dict:
    out: dict = {"started": datetime.now().isoformat(timespec="seconds"), "checks": {}}
    c = out["checks"]

    # S1 환경
    try:
        import psutil
    except ImportError:
        out["fatal"] = "psutil 미설치: pip install psutil"
        return out
    vm = psutil.virtual_memory()
    c["S1_env"] = {
        "python": sys.version.split()[0], "executable": sys.executable,
        "platform": platform.platform(), "psutil": psutil.__version__,
        "logical_cpus": psutil.cpu_count(), "total_ram_mb": mb(vm.total),
        "is_admin": bool(ctypes.windll.shell32.IsUserAnAdmin()),
    }
    if os.name != "nt":
        out["fatal"] = "Windows 전용 스크립트"
        return out
    k32, u32, psapi = win_api()

    # S2 수집 비용
    psutil.cpu_percent(None)
    for p in psutil.process_iter():
        try:
            p.cpu_percent(None)
        except psutil.Error:
            pass
    time.sleep(2)
    t = time.perf_counter()
    cpu = psutil.cpu_percent(None)
    vm = psutil.virtual_memory()
    n = denied = 0
    for p in psutil.process_iter(["pid", "name"]):
        try:
            p.cpu_percent(None)
            p.memory_info()
            n += 1
        except psutil.AccessDenied:
            denied += 1
        except psutil.NoSuchProcess:
            pass
    c["S2_collect"] = {
        "cpu_pct": cpu, "mem_pct": vm.percent, "avail_mb": mb(vm.available),
        "processes_ok": n, "processes_denied": denied,
        "collect_ms": round((time.perf_counter() - t) * 1000, 1),
    }

    # S3 전면 창
    hwnd = u32.GetForegroundWindow()
    fpid = wintypes.DWORD()
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(fpid))
    try:
        fname = psutil.Process(fpid.value).name()
    except psutil.Error as e:
        fname = f"error: {e!r}"
    c["S3_foreground"] = {"hwnd": bool(hwnd), "pid": fpid.value, "name": fname}

    # S4 작업 집합 줄이기 (테스트 앱)
    child = subprocess.Popen([sys.executable, "-c", CHILD_CODE], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True,
                             creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        assert child.stdout.readline().strip() == "ready"
        proc = psutil.Process(child.pid)

        def touch_ms() -> float:
            child.stdin.write("touch\n"); child.stdin.flush()
            return float(child.stdout.readline())

        def mem() -> dict:
            mi = proc.memory_info()
            return {"ws_mb": mb(mi.rss), "private_mb": mb(mi.private),
                    "sys_avail_mb": mb(psutil.virtual_memory().available)}

        time.sleep(1)
        warm = touch_ms()
        before = mem()
        res = empty_working_set(k32, psapi, child.pid)
        after = {"0s": mem()}
        time.sleep(5); after["5s"] = mem()
        time.sleep(5); after["10s"] = mem()
        cold = touch_ms()
        after["after_touch"] = mem()
        c["S4_trim"] = {
            "alloc_mb": TEST_ALLOC_MB, "result": res, "before": before, "after": after,
            "touch_ms_before_trim": warm, "touch_ms_after_trim": cold,
            "ws_reduced_mb": round(before["ws_mb"] - after["0s"]["ws_mb"], 1),
            "avail_gain_mb": round(after["0s"]["sys_avail_mb"] - before["sys_avail_mb"], 1),
            "private_change_mb": round(after["0s"]["private_mb"] - before["private_mb"], 1),
        }

        # S5 우선순위 변경·복구
        orig = proc.nice()
        t = time.perf_counter()
        proc.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
        lowered = proc.nice()
        proc.nice(orig)
        restored = proc.nice()
        c["S5_priority"] = {
            "original": int(orig), "lowered": int(lowered), "restored": int(restored),
            "ok": lowered == psutil.BELOW_NORMAL_PRIORITY_CLASS and restored == orig,
            "ms": round((time.perf_counter() - t) * 1000, 2),
        }

        # S7 식별
        ct = proc.create_time()
        c["S7_identity"] = {"pid": child.pid, "create_time": ct,
                            "same": psutil.Process(child.pid).create_time() == ct}
    finally:
        try:
            child.stdin.write("exit\n"); child.stdin.flush()
        except OSError:
            pass
        child.wait(5)
    c["S7_identity"]["after_exit_exists"] = psutil.pid_exists(child.pid) and (
        psutil.Process(child.pid).create_time() == c["S7_identity"]["create_time"]
        if psutil.pid_exists(child.pid) else False)

    # S6 권한 거부
    deny = {"system_pid4_trim": empty_working_set(k32, psapi, 4)}
    for name in ("csrss.exe", "lsass.exe", "MsMpEng.exe"):
        p = next((p for p in psutil.process_iter(["name"]) if p.info["name"] == name), None)
        if p is None:
            continue
        r = {"trim": empty_working_set(k32, psapi, p.pid)}
        try:
            p.nice(p.nice())
            r["nice"] = "ok"
        except psutil.AccessDenied:
            r["nice"] = "AccessDenied"
        except psutil.Error as e:
            r["nice"] = repr(e)
        deny[name] = r
    c["S6_denied"] = deny

    # 이 스크립트 자체 비용
    me = psutil.Process()
    c["self"] = {"rss_mb": mb(me.memory_info().rss)}
    out["finished"] = datetime.now().isoformat(timespec="seconds")
    return out


def summary(r: dict) -> str:
    if "fatal" in r:
        return "실패: " + r["fatal"]
    c = r["checks"]
    s4, s5 = c["S4_trim"], c["S5_priority"]
    lines = [
        f"S1 Python {c['S1_env']['python']} / psutil {c['S1_env']['psutil']} / RAM {c['S1_env']['total_ram_mb']}MB / 관리자 {c['S1_env']['is_admin']}",
        f"S2 수집 {c['S2_collect']['collect_ms']}ms, 프로세스 {c['S2_collect']['processes_ok']}개 (거부 {c['S2_collect']['processes_denied']})",
        f"S3 전면 창 {c['S3_foreground']['name']} (pid {c['S3_foreground']['pid']})",
        f"S4 EmptyWorkingSet {s4['result']['ok']} / WS {s4['before']['ws_mb']}→{s4['after']['0s']['ws_mb']}MB, "
        f"가용 RAM {s4['avail_gain_mb']:+}MB, 재접근 {s4['touch_ms_before_trim']}→{s4['touch_ms_after_trim']}ms",
        f"S5 우선순위 변경·복구 {s5['ok']}",
        f"S6 권한 거부 {json.dumps(c['S6_denied'], ensure_ascii=False)}",
        f"S7 식별 {c['S7_identity']['same']}",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    RESULTS_DIR.mkdir(exist_ok=True)
    try:
        result = run()
    except Exception as e:  # 검증 스크립트이므로 실패 내용도 결과로 남긴다
        import traceback
        result = {"fatal": repr(e), "trace": traceback.format_exc()}
    path = RESULTS_DIR / f"win_api_spike_{datetime.now():%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(summary(result))
    print(f"\n결과 파일: {path}")
