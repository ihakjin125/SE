# ==============================================================================
# 최초 작성자 : 이학진 (22212050)
# 최초 작성일 : 2026-11-13
# 최종 변경일 : 2026-11-13
# 목적       : U-05 재사용 예측기(C-07): 5분 내 재사용 확률 예측과 재학습
# 개정 이력  :
#   2026-11-13 ver.01 최초 작성
#   2026-11-13 ver.02 사용 기록 없는 대상 외삽 결함 수정 (D-04)
# ==============================================================================
"""C-07 재사용 예측기 (U-05). 제어 루프가 쓰는 창구.

- observe(): 제어 루프가 만든 사용 이벤트를 받아 이력에 더한다
- predict(): 대상별 5분 내 재사용 확률. 채택된 모델이 없으면 p=None(FALLBACK, FR-25)
- grace(): 개인화 유예 배수 (FR-24)
- retrain(): 저장된 이력으로 표본을 다시 만들어 학습·평가하고, 기준을 넘으면 채택
학습은 제어 루프와 다른 스레드에서 실행하고 소요 시간을 기록한다 (NFR-01).
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from pcrm.model import Target
from pcrm.predict.features import DAY, History, features
from pcrm.predict.labeler import build_samples
from pcrm.predict.model import LogisticModel, ModelReport, train_and_evaluate
from pcrm.predict.personalize import grace_factor
from pcrm.store.db import Store

log = logging.getLogger(__name__)
HISTORY_DAYS = 14
RETRAIN_EVERY_S = 6 * 3600


@dataclass(frozen=True)
class Prediction:
    p: dict[str, float] | None
    mode: str                  # "MODEL" | "FALLBACK"
    model_version: int | None


class ReusePredictor:
    def __init__(self, store: Store, model_path: Path, clock=time.time,
                 retrain_in_child: bool = False) -> None:
        self.store, self.model_path, self._clock = store, model_path, clock
        # True: 재학습을 별도 프로세스에서 실행해 scikit-learn(약 190MB)을 관리 화면 프로세스에
        # 올리지 않는다 (NFR-02, TC-REQ-04 2차 시험에서 발견)
        self.retrain_in_child = retrain_in_child
        self._lock = threading.Lock()
        since = clock() - HISTORY_DAYS * DAY
        self.history = History(store.usage_events(since))
        self.model = LogisticModel.load(model_path)
        self.last_report: ModelReport | None = None
        self._last_train = float("-inf")
        self._training = False

    def observe(self, events) -> None:
        with self._lock:
            for ts, key, ev in events:
                self.history.add(ts, key, ev)

    def predict(self, targets: list[Target], now: float, mem_pct: float,
                bundle: frozenset[str] = frozenset()) -> Prediction:
        if self.model is None:
            return Prediction(None, "FALLBACK", None)
        with self._lock:
            p = {t.key: self._p(t.key, now, mem_pct, t.key in bundle) for t in targets}
        return Prediction(p, "MODEL", self.model.version)

    def _p(self, key: str, now: float, mem_pct: float, in_bundle: bool = False) -> float:
        h = self.history
        if not h.is_active(key, now) and h.uses(key, now, HISTORY_DAYS * DAY) == 0:
            # 학습 표본과 같은 규칙: 14일 동안 한 번도 쓰지 않은 대상은 모델이 본 적 없는
            # 입력이므로 외삽하지 않고 0으로 둔다 (D-04)
            return 0.0
        return round(self.model.predict_proba(features(h, key, now, mem_pct, in_bundle)), 4)

    def grace(self, keys: list[str]) -> dict[str, float]:
        counts = self.store.action_return_counts(self._clock() - HISTORY_DAYS * DAY)
        return {k: grace_factor(*counts.get(k, (0, 0))) for k in keys}

    def retrain(self) -> ModelReport:
        now = self._clock()
        t0 = time.perf_counter()
        with self._lock:                 # 제어 루프를 오래 막지 않도록 복사본으로 학습
            hist = self.history.copy()
        samples = build_samples(hist, self.store.heartbeats(now - HISTORY_DAYS * DAY), now)
        version = self.store.next_model_version()
        rep, model = train_and_evaluate(samples, self.model, version)
        if rep.accepted and model is not None:
            model.save(self.model_path)
            self.model = model
        self.store.record_model(version, now, rep)
        self.last_report = rep
        self._last_train = now
        log.info("retrain %s (%.0fms total): %s", rep.mode, (time.perf_counter() - t0) * 1000,
                 rep.reason)
        return rep

    def maybe_retrain_async(self, now: float) -> None:
        """6시간마다 백그라운드에서 재학습한다."""
        if self._training or now - self._last_train < RETRAIN_EVERY_S:
            return
        self._training = True
        self._last_train = now

        def job() -> None:
            try:
                self._retrain_child() if self.retrain_in_child else self.retrain()
            except Exception:
                log.exception("retrain failed; keeping current model")
            finally:
                self._training = False
        threading.Thread(target=job, name="retrain", daemon=True).start()

    def _retrain_child(self) -> None:
        """`python -m pcrm retrain`을 자식 프로세스로 실행하고, 끝나면 모델과 결과를 다시 읽는다."""
        import json
        import subprocess
        import sys
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        t0 = time.perf_counter()
        subprocess.run([sys.executable, "-m", "pcrm", "retrain"], timeout=900,
                       creationflags=flags, check=False)
        report = self.model_path.with_name("last_retrain.json")
        try:
            self.last_report = ModelReport(**json.loads(report.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            log.warning("retrain child left no report")
        model = LogisticModel.load(self.model_path)
        if model is not None:
            self.model = model
        log.info("retrain child done (%.0fms)", (time.perf_counter() - t0) * 1000)
