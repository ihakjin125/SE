"""U-05 재사용 예측 단위 시험 (과제 3 UT-05-1~5 + 추가). 합성 데이터는 단위 시험에만 쓴다."""
from __future__ import annotations

import random

import pytest

from pcrm.model import Kind, Target
from pcrm.predict.features import FEATURES, History, features
from pcrm.predict.labeler import build_samples, observed_until
from pcrm.predict.model import LogisticModel, split_by_time, train_and_evaluate
from pcrm.predict.personalize import grace_factor
from pcrm.predict.predictor import ReusePredictor
from pcrm.store.db import Store

T0 = 1_700_000_000.0


def beats(start, end, step=10.0, mem=60.0):
    out, t = [], start
    while t <= end:
        out.append((t, mem)); t += step
    return out


def test_ut_05_1_label_after_horizon():
    """UT-05-1 (FR-23): t=0 표본, t=200초에 활성화 → t=300 이후에만 label=1, 그 전에는 None."""
    h = History([(T0 - 100, "tab:a", "ACTIVATE"), (T0 - 50, "tab:a", "DEACTIVATE"),
                 (T0 + 200, "tab:a", "ACTIVATE")])
    hb = beats(T0, T0 + 400)
    early = [s for s in build_samples(h, hb, now=T0 + 299) if s.ts == T0]
    late = [s for s in build_samples(h, hb, now=T0 + 400) if s.ts == T0]
    assert early[0].label is None and late[0].label == 1


def test_ut_05_2_no_future_leak():
    """UT-05-2 (FR-20): t 이후 이벤트는 특징값에 영향을 주지 않는다."""
    base = [(T0 - 3000, "tab:a", "ACTIVATE"), (T0 - 2000, "tab:a", "DEACTIVATE"),
            (T0 - 1000, "tab:a", "ACTIVATE"), (T0 - 900, "tab:a", "DEACTIVATE")]
    future = [(T0 + 10, "tab:a", "ACTIVATE"), (T0 + 20, "tab:a", "DEACTIVATE"),
              (T0 + 30, "tab:a", "ACTIVATE")]
    assert features(History(base), "tab:a", T0, 70) == \
        features(History(base + future), "tab:a", T0, 70)


def test_feature_values():
    """FR-20: 비활성 시간·사용 횟수·사용 시간·과거 복귀율·탭 여부 계산."""
    ev = [(T0 - 7200, "tab:a", "ACTIVATE"), (T0 - 6600, "tab:a", "DEACTIVATE"),   # 10분 사용
          (T0 - 6500, "tab:a", "ACTIVATE"), (T0 - 6200, "tab:a", "DEACTIVATE"),   # 100초 뒤 복귀
          (T0 - 600, "tab:a", "ACTIVATE"), (T0 - 300, "tab:a", "DEACTIVATE")]
    x = dict(zip(FEATURES, features(History(ev), "tab:a", T0, 80)))
    assert x["uses_1h"] == 1 and x["uses_24h"] == 3
    assert abs(x["active_min_24h"] - (600 + 300 + 300) / 60) < 1e-9
    assert abs(x["log_idle"] - __import__("math").log1p(300)) < 1e-9
    assert x["is_tab"] == 1.0 and x["mem_pct"] == 0.8
    # 비활성 3회(5분 창이 모두 T0까지 끝남) 중 1회 복귀 → 라플라스 평활 (1+1)/(3+2)
    assert x["past_return_5m"] == (1 + 1) / (3 + 2)


def test_gap_in_observation_gives_no_label():
    """PC가 꺼져 있던 구간은 정답을 붙이지 않는다."""
    hb = [b for b in beats(T0, T0 + 600) if not (T0 + 100 < b[0] < T0 + 250)]
    assert not observed_until([b[0] for b in hb], T0, T0 + 300)
    assert observed_until([b[0] for b in beats(T0, T0 + 600)], T0, T0 + 300)


def test_ut_05_3_fallback_with_few_samples(tmp_path):
    """UT-05-3 (FR-25): 표본 100개 → FALLBACK, predict는 p=None."""
    h = History([(T0, "tab:a", "ACTIVATE"), (T0 + 10, "tab:a", "DEACTIVATE")])
    samples = [s for s in build_samples(h, beats(T0 + 20, T0 + 99 * 60 + 400, step=60),
                                        now=T0 + 99999) if s.label is not None][:100]
    assert len(samples) == 100
    rep, model = train_and_evaluate(samples, None, 1)
    assert rep.mode == "FALLBACK" and model is None and "표본 부족" in rep.reason
    store = Store(tmp_path / "p.db")
    pred = ReusePredictor(store, tmp_path / "model.json")
    out = pred.predict([Target("tab:a", Kind.TAB, "a")], T0, 50)
    assert out.p is None and out.mode == "FALLBACK"
    store.close()


def synthetic_history(days=3, seed=1):
    """주기적 사용 패턴: 메일은 몇 분마다 짧게 확인, 문서는 가끔 길게, 음악은 드물게."""
    rnd = random.Random(seed)
    ev = []
    for d in range(days):
        day = T0 + d * 86400
        t = day + 9 * 3600
        while t < day + 18 * 3600:                    # 근무 시간: 메일을 3~5분마다 확인
            ev += [(t, "tab:mail", "ACTIVATE"), (t + 20, "tab:mail", "DEACTIVATE")]
            t += rnd.uniform(180, 300)
        t = day + 9 * 3600
        while t < day + 18 * 3600:                    # 문서: 20~60분 간격으로 10분씩
            ev += [(t, "app:doc.exe", "ACTIVATE"), (t + 600, "app:doc.exe", "DEACTIVATE")]
            t += rnd.uniform(1800, 3600)
        for _ in range(3):                            # 음악: 하루 몇 번 무작위
            t = day + rnd.uniform(9, 18) * 3600
            ev += [(t, "app:music.exe", "ACTIVATE"), (t + 30, "app:music.exe", "DEACTIVATE")]
    ev.sort()
    hb = []
    for d in range(days):
        hb += beats(T0 + d * 86400 + 9 * 3600 - 600, T0 + d * 86400 + 18 * 3600 + 600, step=10)
    return History(ev), hb


def test_ut_05_4_time_split_and_acceptance():
    """UT-05-4 (FR-21, FR-24): 학습·시험 구간이 5분 이상 떨어지고, F1이 기준선 이상일 때만 채택."""
    h, hb = synthetic_history()
    samples = build_samples(h, hb, now=T0 + 10 * 86400)
    labeled = [s for s in samples if s.label is not None]
    assert len(labeled) >= 2000
    train, test = split_by_time(labeled)
    assert min(s.ts for s in test) - max(s.ts for s in train) >= 300
    rep, model = train_and_evaluate(samples, None, 1)
    assert rep.accepted and rep.f1 >= rep.baseline_f1 and rep.mode == "MODEL"
    assert model.version == 1
    # 더 나쁜 기존 모델이 있을 때만 교체 / 더 좋은 기존 모델은 유지
    good = LogisticModel(**{**model.__dict__})
    rep2, kept = train_and_evaluate(samples, good, 2)
    assert kept is good or rep2.f1 >= rep.f1


def test_model_save_load_and_predict(tmp_path):
    h, hb = synthetic_history()
    _, model = train_and_evaluate(build_samples(h, hb, now=T0 + 10 * 86400), None, 1)
    path = tmp_path / "m.json"
    model.save(path)
    m2 = LogisticModel.load(path)
    x = features(h, "tab:mail", T0 + 2 * 86400 + 12 * 3600, 60)
    assert abs(m2.predict_proba(x) - model.predict_proba(x)) < 1e-12
    # 메일(몇 분마다 확인)은 음악(드물게)보다 재사용 확률이 높아야 한다
    t = T0 + 2 * 86400 + 15 * 3600
    assert model.predict_proba(features(h, "tab:mail", t, 60)) > \
        model.predict_proba(features(h, "app:music.exe", t, 60))


def test_ut_05_5_grace():
    """UT-05-5 (FR-24): 조치 10건 중 30초 내 복귀 8건 → r = 9/20 = 0.45, g = 1.9."""
    assert grace_factor(10, 8) == 1.9
    assert grace_factor(0, 0) == 1.2              # 기록 없음: 사전값 r = 1/10
    assert grace_factor(2, 2) == 1.5
    assert grace_factor(100, 0) == pytest.approx(1.018, abs=1e-3)
    assert grace_factor(3, 30) == 2.0             # 상한


def test_predictor_retrain_with_store(tmp_path):
    """저장소의 실제 형식(사용 이벤트·자원 표본)으로 재학습 → 모델 파일·버전 기록."""
    h, hb = synthetic_history()
    store = Store(tmp_path / "r.db")
    from pcrm.model import UsageEvent
    evs = sorted((ts, k, UsageEvent(e)) for k in h.keys()
                 for ts, e in [(x, "ACTIVATE") for x in h.act[k]] + [(x, "DEACTIVATE") for x in h.deact[k]])
    store.record_usage(evs)
    for ts, mem in hb:
        store.record_resource(ts, 10, mem, 4000)
    store.flush()
    pred = ReusePredictor(store, tmp_path / "model.json", clock=lambda: T0 + 4 * 86400)
    rep = pred.retrain()
    store.flush()
    assert rep.accepted and (tmp_path / "model.json").exists()
    assert store._query("SELECT version, mode FROM model_versions") == [(1, "ACCEPTED MODEL")]
    out = pred.predict([Target("tab:mail", Kind.TAB, "m")], T0 + 2 * 86400 + 12 * 3600, 60)
    assert out.mode == "MODEL" and 0 <= out.p["tab:mail"] <= 1
    store.close()


def test_dc17_threshold_from_train_and_no_hour_under_7days():
    """DC-17: 판정 기준은 학습 구간에서 고르고, 이력이 7일 미만이면 시각 특징을 쓰지 않는다."""
    h, hb = synthetic_history(days=3)
    rep, model = train_and_evaluate(build_samples(h, hb, now=T0 + 10 * 86400), None, 1)
    assert not model.use_hour and "시각 특징 미사용" in rep.reason
    i, j = FEATURES.index("hour_sin"), FEATURES.index("hour_cos")
    assert model.coef[i] == 0.0 and model.coef[j] == 0.0
    assert 0.0 < model.threshold < 1.0


def test_d04_never_used_target_not_extrapolated(tmp_path):
    """D-04 회귀 시험: 사용 기록이 없는 백그라운드 앱은 비활성 0초로 계산돼 p≈1이 되던 문제."""
    h, hb = synthetic_history()
    _, model = train_and_evaluate(build_samples(h, hb, now=T0 + 10 * 86400), None, 1)
    model.save(tmp_path / "model.json")
    store = Store(tmp_path / "d.db")
    pred = ReusePredictor(store, tmp_path / "model.json", clock=lambda: T0 + 3 * 86400)
    pred.history = h
    out = pred.predict([Target("app:onedrive.exe", Kind.APP, "o"),
                        Target("tab:mail", Kind.TAB, "m")], T0 + 2 * 86400 + 12 * 3600, 60)
    assert out.p["app:onedrive.exe"] == 0.0 and out.p["tab:mail"] > 0.0
    store.close()


def test_retrain_in_child_process(tmp_path, monkeypatch):
    """NFR-02 (TC-REQ-04 2차 발견): 관리 화면은 재학습을 자식 프로세스로 돌리고 결과만 다시 읽는다."""
    import json
    import subprocess
    from pcrm.predict.predictor import ReusePredictor
    store = Store(tmp_path / "c.db")
    pred = ReusePredictor(store, tmp_path / "model.json", retrain_in_child=True)
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd[-2:])
        (tmp_path / "last_retrain.json").write_text(json.dumps({
            "version": None, "n_train": 0, "n_test": 0, "n_pos": 0, "precision": 0,
            "recall": 0, "f1": 0, "baseline_f1": 0, "accepted": False, "mode": "FALLBACK",
            "reason": "표본 부족"}), encoding="utf-8")
    monkeypatch.setattr(subprocess, "run", fake_run)
    pred._retrain_child()
    assert calls == [["pcrm", "retrain"]]
    assert pred.last_report.reason == "표본 부족" and pred.model is None
    store.close()
