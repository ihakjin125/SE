"""U-05 입력 특징 (FR-20). 모든 특징은 예측 시각 t **이전**에 관찰한 사용 이벤트만 쓴다.

사용 이벤트(ACTIVATE/DEACTIVATE/CREATE/REMOVE)를 대상별로 시간순 보관하고, 이진 탐색으로
t 시점의 값을 계산한다. 학습(과거 시점 재구성)과 추론(현재 시점)이 같은 함수를 쓰므로
학습·추론 사이의 특징 불일치가 없다.
"""
from __future__ import annotations

import bisect
import math
from collections import defaultdict
from datetime import datetime

FEATURES = ("log_idle", "uses_1h", "uses_24h", "active_min_24h", "in_bundle",
            "hour_sin", "hour_cos", "mem_pct", "past_return_5m", "is_tab")
HOUR, DAY = 3600.0, 86400.0
RETURN_LOOKBACK_S = 14 * DAY
HORIZON_S = 300.0


class History:
    """대상별 사용 이벤트 시계열. 이벤트는 시간순으로 추가된다고 가정한다."""

    def __init__(self, events=()) -> None:
        self.act: dict[str, list[float]] = defaultdict(list)
        self.deact: dict[str, list[float]] = defaultdict(list)
        self.presence: dict[str, list[tuple[float, int]]] = defaultdict(list)
        self.first: dict[str, float] = {}
        for ts, key, ev in events:
            self.add(ts, key, ev)

    def add(self, ts: float, key: str, ev) -> None:
        ev = getattr(ev, "value", ev)
        self.first.setdefault(key, ts)
        if ev == "ACTIVATE":
            self.act[key].append(ts)
        elif ev == "DEACTIVATE":
            self.deact[key].append(ts)
        elif ev == "CREATE":
            self.presence[key].append((ts, 1))
        elif ev == "REMOVE":
            self.presence[key].append((ts, 0))

    def copy(self) -> "History":
        h = History()
        h.act.update({k: list(v) for k, v in self.act.items()})
        h.deact.update({k: list(v) for k, v in self.deact.items()})
        h.presence.update({k: list(v) for k, v in self.presence.items()})
        h.first = dict(self.first)
        return h

    def keys(self) -> list[str]:
        return list(self.first)

    # ---- t 시점 조회 (t 포함, t 이후 이벤트는 보지 않음) ----
    @staticmethod
    def _last(xs: list[float], t: float) -> float | None:
        i = bisect.bisect_right(xs, t)
        return xs[i - 1] if i else None

    def is_active(self, key: str, t: float) -> bool:
        la = self._last(self.act.get(key, []), t)
        ld = self._last(self.deact.get(key, []), t)
        return la is not None and (ld is None or la > ld)

    def present(self, key: str, t: float) -> bool:
        if self.first.get(key, math.inf) > t:
            return False
        p = self.presence.get(key)
        if not p:
            return True
        i = bisect.bisect_right(p, (t, 2))
        return True if i == 0 else p[i - 1][1] == 1

    def idle(self, key: str, t: float) -> float:
        if self.is_active(key, t):
            return 0.0
        ld = self._last(self.deact.get(key, []), t)
        return t - (ld if ld is not None else self.first.get(key, t))

    def uses(self, key: str, t: float, window: float) -> int:
        xs = self.act.get(key, [])
        return bisect.bisect_right(xs, t) - bisect.bisect_right(xs, t - window)

    def active_seconds(self, key: str, t: float, window: float) -> float:
        start = t - window
        acts, deacts = self.act.get(key, []), self.deact.get(key, [])
        total = 0.0
        # 창 시작 전에 시작해 아직 이어지는 구간 포함
        i0 = max(0, bisect.bisect_right(acts, start) - 1)
        for a in acts[i0:bisect.bisect_right(acts, t)]:
            j = bisect.bisect_right(deacts, a)
            end = deacts[j] if j < len(deacts) and deacts[j] <= t else t
            if end > start:
                total += end - max(a, start)
        return total

    def past_return_rate(self, key: str, t: float) -> float:
        """지난 14일, 비활성이 된 뒤 5분 안에 돌아온 비율. 5분 창이 t 이전에 끝난 것만 센다."""
        deacts, acts = self.deact.get(key, []), self.act.get(key, [])
        lo = bisect.bisect_left(deacts, t - RETURN_LOOKBACK_S)
        hi = bisect.bisect_right(deacts, t - HORIZON_S)
        n = r = 0
        for d in deacts[lo:hi]:
            n += 1
            j = bisect.bisect_right(acts, d)
            if j < len(acts) and acts[j] <= d + HORIZON_S:
                r += 1
        return (r + 1) / (n + 2)   # 표본이 적을 때 0·1로 치우치지 않게 (라플라스 평활)

    def returned_within(self, key: str, t: float, horizon: float = HORIZON_S) -> bool:
        """정답 라벨: (t, t+horizon] 사이에 다시 활성화되었는가 (FR-23)."""
        xs = self.act.get(key, [])
        i = bisect.bisect_right(xs, t)
        return i < len(xs) and xs[i] <= t + horizon


def features(h: History, key: str, t: float, mem_pct: float,
             in_bundle: bool = False) -> list[float]:
    hour = datetime.fromtimestamp(t)
    hf = (hour.hour + hour.minute / 60) / 24 * 2 * math.pi
    return [
        math.log1p(max(0.0, h.idle(key, t))),
        float(h.uses(key, t, HOUR)),
        float(h.uses(key, t, DAY)),
        h.active_seconds(key, t, DAY) / 60.0,
        1.0 if in_bundle else 0.0,
        math.sin(hf), math.cos(hf),
        mem_pct / 100.0,
        h.past_return_rate(key, t),
        1.0 if key.startswith("tab:") else 0.0,
    ]
