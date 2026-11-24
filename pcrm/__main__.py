"""명령줄 진입점.

python -m pcrm gui            관리 화면 (실시간 상태·작업 묶음·기록 비교)
python -m pcrm run [--mode A|B|C]     이 창에서 실행 (Ctrl+C로 종료). observe는 run의 별칭
python -m pcrm start [--mode A|B|C]   창 없이 백그라운드로 실행 (기본 A: 판단만 기록)
python -m pcrm stop           백그라운드 실행 종료
python -m pcrm targets        관리 대상과 보호·허용 상태
python -m pcrm allow KEY...   조절 허용 / protect KEY... 보호
python -m pcrm actions        최근 조치 이력
python -m pcrm train          재사용 예측 모델 학습·평가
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
    return pid if "pcrm" in cmd and any(w in cmd for w in (" run", "observe", " gui")) else None


def _claim_instance() -> bool:
    if (pid := _running_pid()) and pid != os.getpid():
        print(f"이미 실행 중입니다 (pid {pid}).")
        return False
    config.pid_path().write_text(str(os.getpid()))
    (config.data_dir() / "observer.stop").unlink(missing_ok=True)
    return True


def _release_instance() -> None:
    (config.data_dir() / "observer.stop").unlink(missing_ok=True)
    config.pid_path().unlink(missing_ok=True)


def cmd_run(args: argparse.Namespace) -> int:
    from pcrm.app import write_status
    from pcrm.control.policy import RunMode
    from pcrm.runtime import Runtime

    console = sys.stdout is not None and not args.quiet
    _setup_logging(console)
    log = logging.getLogger("pcrm")
    if not _claim_instance():
        return 1
    rt = Runtime.for_windows()
    run_id = rt.switch(RunMode(args.mode), args.scenario)
    stop_file = config.data_dir() / "observer.stop"

    def watch_stop() -> None:   # `python -m pcrm stop`이 만든 파일을 보면 정상 종료
        while not rt.stop_event.wait(1):
            if stop_file.exists():
                rt.stop_event.set()
    threading.Thread(target=watch_stop, daemon=True).start()
    if args.enter_to_stop:   # bat 안에서 Ctrl+C를 쓰면 bat 자체가 끝나므로 Enter로 종료
        def wait_enter() -> None:
            try:
                input()
            except EOFError:
                return
            rt.stop_event.set()
        threading.Thread(target=wait_enter, daemon=True).start()

    def on_status(st: dict) -> None:
        write_status(st)
        if console:
            print(f"[{datetime.now():%H:%M:%S}] {st['mode']} {st['mem_state']:8} "
                  f"CPU {st['cpu_pct']:5.1f}%  MEM {st['mem_pct']:5.1f}%  앱 {st['apps']}  "
                  f"탭 {st['tabs']}  허용 {len(st['allowed'])}  "
                  f"Edge {'연결' if st['edge_connected'] else '미연결'}", flush=True)
            for r in st["recent"]:
                if r["ts"] > time.time() - 10:
                    print(f"    → {r['kind']} {r['target']} {r['status']}: {r['reason']}")
    rt.on_status = on_status

    log.info("run pid=%s mode=%s run_id=%s", os.getpid(), args.mode, run_id)
    if console:
        print(f"PCRM 시작 (모드 {args.mode}, 시험 #{run_id}). 허용한 대상만 조절합니다.")
    rt.start_loop()
    try:
        while not rt.stop_event.wait(0.5):
            pass
    except KeyboardInterrupt:
        pass
    finally:
        rt.close()
        _release_instance()
        log.info("run stop cycles=%d slow=%d", rt.ctl.cycles, rt.ctl.slow_cycles)
    return 0


def cmd_gui(args: argparse.Namespace) -> int:
    """관리 화면 (C-09). 백그라운드 실행 중이면 넘겨받는다."""
    _setup_logging(False)
    if _running_pid():
        (config.data_dir() / "observer.stop").write_text("stop")
        for _ in range(30):
            time.sleep(0.5)
            if not _running_pid():
                break
    if not _claim_instance():
        return 1
    try:
        from pcrm.ui.main import run_gui
        return run_gui(args.mode)
    finally:
        _release_instance()


def cmd_start(args: argparse.Namespace) -> int:
    if pid := _running_pid():
        print(f"이미 실행 중입니다 (pid {pid}).")
        return 0
    pyw = Path(sys.executable).with_name("pythonw.exe")
    exe = str(pyw if pyw.exists() else sys.executable)
    flags = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([exe, "-m", "pcrm", "run", "--quiet", "--mode", args.mode,
                      "--scenario", args.scenario], cwd=REPO_ROOT,
                     creationflags=flags, close_fds=True)
    for _ in range(20):
        time.sleep(0.5)
        if pid := _running_pid():
            print(f"모드 {args.mode}로 백그라운드에서 시작했습니다 (pid {pid}).")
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
        print(f"모드 {st.get('mode')} (시험 #{st.get('run_id')}), 메모리 상태 {st.get('mem_state')}, "
              f"CPU 상태 {st.get('cpu_state')}, 허용 대상 {len(st.get('allowed', []))}개")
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


def cmd_targets(args: argparse.Namespace) -> int:
    """관리 대상 목록 (마지막 상태 기준). 보호·허용을 정할 때 참고한다."""
    try:
        st = json.loads(config.status_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print("상태 파일 없음. 먼저 start_observer.bat로 실행하세요.")
        return 1
    rows = st.get("targets", [])
    if not args.all:
        rows = [r for r in rows if r["mb"] >= 50 or r["key"].startswith("tab:")]
    print(f"{'대상':42} {'MB':>6} {'CPU%':>5} {'비활성':>8}  설정       비고")
    for r in rows:
        idle = f"{r['idle_s'] / 60:.0f}분" if r["idle_s"] >= 60 else f"{r['idle_s']:.0f}초"
        note = ", ".join(x for x, on in (("사용 중", r["active"]), ("재생 중", r["audible"]),
                                         ("내려감", r["discarded"]),
                                         ("브라우저", r["control"] == "BROWSER")) if on)
        print(f"{r['key']:42} {r['mb']:6} {r['cpu']:5.1f} {idle:>8}  {r['protection']:10} {note}")
    print("\n허용: python -m pcrm allow <대상>   보호: python -m pcrm protect <대상>")
    return 0


def _set_protection(keys: list[str], value: str) -> int:
    from pcrm.model import Protection
    from pcrm.store.db import Store
    store = Store(config.db_path())
    try:
        known = store.protections()
        for k in keys:
            if k not in known:
                print(f"모르는 대상: {k} (python -m pcrm targets로 확인)")
                continue
            store.set_protection(k, Protection(value))
            print(f"{k}: {value}")
        store.flush()
    finally:
        store.close()
    return 0


def cmd_allow(args: argparse.Namespace) -> int:
    return _set_protection(args.keys, "ALLOWED")


def cmd_protect(args: argparse.Namespace) -> int:
    return _set_protection(args.keys, "PROTECTED")


def cmd_actions(args: argparse.Namespace) -> int:
    from pcrm.store.db import Store
    store = Store(config.db_path())
    try:
        for aid, ts, key, kind, status, reason, lat, w30 in store.recent_actions(args.n):
            ret = "" if lat is None else f"  복귀 {lat / 1000:.1f}s{' (30초 내)' if w30 else ''}"
            print(f"#{aid:<5} {datetime.fromtimestamp(ts):%m-%d %H:%M:%S} {kind:12} {status:17} "
                  f"{key}  {reason}{ret}")
    finally:
        store.close()
    return 0


def cmd_train(args: argparse.Namespace) -> int:
    """지금까지 쌓인 사용 기록으로 재사용 예측 모델을 학습·평가한다 (FR-24)."""
    from pcrm.predict.features import FEATURES
    from pcrm.predict.labeler import build_samples
    from pcrm.predict.predictor import HISTORY_DAYS, ReusePredictor
    from pcrm.store.db import Store
    store = Store(config.db_path())
    try:
        pred = ReusePredictor(store, config.data_dir() / "model.json")
        now = time.time()
        samples = build_samples(pred.history.copy(),
                                store.heartbeats(now - HISTORY_DAYS * 86400), now)
        lab = [s for s in samples if s.label is not None]
        print(f"사용 이벤트 {sum(len(v) for v in pred.history.act.values())}회 활성화, "
              f"대상 {len(pred.history.keys())}개")
        print(f"학습 표본 {len(lab)}개 (정답=5분 내 재사용 {sum(s.label for s in lab)}개), "
              f"정답 미확정 {len(samples) - len(lab)}개")
        by_key: dict[str, list[int]] = {}
        for s in lab:
            by_key.setdefault(s.target_key, []).append(s.label)
        print("표본이 많은 대상 (표본 수, 5분 내 재사용 비율):")
        for k, ys in sorted(by_key.items(), key=lambda kv: -len(kv[1]))[:12]:
            print(f"  {k:40} {len(ys):6}  {sum(ys) / len(ys):5.1%}")
        rep = pred.retrain()
        store.flush()
        print()
        print(f"결과: {rep.mode} — {rep.reason}")
        print(f"  학습 {rep.n_train} / 시험 {rep.n_test}, 정밀도 {rep.precision}, "
              f"재현율 {rep.recall}, F1 {rep.f1} (고정 규칙 기준선 F1 {rep.baseline_f1})")
        if rep.coefficients:
            print("  계수 (표준화 후, +면 재사용 확률을 높임):")
            for f in FEATURES:
                print(f"    {f:16} {rep.coefficients[f]:+.3f}")
        if pred.model is not None:
            st = None
            try:
                st = json.loads(config.status_path().read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
            if st:
                from pcrm.model import Kind, Target
                ts = [Target(t["key"], Kind.TAB if t["key"].startswith("tab:") else Kind.APP,
                             t["key"]) for t in st.get("targets", [])]
                p = pred.predict(ts, now, st.get("mem_pct", 70)).p or {}
                print("\n지금 시점 5분 내 재사용 확률 (상위·하위):")
                ranked = sorted(p.items(), key=lambda kv: -kv[1])
                for k, v in ranked[:8] + [("...", None)] + ranked[-5:]:
                    print(f"  {k:40} {'' if v is None else f'{v:6.1%}'}")
    finally:
        store.close()
    return 0


def cmd_retrain(args: argparse.Namespace) -> int:
    """관리 화면이 6시간마다 자식 프로세스로 부르는 재학습. 결과는 last_retrain.json에 남긴다."""
    from dataclasses import asdict

    from pcrm.predict.predictor import ReusePredictor
    from pcrm.store.db import Store
    store = Store(config.db_path())
    try:
        rep = ReusePredictor(store, config.data_dir() / "model.json").retrain()
        store.flush()
        (config.data_dir() / "last_retrain.json").write_text(
            json.dumps(asdict(rep), ensure_ascii=False), encoding="utf-8")
    finally:
        store.close()
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    """수집 현황·시험 비교·모델 기록 요약 (FR-30). 대상 이름은 출력하지 않는다."""
    from pcrm.store.db import Store
    store = Store(config.db_path())
    try:
        print("== 날짜별 관찰 ==")
        use = {d: (n, k) for d, n, k in store.usage_by_day()}
        for d, h, avg, mx in store.observed_by_day():
            n, k = use.get(d, (0, 0))
            print(f"  {d}  관찰 {h:4.1f}시간  메모리 평균 {avg:4.1f}% 최대 {mx:4.1f}%  "
                  f"활성화 {n}회 (대상 {k}개)")
        print("\n== 시험별 비교 ==")
        for r in reversed(store.run_summaries()):
            lat = r["latency_ms_avg"]
            print(f"  #{r['run_id']:<3} {r['mode']} {r['scenario']:8} "
                  f"{datetime.fromtimestamp(r['started']):%m-%d %H:%M} {r['hours']:5.1f}h  "
                  f"메모리 평균 {r['mem_avg']}% 자원부족 {r['critical_ratio']}  "
                  f"실행 {r['executed']} 판단만 {r['decided_only']} 실패·생략 {r['failed']}  "
                  f"복귀 {r['returns']} (30초 내 {r['returns_30s']})  "
                  f"지연 {'-' if lat is None else f'{lat / 1000:.1f}s'}")
        for scen in store.scenarios():
            rows = store.mode_comparison(scen)
            if len(rows) < 2 and scen != "abtest":
                continue
            print(f"\n== 방식별 합산: 시나리오 {scen} ==")
            for g in rows:
                lat, med = g["latency_ms_avg"], g.get("latency_ms_median")
                print(f"  {g['mode']}  구간 {g['runs']}개 {g['hours']:5.1f}h  "
                      f"메모리 평균 {g['mem_avg']}% 가용 {g.get('avail_mb_avg')}MB "
                      f"자원부족 {g.get('critical_ratio')}  "
                      f"정리 {g['executed'] or g['decided_only']}건 (시간당 {g['per_hour']}, "
                      f"{g.get('by_kind', {})})  복귀 {g['returns']} 30초 내 {g['returns_30s']} "
                      f"(비율 {g['unnecessary_rate']})  복귀 지연 평균 "
                      f"{'-' if lat is None else f'{lat / 1000:.1f}s'} 중앙값 "
                      f"{'-' if med is None else f'{med / 1000:.1f}s'}")
        print("\n== 모델 학습 기록 ==")
        for v, ts, n, p, r, f1, mode in store.model_history():
            print(f"  v{v:<3} {datetime.fromtimestamp(ts):%m-%d %H:%M}  표본 {n:6}  "
                  f"P {p:.3f} R {r:.3f} F1 {f1:.3f}  {mode}")
        print("\n기록 수:", json.dumps(store.counts(), ensure_ascii=False))
        print("허용 대상 수:", sum(1 for v in store.protections().values() if v.value == "ALLOWED"))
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
    for name in ("run", "observe", "start"):
        p = sub.add_parser(name)
        p.add_argument("--mode", choices=["A", "B", "C"], default="A",
                       help="A: 판단만 기록, B: 고정 규칙, C: 개인화 (기본 A)")
        p.add_argument("--scenario", default="daily", help="시험 시나리오 이름")
        p.add_argument("--quiet", action="store_true", help="콘솔 출력 없이 실행")
        p.add_argument("--enter-to-stop", action="store_true", help="Enter를 누르면 종료")
        p.set_defaults(fn=cmd_start if name == "start" else cmd_run)
    p = sub.add_parser("gui", help="관리 화면")
    p.add_argument("--mode", choices=["A", "B", "C", "BC", "ABC", ""], default=None,
                   help="시작 모드 (생략하면 지난번 모드, 빈 값이면 관찰만)")
    p.set_defaults(fn=cmd_gui)
    for name, fn in (("stop", cmd_stop), ("status", cmd_status), ("train", cmd_train),
                     ("report", cmd_report), ("retrain", cmd_retrain),
                     ("install-host", cmd_install_host), ("reset", cmd_reset)):
        sub.add_parser(name).set_defaults(fn=fn)
    p = sub.add_parser("targets"); p.add_argument("--all", action="store_true")
    p.set_defaults(fn=cmd_targets)
    for name, fn in (("allow", cmd_allow), ("protect", cmd_protect)):
        p = sub.add_parser(name); p.add_argument("keys", nargs="+"); p.set_defaults(fn=fn)
    p = sub.add_parser("actions"); p.add_argument("-n", type=int, default=20)
    p.set_defaults(fn=cmd_actions)
    p = sub.add_parser("acceptance", help="요구사항 대상 시스템 시험 (과제 4 TC-REQ)")
    p.add_argument("--minutes", type=float, default=10.0, help="자체 자원 측정 시간(분)")
    p.set_defaults(fn=lambda a: __import__("pcrm.acceptance", fromlist=["run"]).run(a.minutes))
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
