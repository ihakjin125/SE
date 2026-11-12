"""명령줄 진입점.

python -m pcrm observe        관찰 모드를 이 창에서 실행 (Ctrl+C로 종료)
python -m pcrm start          관찰 모드를 창 없이 백그라운드로 실행
python -m pcrm stop           백그라운드 관찰 모드 종료
python -m pcrm status         현재 상태와 쌓인 기록 수
python -m pcrm install-host   Edge 연결 프로그램 등록 (최초 1회)
python -m pcrm reset          사용 이력 초기화 (NFR-04)
"""
from __future__ import annotations

import argparse
import json
import logging
import logging.handlers
import os
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from pcrm import config

REPO_ROOT = Path(__file__).resolve().parents[1]


def _setup_logging(console: bool) -> None:
    handlers: list[logging.Handler] = [logging.handlers.RotatingFileHandler(
        config.log_path(), maxBytes=2_000_000, backupCount=2, encoding="utf-8")]
    if console:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def _running_pid() -> int | None:
    import psutil
    try:
        pid = int(config.pid_path().read_text())
    except (OSError, ValueError):
        return None
    try:
        cmd = " ".join(psutil.Process(pid).cmdline())
    except psutil.Error:
        return None
    return pid if "pcrm" in cmd and "observe" in cmd else None


def cmd_observe(args: argparse.Namespace) -> int:
    from pcrm.app import Observer, write_status
    from pcrm.bridge.server import BridgeServer, load_or_create_key
    from pcrm.observe.collector import ResourceCollector
    from pcrm.observe.registry import TargetRegistry
    from pcrm.platform.win_procs import WindowsSource
    from pcrm.store.db import Store

    console = sys.stdout is not None and not args.quiet
    _setup_logging(console)
    log = logging.getLogger("pcrm")
    if (pid := _running_pid()) and pid != os.getpid():
        print(f"이미 실행 중입니다 (pid {pid}).")
        return 1
    config.pid_path().write_text(str(os.getpid()))
    stop_file = config.data_dir() / "observer.stop"
    stop_file.unlink(missing_ok=True)

    store = Store(config.db_path())
    store.set_meta("observe_started", datetime.now().isoformat(timespec="seconds"))
    registry = TargetRegistry(store.protections(), self_pids={os.getpid()})
    bridge = BridgeServer(config.PIPE_ADDRESS, load_or_create_key(config.key_path()))
    bridge.start()
    obs = Observer(ResourceCollector(WindowsSource()), registry, store, bridge.state)
    stop = threading.Event()

    def watch_stop() -> None:   # `python -m pcrm stop`이 만든 파일을 보면 정상 종료
        while not stop.wait(1):
            if stop_file.exists():
                stop.set()
    threading.Thread(target=watch_stop, daemon=True).start()

    def on_status(st: dict) -> None:
        write_status(st)
        if console:
            print(f"[{datetime.now():%H:%M:%S}] CPU {st['cpu_pct']:5.1f}%  "
                  f"MEM {st['mem_pct']:5.1f}%  앱 {st['apps']}  탭 {st['tabs']}  "
                  f"Edge {'연결' if st['edge_connected'] else '미연결'}  "
                  f"활성 {', '.join(st['active']) or '-'}", flush=True)

    log.info("observe start pid=%s db=%s", os.getpid(), config.db_path())
    if console:
        print("관찰 모드 시작. 어떤 앱·탭에도 제어 명령을 보내지 않습니다. 종료: Ctrl+C")
    try:
        obs.run(stop, on_status=on_status)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        bridge.stop()
        store.close()
        stop_file.unlink(missing_ok=True)
        config.pid_path().unlink(missing_ok=True)
        log.info("observe stop cycles=%d slow=%d", obs.cycles, obs.slow_cycles)
    return 0


def cmd_start(args: argparse.Namespace) -> int:
    if pid := _running_pid():
        print(f"이미 실행 중입니다 (pid {pid}).")
        return 0
    pyw = Path(sys.executable).with_name("pythonw.exe")
    exe = str(pyw if pyw.exists() else sys.executable)
    flags = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([exe, "-m", "pcrm", "observe", "--quiet"], cwd=REPO_ROOT,
                     creationflags=flags, close_fds=True)
    for _ in range(20):
        time.sleep(0.5)
        if pid := _running_pid():
            print(f"관찰 모드를 백그라운드에서 시작했습니다 (pid {pid}).")
            return 0
    print(f"시작을 확인하지 못했습니다. 로그를 확인하세요: {config.log_path()}")
    return 1


def cmd_stop(args: argparse.Namespace) -> int:
    pid = _running_pid()
    if not pid:
        print("실행 중이 아닙니다.")
        return 0
    (config.data_dir() / "observer.stop").write_text("stop")
    for _ in range(20):
        time.sleep(0.5)
        if not _running_pid():
            print("관찰 모드를 종료했습니다.")
            return 0
    import psutil
    psutil.Process(pid).terminate()
    print("응답이 없어 강제 종료했습니다.")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    from pcrm.store.db import Store
    pid = _running_pid()
    print(f"관찰 모드: {'실행 중 (pid %d)' % pid if pid else '중지됨'}")
    try:
        st = json.loads(config.status_path().read_text(encoding="utf-8"))
        age = time.time() - st["ts"]
        print(f"마지막 상태 ({age:.0f}초 전): CPU {st['cpu_pct']}%, MEM {st['mem_pct']}%, "
              f"가용 {st['avail_mb']:.0f}MB, 앱 {st['apps']}개, 탭 {st['tabs']}개, "
              f"Edge {'연결' if st['edge_connected'] else '미연결'}, 느린 주기 {st['slow_cycles']}회")
        print("메모리 상위 앱:")
        for name, mb, cpu, ctl in st["top_apps"]:
            print(f"  {name:32} {mb:6} MB  CPU {cpu:5.1f}%  {ctl}")
    except (OSError, ValueError, KeyError):
        print("상태 파일 없음")
    store = Store(config.db_path())
    try:
        print("기록 수:", json.dumps(store.counts(), ensure_ascii=False))
        first = store.first_ts()
        if first:
            print(f"수집 시작: {datetime.fromtimestamp(first):%Y-%m-%d %H:%M}")
        print("최근 24시간 활성화 횟수 상위:")
        for key, n in store.usage_summary(time.time() - 86400):
            print(f"  {key:40} {n}")
    finally:
        store.close()
    return 0


def cmd_install_host(args: argparse.Namespace) -> int:
    from pcrm.bridge.install import install
    for line in install():
        print(line)
    return 0


def cmd_reset(args: argparse.Namespace) -> int:
    from pcrm.store.db import Store
    if _running_pid():
        print("먼저 관찰 모드를 종료하세요 (python -m pcrm stop).")
        return 1
    if input("사용 이력을 모두 지웁니다(대상·보호 설정은 유지). 계속할까요? [y/N] ").lower() != "y":
        return 0
    store = Store(config.db_path())
    store.reset_history()
    store.close()
    print("초기화했습니다.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="pcrm", description="PC 자원 관리 제어기")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("observe", help="관찰 모드 실행")
    p.add_argument("--quiet", action="store_true", help="콘솔 출력 없이 실행")
    p.set_defaults(fn=cmd_observe)
    for name, fn in (("start", cmd_start), ("stop", cmd_stop), ("status", cmd_status),
                     ("install-host", cmd_install_host), ("reset", cmd_reset)):
        sub.add_parser(name).set_defaults(fn=fn)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
