"""C-08 이력 저장소 (데이터 중심형 모델, 과제 3 2.4.5). NFR-04: 로컬 SQLite 하나에만 저장.

쓰기는 단일 기록 스레드가 큐에서 꺼내 순서대로 처리한다(동시 쓰기 충돌 방지).
읽기는 별도 연결로 바로 수행한다(WAL 모드).
"""
from __future__ import annotations

import json
import queue
import sqlite3
import threading
from pathlib import Path
from typing import Any, Callable

from pcrm.model import Protection, Target, UsageEvent

SCHEMA_VERSION = 1
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS targets (
    target_key TEXT PRIMARY KEY, kind TEXT NOT NULL, display_name TEXT,
    protection TEXT NOT NULL DEFAULT 'PROTECTED', first_seen REAL NOT NULL);
CREATE TABLE IF NOT EXISTS bundles (bundle_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS bundle_members (
    bundle_id INTEGER NOT NULL REFERENCES bundles(bundle_id) ON DELETE CASCADE,
    target_key TEXT NOT NULL, PRIMARY KEY (bundle_id, target_key));
CREATE TABLE IF NOT EXISTS resource_samples (
    ts REAL NOT NULL, cpu_pct REAL, mem_pct REAL, avail_mb REAL,
    mem_state TEXT, cpu_state TEXT, run_id INTEGER);
CREATE INDEX IF NOT EXISTS ix_res_ts ON resource_samples(ts);
CREATE TABLE IF NOT EXISTS usage_events (
    ts REAL NOT NULL, target_key TEXT NOT NULL, event TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_use_key_ts ON usage_events(target_key, ts);
CREATE INDEX IF NOT EXISTS ix_use_ts ON usage_events(ts);
CREATE TABLE IF NOT EXISTS actions (
    action_id INTEGER PRIMARY KEY, ts REAL NOT NULL, run_id INTEGER, target_key TEXT NOT NULL,
    kind TEXT NOT NULL, state TEXT, reason TEXT, p_reuse REAL, status TEXT,
    before TEXT, after TEXT);
CREATE TABLE IF NOT EXISTS action_effects (
    action_id INTEGER NOT NULL, offset_s INTEGER NOT NULL, ws_bytes INTEGER,
    private_bytes INTEGER, avail_mb REAL, PRIMARY KEY (action_id, offset_s));
CREATE TABLE IF NOT EXISTS returns (
    action_id INTEGER PRIMARY KEY, returned_at REAL, latency_ms REAL, within_30s INTEGER);
CREATE TABLE IF NOT EXISTS samples (
    sample_id INTEGER PRIMARY KEY, ts REAL NOT NULL, target_key TEXT NOT NULL,
    features TEXT NOT NULL, label INTEGER);
CREATE TABLE IF NOT EXISTS model_versions (
    version INTEGER PRIMARY KEY, trained_at REAL, n_samples INTEGER, precision REAL,
    recall REAL, f1 REAL, mode TEXT);
CREATE TABLE IF NOT EXISTS runs (
    run_id INTEGER PRIMARY KEY, mode TEXT NOT NULL, scenario TEXT, started REAL, ended REAL);
"""
_STOP = object()


class Store:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        init = sqlite3.connect(self.path)
        init.execute("PRAGMA journal_mode=WAL")
        init.executescript(SCHEMA)
        init.execute("INSERT OR IGNORE INTO meta VALUES ('schema_version', ?)",
                     (str(SCHEMA_VERSION),))
        init.commit()
        init.close()
        self._q: queue.Queue = queue.Queue()
        self._error: BaseException | None = None
        self._writer = threading.Thread(target=self._write_loop, name="store-writer",
                                        daemon=True)
        self._writer.start()
        self._read = sqlite3.connect(self.path, check_same_thread=False)
        self._read_lock = threading.Lock()

    # ---- 기록 스레드 ----
    def _write_loop(self) -> None:
        con = sqlite3.connect(self.path)
        con.execute("PRAGMA foreign_keys=ON")
        while True:
            item = self._q.get()
            if item is _STOP:
                con.commit(); con.close(); self._q.task_done(); return
            try:
                item(con)
                if self._q.empty():
                    con.commit()   # 쌓인 쓰기를 한 번에 커밋
            except BaseException as e:   # 기록 실패가 제어 루프를 멈추지 않게 보관만 한다
                self._error = e
            finally:
                self._q.task_done()

    def _submit(self, fn: Callable[[sqlite3.Connection], Any]) -> None:
        self._q.put(fn)

    def flush(self) -> None:
        self._q.join()
        if self._error:
            e, self._error = self._error, None
            raise e

    def close(self) -> None:
        self._q.put(_STOP)
        self._writer.join(5)
        self._read.close()

    def _query(self, sql: str, args: tuple = ()) -> list[tuple]:
        with self._read_lock:
            return self._read.execute(sql, args).fetchall()

    # ---- 대상·보호 (FR-08, FR-09) ----
    def add_targets(self, targets: list[Target], ts: float) -> None:
        rows = [(t.key, t.kind.value, t.display, t.protection.value, ts) for t in targets]
        self._submit(lambda c: c.executemany(
            "INSERT OR IGNORE INTO targets VALUES (?,?,?,?,?)", rows))

    def set_protection(self, key: str, p: Protection) -> None:
        self._submit(lambda c: c.execute(
            "UPDATE targets SET protection=? WHERE target_key=?", (p.value, key)))

    def protections(self) -> dict[str, Protection]:
        return {k: Protection(v) for k, v in
                self._query("SELECT target_key, protection FROM targets")}

    # ---- 관찰 기록 (FR-01, FR-20, FR-23) ----
    def record_usage(self, events: list[tuple[float, str, UsageEvent]]) -> None:
        if not events:
            return
        rows = [(ts, k, e.value) for ts, k, e in events]
        self._submit(lambda c: c.executemany("INSERT INTO usage_events VALUES (?,?,?)", rows))

    def record_resource(self, ts: float, cpu: float, mem: float, avail: float,
                        mem_state: str | None = None, cpu_state: str | None = None,
                        run_id: int | None = None) -> None:
        row = (ts, cpu, mem, avail, mem_state, cpu_state, run_id)
        self._submit(lambda c: c.execute(
            "INSERT INTO resource_samples VALUES (?,?,?,?,?,?,?)", row))

    # ---- 조회 ----
    def counts(self) -> dict[str, int]:
        tables = ["targets", "usage_events", "resource_samples", "actions", "samples"]
        return {t: self._query(f"SELECT COUNT(*) FROM {t}")[0][0] for t in tables}

    def usage_summary(self, since: float, limit: int = 15) -> list[tuple[str, int]]:
        return self._query(
            "SELECT target_key, COUNT(*) FROM usage_events WHERE event='ACTIVATE' AND ts>=? "
            "GROUP BY target_key ORDER BY 2 DESC LIMIT ?", (since, limit))

    def first_ts(self) -> float | None:
        return self._query("SELECT MIN(ts) FROM resource_samples")[0][0]

    # ---- 초기화 (NFR-04) ----
    def reset_history(self) -> None:
        def wipe(c: sqlite3.Connection) -> None:
            for t in ("usage_events", "resource_samples", "actions", "action_effects",
                      "returns", "samples", "model_versions", "runs"):
                c.execute(f"DELETE FROM {t}")
        self._submit(wipe)

    def meta(self, k: str) -> str | None:
        r = self._query("SELECT v FROM meta WHERE k=?", (k,))
        return r[0][0] if r else None

    def set_meta(self, k: str, v: Any) -> None:
        val = v if isinstance(v, str) else json.dumps(v)
        self._submit(lambda c: c.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (k, val)))
