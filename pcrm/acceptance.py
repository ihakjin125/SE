"""요구사항 대상 시스템·인수 시험 (과제 4, TC-REQ). 실제 Windows PC와 실제 사용 기록으로 확인한다.

- 기록 저장소는 읽기 전용으로 연다 (관리 화면이 켜져 있어도 기록을 바꾸지 않음)
- 관리 프로그램 자체의 CPU·메모리는 실행 중인 관리 화면 프로세스를 바깥에서 측정한다
"""
from __future__ import annotations

import sqlite3
import statistics
import time

from pcrm import config

RESTRICTING = ("DISCARD_TAB", "TRIM_WS", "LOWER_PRIO")
DONE = ("OK", "PARTIAL")


def _db() -> sqlite3.Connection:
    return sqlite3.connect(f"file:{config.db_path()}?mode=ro", uri=True)


def _line(tc: str, req: str, expect: str, actual: str, ok: bool | None) -> None:
    verdict = "통과" if ok else ("실패" if ok is not None else "기록")
    print(f"[{tc}] {req}\n    예상: {expect}\n    실제: {actual}\n    판정: {verdict}\n")


def check_collect() -> None:
    """FR-01·FR-03: 2초 간격으로 6회 수집하고 1회 수집 시간을 잰다."""
    from pcrm.observe.collector import ResourceCollector
    from pcrm.platform.win_procs import WindowsSource
    col = ResourceCollector(WindowsSource())
    took, gaps, last = [], [], None
    for _ in range(6):
        t0 = time.perf_counter()
        s = col.collect()
        took.append((time.perf_counter() - t0) * 1000)
        if last is not None:
            gaps.append(s.ts - last)
        last = s.ts
        time.sleep(max(0.0, 2.0 - (time.perf_counter() - t0)))
    ok = max(took) < 2000 and len(s.procs) > 0 and s.fg_pid is not None
    _line("TC-REQ-03", "FR-01·FR-03 2초 주기 수집과 전면 창 식별",
          "1회 수집 < 2,000ms, 프로세스 목록·CPU·메모리·전면 창 PID가 모두 채워짐",
          f"수집 6회 평균 {statistics.mean(took):.1f}ms 최대 {max(took):.1f}ms, "
          f"간격 평균 {statistics.mean(gaps):.2f}s, 프로세스 {len(s.procs)}개, "
          f"CPU {s.cpu_pct:.1f}% 메모리 {s.mem_pct:.1f}%, 전면 창 PID {s.fg_pid}", ok)


def _pcrm_processes():
    """관리 프로그램을 이루는 프로세스 전부: 관리 화면(pythonw 실행기와 그 자식), Native Messaging 호스트.

    1차 시험에서는 이름이 맞는 첫 프로세스 하나만 쟀는데, 그것이 실제 프로그램이 아니라 13.8MB짜리
    실행기(launcher)였다 (CPU 0%). 그래서 'pcrm'이 들어간 프로세스를 모두 합산한다.
    """
    import os

    import psutil
    out = []
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        cmd = " ".join(p.info.get("cmdline") or [])
        if p.pid != os.getpid() and "pcrm" in cmd and "acceptance" not in cmd \
                and "pytest" not in cmd:
            out.append(p)
    return out


def check_self_usage(minutes: float) -> None:
    """NFR-01·NFR-02: 관리 프로그램 프로세스 전체의 CPU(전체 용량 대비)와 메모리를 minutes분 측정."""
    import psutil
    procs = _pcrm_processes()
    if not procs:
        _line("TC-REQ-04", "NFR-01·NFR-02 자체 자원 사용", "관리 화면이 실행 중",
              "관리 프로그램 프로세스를 찾지 못함 (PCRM.bat 실행 필요)", False)
        return
    ncpu = psutil.cpu_count() or 1

    def cpu_s():
        total = 0.0
        for p in procs:
            try:
                total += sum(p.cpu_times()[:2])
            except psutil.Error:
                pass
        return total

    def rss_mb():
        total = 0.0
        for p in procs:
            try:
                total += p.memory_info().rss / 2**20
            except psutil.Error:
                pass
        return total
    names = ", ".join(sorted({f"{p.name()}({p.memory_info().rss / 2**20:.0f}MB)" for p in procs}))
    end = time.time() + minutes * 60
    t0, c0 = time.time(), cpu_s()
    rss, pcts = [], []
    while time.time() < end:
        time.sleep(10)
        t1, c1 = time.time(), cpu_s()
        pcts.append((c1 - c0) / (t1 - t0) / ncpu * 100)
        rss.append(rss_mb())
        t0, c0 = t1, c1
    avg = statistics.mean(pcts) if pcts else 0.0
    ok = avg <= 3.0 and max(rss) <= 250
    _line("TC-REQ-04", f"NFR-01·NFR-02 자체 자원 사용 ({minutes:g}분, 10초 간격 {len(pcts)}회)",
          "평균 CPU ≤ 3% (전체 논리 CPU 대비), 메모리 ≤ 250MB",
          f"측정 프로세스 {len(procs)}개 [{names}], CPU 합계 평균 {avg:.3f}% 최대 {max(pcts):.3f}%, "
          f"메모리(작업 집합) 합계 평균 {statistics.mean(rss):.1f}MB 최대 {max(rss):.1f}MB, "
          f"논리 CPU {ncpu}개", ok)


def check_protection(con: sqlite3.Connection) -> None:
    """NFR-03·NFR-06: 조치 시점에 보호 대상이었던 대상과 브라우저·시스템 프로세스에 제한 조치 0건.

    조치 시점의 보호 상태는 보호 변경 이력(protection_changes)으로 판단한다. 이력을 남기기 시작한
    시각 이전의 조치는 시점 상태를 알 수 없으므로 따로 센다 (1차 시험의 판정 결함 조치).
    """
    from pcrm.observe.registry import BROWSER_EXES, SYSTEM_EXES
    since_row = con.execute("SELECT v FROM meta WHERE k='protection_log_since'").fetchone()
    since = float(since_row[0]) if since_row else float("inf")
    ph = ",".join("?" * len(RESTRICTING))
    done = con.execute(f"SELECT ts, target_key FROM actions WHERE kind IN ({ph}) "
                       f"AND status IN ('OK','PARTIAL')", RESTRICTING).fetchall()
    bad, before_log = [], []
    for ts, key in done:
        if ts < since:
            before_log.append(key)
            continue
        row = con.execute("SELECT protection FROM protection_changes WHERE target_key=? AND ts<=? "
                          "ORDER BY ts DESC LIMIT 1", (key, ts)).fetchone()
        if row is None or row[0] != "ALLOWED":     # 변경 이력이 없으면 기본값인 보호 상태
            bad.append(key)
    skipped = con.execute("SELECT COUNT(*) FROM actions WHERE status='SKIPPED_PROTECTED'"
                          ).fetchone()[0]
    sys_bad = [k for _, k in done if k.startswith("app:") and
               (k[4:] in BROWSER_EXES or k[4:] in SYSTEM_EXES)]
    _line("TC-REQ-02", "NFR-03·NFR-06 보호 대상·브라우저·시스템 프로세스 보호",
          "조치 시점의 보호 대상과 브라우저·시스템 프로세스에 실행된 제한 조치 0건",
          f"실행된 제한 조치 {len(done)}건: 이력 도입 후 {len(done) - len(before_log)}건 중 보호 대상 "
          f"{len(bad)}건, 이력 도입 전 {len(before_log)}건(판정 불가), 브라우저·시스템 {len(sys_bad)}건, "
          f"실행 직전 보호 확인으로 생략 {skipped}건", not bad and not sys_bad)


def check_privacy(con: sqlite3.Connection) -> None:
    """NFR-04: 저장소에 URL·제목·본문을 담을 열이 없고, 탭은 호스트 이름만 저장."""
    cols = []
    for (tbl,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        cols += [(tbl, c[1]) for c in con.execute(f"PRAGMA table_info({tbl})")]
    bad_cols = [f"{t}.{c}" for t, c in cols if any(w in c.lower() for w in
                                                    ("url", "title", "content", "body"))]
    tabs = [k for (k,) in con.execute("SELECT target_key FROM targets WHERE kind='tab'")]
    bad_tabs = [k for k in tabs if any(ch in k for ch in "/?=#&")]
    _line("TC-REQ-05", "NFR-04 개인정보 (페이지 내용 미수집)",
          "URL·제목·본문 열 0개, 경로·검색어가 섞인 탭 키 0개",
          f"테이블 {len({t for t, _ in cols})}개·열 {len(cols)}개 중 해당 열 {len(bad_cols)}개, "
          f"탭 대상 {len(tabs)}개 중 경로·검색어 포함 {len(bad_tabs)}개", not bad_cols and not bad_tabs)


def check_comparison(con: sqlite3.Connection) -> None:
    """FR-29·NFR-07: 같은 시나리오(abc)에서 A·B·C가 각각 반복 측정되었는가.

    끝나지 않은 구간(PC 종료 등)은 그 구간의 마지막 자원 기록 시각을 끝으로 본다 (report와 같은 기준).
    """
    rows = con.execute(
        "SELECT r.mode, (COALESCE(r.ended, (SELECT MAX(ts) FROM resource_samples s "
        "WHERE s.run_id = r.run_id), r.started) - r.started) / 3600.0 "
        "FROM runs r WHERE r.scenario='abc'").fetchall()
    got: dict[str, list[float]] = {}
    for m, h in rows:
        if h >= 5 / 60:
            got.setdefault(m, []).append(h)
    ok = all(len(got.get(m, [])) >= 2 for m in "ABC")
    _line("TC-REQ-06", "FR-29·NFR-07 A·B·C 반복 비교",
          "시나리오 abc에서 A·B·C 각각 5분 이상 구간 2개 이상",
          ", ".join(f"{m} 구간 {len(got.get(m, []))}개 {sum(got.get(m, [])):.1f}시간" for m in "ABC"),
          ok)


def check_errors(con: sqlite3.Connection) -> None:
    """FR-18: 권한 거부·연결 끊김이 기록되고, 그 뒤에도 관리가 계속되었는가."""
    rows = con.execute("SELECT status, COUNT(*), MAX(ts) FROM actions WHERE status IN "
                       "('DENIED','DISCONNECTED','REFUSED','ERROR') GROUP BY status").fetchall()
    last_err = max((r[2] for r in rows), default=None)
    after = con.execute("SELECT COUNT(*) FROM actions WHERE ts > ?", (last_err or 0,)
                        ).fetchone()[0] if last_err else 0
    _line("TC-REQ-07", "FR-18 오류 생략 후 계속 동작 (실사용 기록)",
          "오류 상태가 기록되고, 마지막 오류 뒤에도 조치 판단이 이어짐",
          (", ".join(f"{s} {n}건" for s, n, _ in rows) or "오류 기록 없음")
          + f", 마지막 오류 이후 조치 기록 {after}건", None if not rows else after > 0)


def run(minutes: float = 10.0) -> int:
    print("== 요구사항 대상 시스템·인수 시험 (실제 PC, 실제 사용 기록) ==\n")
    con = _db()
    try:
        check_protection(con)
        check_privacy(con)
        check_comparison(con)
        check_errors(con)
    finally:
        con.close()
    check_collect()
    check_self_usage(minutes)
    return 0
