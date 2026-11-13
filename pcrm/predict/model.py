"""U-05 재사용 예측 모델: 표준화 + 로지스틱 회귀 (FR-21, FR-24).

학습에는 scikit-learn을 쓰고, 학습된 계수는 JSON으로 저장해 추론은 순수 파이썬으로 한다.
(제어 루프가 scikit-learn을 불러오지 않아 메모리 부담이 작고, 모델 내용을 사람이 읽을 수 있다.)
학습 알고리즘은 이 파일 안에 숨겨 다른 모델로 바꿔도 정책 엔진(U-03)은 그대로 둔다.
"""
from __future__ import annotations

import json
import math
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from pcrm.predict.features import FEATURES, HORIZON_S
from pcrm.predict.labeler import Sample

MIN_SAMPLES = 300      # 설계 가정값: 미달 시 FALLBACK
MIN_HOUR_SPAN_S = 7 * 86400   # 하루 주기를 배우려면 최소 일주일의 이력이 필요
HOUR_IDX = (FEATURES.index("hour_sin"), FEATURES.index("hour_cos"))
MIN_POSITIVES = 30
TRAIN_FRACTION = 0.8
THRESHOLD = 0.5


@dataclass(frozen=True)
class Metrics:
    precision: float
    recall: float
    f1: float

    @staticmethod
    def of(y: list[int], pred: list[int]) -> "Metrics":
        tp = sum(1 for a, b in zip(y, pred) if a and b)
        fp = sum(1 for a, b in zip(y, pred) if not a and b)
        fn = sum(1 for a, b in zip(y, pred) if a and not b)
        p = tp / (tp + fp) if tp + fp else 0.0
        r = tp / (tp + fn) if tp + fn else 0.0
        return Metrics(round(p, 4), round(r, 4), round(2 * p * r / (p + r), 4) if p + r else 0.0)


@dataclass(frozen=True)
class ModelReport:
    version: int | None
    n_train: int
    n_test: int
    n_pos: int
    precision: float
    recall: float
    f1: float
    baseline_f1: float
    accepted: bool
    mode: str                 # "MODEL" | "FALLBACK"
    reason: str
    train_ms: float = 0.0
    coefficients: dict | None = None


@dataclass
class LogisticModel:
    version: int
    mean: list[float]
    scale: list[float]
    coef: list[float]
    intercept: float
    f1: float
    trained_at: float
    threshold: float = THRESHOLD          # 학습 구간에서 고른 판정 기준 (DC-17)
    use_hour: bool = True                 # 이력이 7일 미만이면 시각 특징을 쓰지 않음 (DC-17)

    def _x(self, x: list[float]) -> list[float]:
        if not self.use_hour:
            x = list(x)
            x[HOUR_IDX[0]] = x[HOUR_IDX[1]] = 0.0
        return x

    def predict_proba(self, x: list[float]) -> float:
        z = self.intercept + sum(c * (v - m) / s for c, v, m, s in
                                 zip(self.coef, self._x(x), self.mean, self.scale))
        return 1.0 / (1.0 + math.exp(-max(-50.0, min(50.0, z))))

    def save(self, path: Path) -> None:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({**asdict(self), "features": FEATURES}, indent=1),
                       encoding="utf-8")
        tmp.replace(path)

    @staticmethod
    def load(path: Path) -> "LogisticModel | None":
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if tuple(d.pop("features", ())) != FEATURES:
            return None          # 특징 구성이 바뀐 옛 모델은 쓰지 않는다
        return LogisticModel(**d)


def split_by_time(samples: list[Sample]) -> tuple[list[Sample], list[Sample]]:
    """앞 80%로 학습, 뒤로 시험. 예측 구간(5분)이 경계를 넘는 표본은 양쪽 모두에서 뺀다."""
    s = sorted(samples, key=lambda x: x.ts)
    cut = s[int(len(s) * TRAIN_FRACTION)].ts
    train = [x for x in s if x.ts + HORIZON_S <= cut]
    test = [x for x in s if x.ts >= cut + HORIZON_S]
    return train, test


def _best_threshold(scores: list[float], y: list[int]) -> float:
    """학습 구간에서 F1이 최대가 되는 판정 기준. 기준선의 h와 같은 방식으로 고른다."""
    cands = sorted(set(round(v, 3) for v in scores))
    best_t, best = THRESHOLD, -1.0
    for t in cands[:: max(1, len(cands) // 200)]:
        f = Metrics.of(y, [int(v >= t) for v in scores]).f1
        if f > best:
            best_t, best = t, f
    return best_t


def _idle_baseline(train: list[Sample], test: list[Sample]) -> float:
    """고정 규칙 기준선: '비활성 시간이 h 이하이면 곧 다시 쓴다'. h는 학습 구간에서 F1이 최대인 값."""
    cands = sorted({round(x.x[0], 2) for x in train})
    best_h, best = cands[0] if cands else 0.0, -1.0
    for h in cands[:: max(1, len(cands) // 200)]:
        f = Metrics.of([x.label for x in train], [int(x.x[0] <= h) for x in train]).f1
        if f > best:
            best_h, best = h, f
    return Metrics.of([x.label for x in test], [int(x.x[0] <= best_h) for x in test]).f1


def train_and_evaluate(samples: list[Sample], current: LogisticModel | None,
                       version: int) -> tuple[ModelReport, LogisticModel | None]:
    """FR-24: 새 모델은 시험 F1이 기존 모델과 고정 규칙 기준선 이상일 때만 채택한다."""
    labeled = [s for s in samples if s.label is not None]
    pos = sum(s.label for s in labeled)
    if len(labeled) < MIN_SAMPLES or pos < MIN_POSITIVES:
        return ModelReport(None, len(labeled), 0, pos, 0, 0, 0, 0, False, "FALLBACK",
                           f"표본 부족 ({len(labeled)}/{MIN_SAMPLES}, 정답 {pos}/{MIN_POSITIVES})"
                           ), current
    train, test = split_by_time(labeled)
    if sum(s.label for s in train) < 5 or not test or sum(s.label for s in test) == 0:
        return ModelReport(None, len(train), len(test), pos, 0, 0, 0, 0, False, "FALLBACK",
                           "학습·시험 구간 중 한쪽에 정답 예시가 없음"), current

    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    t0 = time.perf_counter()
    use_hour = labeled[-1].ts - labeled[0].ts >= MIN_HOUR_SPAN_S
    probe = LogisticModel(version, [], [], [], 0.0, 0.0, 0.0, use_hour=use_hour)
    pipe = make_pipeline(StandardScaler(),
                         LogisticRegression(class_weight="balanced", max_iter=500))
    pipe.fit([probe._x(s.x) for s in train], [s.label for s in train])
    ms = round((time.perf_counter() - t0) * 1000, 1)
    sc, lr = pipe[0], pipe[1]
    model = LogisticModel(version, [float(v) for v in sc.mean_],
                          [float(v) if v > 0 else 1.0 for v in sc.scale_],
                          [float(v) for v in lr.coef_[0]], float(lr.intercept_[0]), 0.0,
                          time.time(), use_hour=use_hour)
    model.threshold = _best_threshold([model.predict_proba(s.x) for s in train],
                                      [s.label for s in train])
    y = [s.label for s in test]
    m = Metrics.of(y, [int(model.predict_proba(s.x) >= model.threshold) for s in test])
    model.f1 = m.f1
    base = _idle_baseline(train, test)
    cur = 0.0
    if current is not None:
        cur = Metrics.of(y, [int(current.predict_proba(s.x) >= current.threshold)
                             for s in test]).f1
    ok = m.f1 >= max(cur, base) and m.f1 > 0
    coefs = {f: round(c, 3) for f, c in zip(FEATURES, model.coef)}
    reason = (f"채택: F1 {m.f1} ≥ 기준선 {base}" + (f", 기존 {cur}" if current else "") if ok else
              f"보류: F1 {m.f1} < max(기준선 {base}, 기존 {cur})")
    reason += f" (판정 기준 {model.threshold}, 시각 특징 {'사용' if use_hour else '미사용: 이력 7일 미만'})"
    rep = ModelReport(version if ok else None, len(train), len(test), pos, m.precision,
                      m.recall, m.f1, base, ok, "MODEL" if (ok or current) else "FALLBACK",
                      reason, ms, coefs)
    return rep, (model if ok else current)
