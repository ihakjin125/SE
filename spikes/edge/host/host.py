"""WBS 2.2 기술 검증: Native Messaging 호스트 (검증용).

Edge 확장이 연결하면 Edge가 이 프로그램을 실행한다. 표준 출력은 메시지 전용이므로
print를 쓰지 않고, 기록은 spikes/results 아래 파일에만 남긴다.

검증 순서
  E1 연결        확장의 hello 수신
  E2 왕복 지연    ping/pong 20회 (I-06 메시지 규약의 기본 비용)
  E3 탭 목록      호스트 이름만 포함된 탭 정보 수신 (FR-04, NFR-04)
  E4 내용 내리기  비활성·비재생·비고정 탭 1개에 discard 명령 → 결과 (FR-15)
  E5 오류 처리    현재 활성 탭과 없는 탭 ID에 discard → 실패가 결과로 돌아오는지 (FR-18)
  E6 이벤트       탭 활성화·변경·닫기 이벤트 수신 (복귀 기록 FR-23의 근거)
"""
from __future__ import annotations

import json
import struct
import sys
import time
from datetime import datetime
from pathlib import Path

RESULTS = Path(__file__).resolve().parents[2] / "results"
RESULTS.mkdir(exist_ok=True)
STAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
OUT = RESULTS / f"edge_spike_{STAMP}.json"
LOG = RESULTS / f"edge_spike_{STAMP}.log"

state: dict = {"started": datetime.now().isoformat(timespec="seconds"), "checks": {},
               "events": [], "pending": {}}
ping_sent: dict[int, float] = {}
rtts: list[float] = []
req_seq = 0


def log(msg: str) -> None:
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%H:%M:%S.%f} {msg}\n")


def save() -> None:
    data = {k: v for k, v in state.items() if k != "pending"}
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def read_msg() -> dict | None:
    raw = sys.stdin.buffer.read(4)
    if len(raw) < 4:
        return None
    (n,) = struct.unpack("=I", raw)
    return json.loads(sys.stdin.buffer.read(n).decode("utf-8"))


def send(msg: dict) -> None:
    data = json.dumps(msg).encode("utf-8")
    sys.stdout.buffer.write(struct.pack("=I", len(data)) + data)
    sys.stdout.buffer.flush()


def discard(tab_id: int, purpose: str) -> None:
    global req_seq
    req_seq += 1
    state["pending"][req_seq] = (purpose, time.perf_counter())
    send({"type": "discard", "req_id": req_seq, "tab_id": tab_id})
    log(f"discard 요청 {purpose} tab={tab_id}")


def on_tabs(tabs: list[dict]) -> None:
    c = state["checks"]
    keys = sorted({k for t in tabs for k in t})
    c["E3_tabs"] = {"count": len(tabs), "fields": keys,
                    "has_url_or_title": any("url" in t or "title" in t for t in tabs),
                    "sample": tabs[:5]}
    if "E4_discard" in c or "E4_waiting" in c and c["E4_waiting"] > 12:
        return
    cand = [t for t in tabs if not t["active"] and not t["audible"] and not t["pinned"]
            and not t["discarded"] and t.get("host")]
    if not cand:
        c["E4_waiting"] = c.get("E4_waiting", 0) + 1
        log("discard 후보 없음 — 탭을 더 열어 주세요")
        return
    cand.sort(key=lambda t: t.get("last_accessed") or 0)
    discard(cand[0]["tab_id"], "E4_discard")
    active = next((t for t in tabs if t["active"]), None)
    if active:
        discard(active["tab_id"], "E5_active_tab")
    discard(987654321, "E5_missing_tab")


def handle(msg: dict) -> None:
    t = msg.get("type")
    c = state["checks"]
    if t == "hello":
        c["E1_connect"] = {"ok": True, "ext_version": msg.get("version"), "ua": msg.get("ua")}
        for i in range(20):
            ping_sent[i] = time.perf_counter()
            send({"type": "ping", "seq": i})
    elif t == "pong":
        rtts.append((time.perf_counter() - ping_sent[msg["seq"]]) * 1000)
        if len(rtts) == 20:
            s = sorted(rtts)
            c["E2_rtt_ms"] = {"min": round(s[0], 2), "median": round(s[10], 2),
                              "max": round(s[-1], 2)}
            send({"type": "get_tabs"})
    elif t == "tabs":
        on_tabs(msg["tabs"])
    elif t == "discard_result":
        purpose, t0 = state["pending"].pop(msg["req_id"], ("?", time.perf_counter()))
        msg["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        c[purpose] = msg
    elif t == "event":
        if len(state["events"]) < 200:
            msg["host_ts"] = datetime.now().isoformat(timespec="seconds")
            state["events"].append(msg)
        # 후보가 없어서 기다리는 중이면 이벤트마다 탭 목록을 다시 받는다
        if "E4_discard" not in c and c.get("E4_waiting"):
            send({"type": "get_tabs"})
    log(f"수신 {t}")
    save()


def main() -> None:
    log(f"호스트 시작 python={sys.version.split()[0]} args={sys.argv[1:]}")
    save()
    while True:
        try:
            msg = read_msg()
        except Exception as e:
            log(f"읽기 오류 {e!r}")
            break
        if msg is None:
            break
        try:
            handle(msg)
        except Exception as e:
            log(f"처리 오류 {e!r} msg={msg}")
    state["finished"] = datetime.now().isoformat(timespec="seconds")
    save()
    log("연결 종료")


if __name__ == "__main__":
    main()
