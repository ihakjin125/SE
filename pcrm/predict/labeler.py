"""U-05 학습 표본 생성과 정답 라벨 (FR-20, FR-23).

표본은 저장된 사용 이벤트를 시간 순서대로 다시 재생해 만든다 (DC-15). 각 표본 시각 t에서
그때까지의 이벤트만으로 특징을 계산하고, 정답은 (t, t+300초]에 다시 활성화되었는지로 정한다.
PC가 꺼져 있던 구간은 정답을 알 수 없으므로, 자원 표본(10초 간격 심장 박동)이 t+300초까지
끊기지 않고 이어진 표본만 정답을 붙인다.
"""
from __future__ import annotations

import bisect
from dataclasses import dataclass

from pcrm.observe.registry import BROWSER_EXES, SYSTEM_EXES
from pcrm.predict.features import DAY, HORIZON_S, History, features

SAMPLE_EVERY_S = 60.0
MAX_GAP_S = 60.0          # 심장 박동이 이보다 오래 끊기면 PC가 꺼졌거나 잠든 것으로 본다


@dataclass
class Sample:
    ts: float
    target_key: str
    x: list[float]
    label: int | None      # t+300초 전이거나 관찰이 끊겼으면 None


def candidate(key: str) -> bool:
    """학습 대상: 제어 가능한 앱과 탭 (시스템·브라우저 프로세스 제외)."""
    if key.startswith("tab:"):
        return True
    name = key[4:]
    return name not in BROWSER_EXES and name not in SYSTEM_EXES


def observed_until(beats: list[float], t: float, end: float) -> bool:
    """t부터 end까지 심장 박동이 MAX_GAP_S보다 길게 끊기지 않았는가."""
    i = bisect.bisect_right(beats, t)
    prev = t
    while i < len(beats) and beats[i] <= end + MAX_GAP_S:
        if beats[i] - prev > MAX_GAP_S:
            return False
        prev = beats[i]
        if prev >= end:
            return True
        i += 1
    return False


def build_samples(h: History, heartbeats: list[tuple[float, float]], now: float,
                  bundle_keys: frozenset[str] = frozenset()) -> list[Sample]:
    """heartbeats: (ts, mem_pct) 시간순. 60초마다 표본 시각을 고른다."""
    beats = [b[0] for b in heartbeats]
    out: list[Sample] = []
    last = float("-inf")
    keys = [k for k in h.keys() if candidate(k)]
    for ts, mem in heartbeats:
        if ts - last < SAMPLE_EVERY_S:
            continue
        last = ts
        matured = ts + HORIZON_S <= now and observed_until(beats, ts, ts + HORIZON_S)
        for key in keys:
            # 사용 중이거나, 없거나, 지난 14일 한 번도 쓰지 않은 대상은 표본에서 뺀다
            if not h.present(key, ts) or h.is_active(key, ts) or h.uses(key, ts, 14 * DAY) == 0:
                continue
            x = features(h, key, ts, mem, key in bundle_keys)
            label = int(h.returned_within(key, ts)) if matured else None
            out.append(Sample(ts, key, x, label))
    return out
