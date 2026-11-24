"""C-08 이력 저장소 (데이터 중심형 모델, 과제 3 2.4.5). NFR-04: 로컬 SQLite 하나에만 저장.

쓰기는 단일 기록 스레드가 큐에서 꺼내 순서대로 처리한다(동시 쓰기 충돌 방지).
읽기는 별도 연결로 바로 수행한다(WAL 모드).
"""
from __future__ import annotations

import json
import queue
import sqlite3
import threading
import time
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
CREATE TABLE IF NOT EXISTS prio_ledger (
    pid INTEGER NOT NULL, create_time REAL NOT NULL, target_key TEXT NOT NULL,
    original INTEGER NOT NULL, lowered_to INTEGER NOT NULL, PRIMARY KEY (pid, create_time));
CREATE TABLE IF NOT EXISTS protection_changes (
    ts REAL NOT NULL, target_key TEXT NOT NULL, protection TEXT NOT NULL);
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
        init.execute("INSERT OR IGNORE INTO meta VALUES ('protection_log_since', ?)",
                     (str(time.time()),))
        if not init.execute("SELECT 1 FROM meta WHERE k='protection_baseline'").fetchone():
            # 이력을 시작한 시각의 보호 상태를 기준점으로 남긴다. 그 뒤 바뀐 적 없는 대상은
            # 지금 값이 곧 그때 값이다 (TC-REQ-02 3차 실행에서 기준점 누락 발견).
            since = float(init.execute(
                "SELECT v FROM meta WHERE k='protection_log_since'").fetchone()[0])
            init.execute("INSERT INTO protection_changes SELECT ?, target_key, protection "
                         "FROM targets WHERE target_key NOT IN "
                         "(SELECT target_key FROM protection_changes)", (since,))
            init.execute("INSERT INTO meta VALUES ('protection_baseline', '1')")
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
        """보호 설정을 바꾸고 변경 이력을 남긴다 (조치 시점의 보호 상태를 확인하기 위함, TC-REQ-02)."""
        ts = time.time()

        def write(c: sqlite3.Connection) -> None:
            c.execute("UPDATE targets SET protection=? WHERE target_key=?", (p.value, key))
            c.execute("INSERT INTO protection_changes VALUES (?, ?, ?)", (ts, key, p.value))
        self._submit(write)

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

    # ---- 조치 기록 (FR-19, FR-27, FR-28) ----
    def max_action_id(self) -> int:
        return self._query("SELECT COALESCE(MAX(action_id), 0) FROM actions")[0][0]

    def record_action(self, action_id: int, ts: float, run_id: int | None, key: str,
                      kind: str, state: str, reason: str, p: float | None, status: str,
                      before: dict | None, after: dict | None) -> None:
        row = (action_id, ts, run_id, key, kind, state, reason, p, status,
               json.dumps(before) if before is not None else None,
               json.dumps(after) if after is not None else None)
        self._submit(lambda c: c.execute(
            "INSERT INTO actions VALUES (?,?,?,?,?,?,?,?,?,?,?)", row))

    def record_effect(self, action_id: int, offset_s: int, ws: int | None,
                      private: int | None, avail_mb: float | None) -> None:
        row = (action_id, offset_s, ws, private, avail_mb)
        self._submit(lambda c: c.execute(
            "INSERT OR REPLACE INTO action_effects VALUES (?,?,?,?,?)", row))

    def record_return(self, action_id: int, returned_at: float | None,
                      latency_ms: float | None, within_30s: bool) -> None:
        row = (action_id, returned_at, latency_ms, int(within_30s))
        self._submit(lambda c: c.execute(
            "INSERT OR REPLACE INTO returns VALUES (?,?,?,?)", row))

    def regrow_ratio(self, key: str) -> float:
        """가장 최근 작업 집합 줄이기에서 60초 뒤 다시 늘어난 비율 (0=그대로, 1=원래대로)."""
        r = self._query(
            "SELECT a.before, a.after, e.ws_bytes FROM actions a JOIN action_effects e "
            "ON a.action_id = e.action_id AND e.offset_s = 60 "
            "WHERE a.target_key=? AND a.kind='TRIM_WS' AND a.status='OK' "
            "ORDER BY a.ts DESC LIMIT 1", (key,))
        if not r:
            return 0.0
        before, after, ws60 = json.loads(r[0][0])["ws"], json.loads(r[0][1])["ws"], r[0][2]
        freed = before - after
        return max(0.0, min(1.0, (ws60 - after) / freed)) if freed > 0 and ws60 else 0.0

    def recent_actions(self, limit: int = 20) -> list[tuple]:
        return self._query(
            "SELECT a.action_id, a.ts, a.target_key, a.kind, a.status, a.reason, "
            "r.latency_ms, r.within_30s FROM actions a LEFT JOIN returns r "
            "ON a.action_id = r.action_id ORDER BY a.ts DESC LIMIT ?", (limit,))

    # ---- 우선순위 장부 (FR-17: 비정상 종료 후에도 복구) ----
    def ledger_put(self, pid: int, ct: float, key: str, original: int, lowered: int) -> None:
        row = (pid, ct, key, original, lowered)
        self._submit(lambda c: c.execute(
            "INSERT OR REPLACE INTO prio_ledger VALUES (?,?,?,?,?)", row))

    def ledger_delete(self, pid: int, ct: float) -> None:
        self._submit(lambda c: c.execute(
            "DELETE FROM prio_ledger WHERE pid=? AND create_time=?", (pid, ct)))

    def ledger_all(self) -> list[tuple[int, float, str, int, int]]:
        return self._query("SELECT pid, create_time, target_key, original, lowered_to "
                           "FROM prio_ledger")

    # ---- 시험 실행 (FR-29, NFR-07) ----
    def start_run(self, run_id: int, mode: str, scenario: str, ts: float) -> None:
        self._submit(lambda c: c.execute("INSERT INTO runs VALUES (?,?,?,?,NULL)",
                                         (run_id, mode, scenario, ts)))

    def end_run(self, run_id: int, ts: float) -> None:
        self._submit(lambda c: c.execute("UPDATE runs SET ended=? WHERE run_id=?", (ts, run_id)))

    def next_run_id(self) -> int:
        return self._query("SELECT COALESCE(MAX(run_id), 0) + 1 FROM runs")[0][0]

    # ---- 작업 묶음 (FR-07, FR-10) ----
    def create_bundle(self, name: str) -> int:
        self._submit(lambda c: c.execute("INSERT OR IGNORE INTO bundles(name) VALUES (?)",
                                         (name,)))
        self.flush()
        return self._query("SELECT bundle_id FROM bundles WHERE name=?", (name,))[0][0]

    def rename_bundle(self, bundle_id: int, name: str) -> None:
        self._submit(lambda c: c.execute("UPDATE bundles SET name=? WHERE bundle_id=?",
                                         (name, bundle_id)))

    def delete_bundle(self, bundle_id: int) -> None:
        def run(c: sqlite3.Connection) -> None:
            c.execute("DELETE FROM bundle_members WHERE bundle_id=?", (bundle_id,))
            c.execute("DELETE FROM bundles WHERE bundle_id=?", (bundle_id,))
        self._submit(run)
        if self.active_bundle() == bundle_id:
            self.set_active_bundle(None)

    def set_bundle_members(self, bundle_id: int, keys: list[str]) -> None:
        def run(c: sqlite3.Connection) -> None:
            c.execute("DELETE FROM bundle_members WHERE bundle_id=?", (bundle_id,))
            c.executemany("INSERT INTO bundle_members VALUES (?,?)",
                          [(bundle_id, k) for k in sorted(set(keys))])
        self._submit(run)

    def bundles(self) -> list[tuple[int, str, list[str]]]:
        rows = self._query("SELECT b.bundle_id, b.name, m.target_key FROM bundles b LEFT JOIN "
                           "bundle_members m ON b.bundle_id = m.bundle_id ORDER BY b.name, 3")
        out: dict[int, tuple[int, str, list[str]]] = {}
        for bid, name, key in rows:
            out.setdefault(bid, (bid, name, []))
            if key:
                out[bid][2].append(key)
        return list(out.values())

    def active_bundle(self) -> int | None:
        v = self.meta("active_bundle")
        return int(v) if v and v != "null" else None

    def set_active_bundle(self, bundle_id: int | None) -> None:
        self.set_meta("active_bundle", "null" if bundle_id is None else str(bundle_id))

    def active_bundle_members(self) -> frozenset[str]:
        bid = self.active_bundle()
        if bid is None:
            return frozenset()
        return frozenset(k for (k,) in self._query(
            "SELECT target_key FROM bundle_members WHERE bundle_id=?", (bid,)))

    # ---- 화면용 조회 (FR-28, FR-30) ----
    def targets_table(self) -> list[tuple[str, str, str, str, float]]:
        return self._query("SELECT target_key, kind, display_name, protection, first_seen "
                           "FROM targets ORDER BY kind, target_key")

    def resource_series(self, since: float, run_id: int | None = None) -> list[tuple]:
        if run_id is None:
            return self._query("SELECT ts, cpu_pct, mem_pct, mem_state FROM resource_samples "
                               "WHERE ts>=? ORDER BY ts", (since,))
        return self._query("SELECT ts, cpu_pct, mem_pct, mem_state FROM resource_samples "
                           "WHERE run_id=? ORDER BY ts", (run_id,))

    def actions_between(self, since: float, until: float, limit: int = 500) -> list[tuple]:
        return self._query(
            "SELECT a.action_id, a.ts, a.run_id, a.target_key, a.kind, a.state, a.status, "
            "a.reason, a.p_reuse, r.latency_ms, r.within_30s FROM actions a "
            "LEFT JOIN returns r ON a.action_id = r.action_id "
            "WHERE a.ts>=? AND a.ts<=? ORDER BY a.ts DESC LIMIT ?", (since, until, limit))

    def run_summaries(self) -> list[dict]:
        """FR-30: 시험별 자원·조치·복귀 지표. A의 판단(UNEXECUTED)은 조치 수와 따로 센다."""
        runs = self._query("SELECT run_id, mode, scenario, started, ended FROM runs "
                           "ORDER BY run_id DESC")
        out = []
        for run_id, mode, scen, started, ended in runs:
            end = ended or self._query("SELECT MAX(ts) FROM resource_samples WHERE run_id=?",
                                       (run_id,))[0][0] or started
            res = self._query("SELECT AVG(mem_pct), MAX(mem_pct), AVG(cpu_pct), COUNT(*), "
                              "SUM(mem_state='CRITICAL') FROM resource_samples WHERE run_id=?",
                              (run_id,))[0]
            act = self._query(
                "SELECT SUM(status IN ('OK','PARTIAL') AND kind!='RESTORE_PRIO'), "
                "SUM(status='UNEXECUTED' AND kind!='RESTORE_PRIO'), "
                "SUM(status NOT IN ('OK','PARTIAL','UNEXECUTED')) "
                "FROM actions WHERE run_id=?", (run_id,))[0]
            ret = self._query(
                "SELECT COUNT(r.action_id), SUM(r.within_30s), AVG(r.latency_ms) "
                "FROM returns r JOIN actions a ON a.action_id = r.action_id WHERE a.run_id=?",
                (run_id,))[0]
            out.append({
                "run_id": run_id, "mode": mode, "scenario": scen, "started": started,
                "ended": ended, "hours": round(((end or started) - started) / 3600, 2),
                "mem_avg": round(res[0], 1) if res[0] is not None else None,
                "mem_max": res[1], "cpu_avg": round(res[2], 1) if res[2] is not None else None,
                "critical_ratio": round(res[4] / res[3], 3) if res[3] else None,
                "executed": act[0] or 0, "decided_only": act[1] or 0, "failed": act[2] or 0,
                "returns": ret[0] or 0, "returns_30s": ret[1] or 0,
                "latency_ms_avg": round(ret[2], 1) if ret[2] is not None else None,
            })
        return out

    def observed_by_day(self) -> list[tuple[str, int, float, float]]:
        """날짜별 (관찰 시간(h), 평균 메모리, 최대 메모리). 자원 표본 10초 간격 기준."""
        return self._query(
            "SELECT date(ts, 'unixepoch', 'localtime') d, COUNT(*) * 10.0 / 3600, "
            "AVG(mem_pct), MAX(mem_pct) FROM resource_samples GROUP BY d ORDER BY d")

    def usage_by_day(self) -> list[tuple[str, int, int]]:
        return self._query(
            "SELECT date(ts, 'unixepoch', 'localtime') d, SUM(event='ACTIVATE'), "
            "COUNT(DISTINCT CASE WHEN event='ACTIVATE' THEN target_key END) "
            "FROM usage_events GROUP BY d ORDER BY d")

    def mode_comparison(self, scenario: str) -> list[dict]:
        """FR-30, NFR-07: 같은 시나리오의 시험들을 방식별로 합산 (교대 시험의 핵심 지표).
        unnecessary_rate = 30초 안에 다시 쓴 정리 / 실행한 정리."""
        groups: dict[str, dict] = {}
        for r in self.run_summaries():
            if r["scenario"] != scenario or r["hours"] < 0.02:   # 1분 남짓 이하의 빈 시험 제외
                continue
            g = groups.setdefault(r["mode"], {"mode": r["mode"], "runs": 0, "hours": 0.0,
                                              "executed": 0, "decided_only": 0, "returns": 0,
                                              "returns_30s": 0, "_lat": [], "_mem": []})
            g["runs"] += 1; g["hours"] += r["hours"]
            for k in ("executed", "decided_only", "returns", "returns_30s"):
                g[k] += r[k]
            if r["latency_ms_avg"] is not None:
                g["_lat"].append((r["latency_ms_avg"], r["returns"]))
            if r["mem_avg"] is not None:
                g["_mem"].append((r["mem_avg"], r["hours"]))
            g.setdefault("_runs", []).append(r["run_id"])
        out = []
        for g in sorted(groups.values(), key=lambda g: g["mode"]):
            ids = ",".join(str(i) for i in g.pop("_runs", []))
            lat, mem = g.pop("_lat"), g.pop("_mem")
            if ids:
                avail, crit = self._query(
                    f"SELECT AVG(avail_mb), AVG(mem_state='CRITICAL') FROM resource_samples "
                    f"WHERE run_id IN ({ids})")[0]
                g["avail_mb_avg"] = round(avail) if avail is not None else None
                g["critical_ratio"] = round(crit, 3) if crit is not None else None
                kinds = self._query(
                    f"SELECT kind, COUNT(*) FROM actions WHERE run_id IN ({ids}) "
                    f"AND status IN ('OK','PARTIAL') AND kind != 'RESTORE_PRIO' GROUP BY kind")
                g["by_kind"] = dict(kinds)
                ls = sorted(v for (v,) in self._query(
                    f"SELECT r.latency_ms FROM returns r JOIN actions a ON a.action_id=r.action_id "
                    f"WHERE a.run_id IN ({ids}) AND r.latency_ms IS NOT NULL"))
                # 평균은 한두 개의 긴 값(페이지가 늦게 끝나는 경우)에 끌려가므로 중앙값도 함께 (D-09)
                g["latency_ms_median"] = (ls[len(ls) // 2] if len(ls) % 2 else
                                          (ls[len(ls) // 2 - 1] + ls[len(ls) // 2]) / 2) if ls else None
            n = sum(w for _, w in lat)
            g["latency_ms_avg"] = round(sum(v * w for v, w in lat) / n, 1) if n else None
            h = sum(w for _, w in mem)
            g["mem_avg"] = round(sum(v * w for v, w in mem) / h, 1) if h else None
            g["hours"] = round(g["hours"], 2)
            act = g["executed"] or g["decided_only"]
            g["per_hour"] = round(act / g["hours"], 2) if g["hours"] else None
            g["unnecessary_rate"] = round(g["returns_30s"] / g["executed"], 3) \
                if g["executed"] else None
            out.append(g)
        return out

    def scenarios(self) -> list[str]:
        return [s for (s,) in self._query("SELECT DISTINCT scenario FROM runs ORDER BY started DESC")]

    def model_history(self) -> list[tuple]:
        return self._query("SELECT version, trained_at, n_samples, precision, recall, f1, mode "
                           "FROM model_versions ORDER BY version DESC")

    # ---- 조회 ----
    def counts(self) -> dict[str, int]:
        tables = ["targets", "usage_events", "resource_samples", "actions", "samples"]
        return {t: self._query(f"SELECT COUNT(*) FROM {t}")[0][0] for t in tables}

    def usage_summary(self, since: float, limit: int = 15) -> list[tuple[str, int]]:
        return self._query(
            "SELECT target_key, COUNT(*) FROM usage_events WHERE event='ACTIVATE' AND ts>=? "
            "GROUP BY target_key ORDER BY 2 DESC LIMIT ?", (since, limit))

    def last_active_times(self) -> dict[str, float]:
        """대상별 마지막 사용 시각 (재시작 후 비활성 시간을 이어받기 위함, DC-14)."""
        return dict(self._query(
            "SELECT target_key, MAX(ts) FROM usage_events "
            "WHERE event IN ('ACTIVATE', 'DEACTIVATE') GROUP BY target_key"))

    # ---- 예측기 (U-05) ----
    def usage_events(self, since: float) -> list[tuple[float, str, str]]:
        return self._query("SELECT ts, target_key, event FROM usage_events WHERE ts>=? "
                           "ORDER BY ts", (since,))

    def heartbeats(self, since: float) -> list[tuple[float, float]]:
        return self._query("SELECT ts, mem_pct FROM resource_samples WHERE ts>=? ORDER BY ts",
                           (since,))

    def action_return_counts(self, since: float) -> dict[str, tuple[int, int]]:
        """대상별 (실행된 제한 조치 수, 그중 30초 안에 돌아온 수) — 개인화 유예 배수용."""
        rows = self._query(
            "SELECT a.target_key, COUNT(*), COALESCE(SUM(r.within_30s), 0) FROM actions a "
            "LEFT JOIN returns r ON a.action_id = r.action_id "
            "WHERE a.ts>=? AND a.status IN ('OK','PARTIAL') AND a.kind != 'RESTORE_PRIO' "
            "GROUP BY a.target_key", (since,))
        return {k: (n, e) for k, n, e in rows}

    def next_model_version(self) -> int:
        return self._query("SELECT COALESCE(MAX(version), 0) + 1 FROM model_versions")[0][0]

    def record_model(self, version: int, ts: float, rep) -> None:
        row = (version, ts, rep.n_train + rep.n_test, rep.precision, rep.recall, rep.f1,
               ("ACCEPTED " if rep.accepted else "REJECTED ") + rep.mode)
        self._submit(lambda c: c.execute(
            "INSERT OR REPLACE INTO model_versions VALUES (?,?,?,?,?,?,?)", row))

    def first_ts(self) -> float | None:
        return self._query("SELECT MIN(ts) FROM resource_samples")[0][0]

    # ---- 초기화 (NFR-04) ----
    def reset_history(self) -> None:
        def wipe(c: sqlite3.Connection) -> None:
            for t in ("usage_events", "resource_samples", "actions", "action_effects",
                      "returns", "samples", "model_versions", "runs"):   # 장부는 복구용이라 유지
                c.execute(f"DELETE FROM {t}")
        self._submit(wipe)

    def meta(self, k: str) -> str | None:
        r = self._query("SELECT v FROM meta WHERE k=?", (k,))
        return r[0][0] if r else None

    def set_meta(self, k: str, v: Any) -> None:
        val = v if isinstance(v, str) else json.dumps(v)
        self._submit(lambda c: c.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (k, val)))
