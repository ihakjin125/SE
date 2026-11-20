"""화면 3: 기록·비교 대시보드 (FR-28~FR-30, NFR-07). 시험별 A·B·C 비교, 조치·오류 이력, 모델 기록."""
from __future__ import annotations

import time
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QGroupBox, QHBoxLayout,
                               QHeaderView, QLabel, QPushButton, QSplitter, QTableWidget,
                               QVBoxLayout, QWidget)

from pcrm.ui.live import item
from pcrm.ui.model import KIND_KO, STATUS_KO, UiModel
from pcrm.ui.widgets import LineChart

RUN_COLS = ["시험", "방식", "시나리오", "시작", "시간", "평균 메모리", "최대", "자원 부족 비율",
            "실행 조치", "판단만", "실패·생략", "복귀", "30초 내 복귀", "평균 복귀 지연"]
ACT_COLS = ["시각", "시험", "조치", "대상", "상태", "결과", "재사용 확률", "복귀 지연", "이유"]
R = Qt.AlignRight | Qt.AlignVCenter


def table(cols: list[str], stretch: int) -> QTableWidget:
    t = QTableWidget(0, len(cols))
    t.setHorizontalHeaderLabels(cols)
    t.verticalHeader().setVisible(False)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    t.horizontalHeader().setSectionResizeMode(stretch, QHeaderView.Stretch)
    return t


class HistoryView(QWidget):
    def __init__(self, model: UiModel) -> None:
        super().__init__()
        self.model = model
        self.runs = table(RUN_COLS, 2)
        self.runs.itemSelectionChanged.connect(self._run_selected)
        self.chart = LineChart("선택한 시험의 자원 사용률")
        rbox = QGroupBox("시험별 비교 (A: 판단만 기록 · B: 고정 규칙 · C: 개인화)")
        rl = QVBoxLayout(rbox)
        rl.addWidget(QLabel("같은 시나리오끼리 비교하세요. 판단만(A)은 실제로 실행하지 않은 결정 수입니다."
                            " '30초 내 복귀'는 정리 직후 다시 쓴 불필요한 정리입니다."))
        rl.addWidget(self.runs)
        self.scen = QComboBox(); self.scen.currentIndexChanged.connect(lambda *_: self._fill_cmp())
        self.cmp = table(["방식", "구간", "시간", "평균 메모리", "평균 가용", "정리(실행·판단)",
                          "시간당", "30초 내 복귀", "불필요 정리 비율", "복귀 지연(중앙값)"], 9)
        self.cmp.setMinimumHeight(120); self.cmp.setMaximumHeight(150)
        row = QHBoxLayout(); row.addWidget(QLabel("방식별 합산 · 시나리오")); row.addWidget(self.scen)
        row.addStretch(1)
        rl.addLayout(row); rl.addWidget(self.cmp)

        self.period = QComboBox()
        for label, hours in (("최근 1시간", 1), ("오늘", 24), ("최근 7일", 168), ("전체", None)):
            self.period.addItem(label, hours)
        self.period.setCurrentIndex(1)
        self.only_err = QCheckBox("실패·생략만")
        self.hide_a = QCheckBox("판단만(A) 숨기기")
        for w in (self.period, self.only_err, self.hide_a):
            (w.currentIndexChanged if isinstance(w, QComboBox) else w.toggled).connect(
                lambda *_: self._fill_actions())
        b = QPushButton("새로고침"); b.clicked.connect(self.reload)
        self.actions = table(ACT_COLS, 8)
        abox = QGroupBox("조치·오류 이력")
        al = QVBoxLayout(abox)
        row = QHBoxLayout()
        for w in (QLabel("기간"), self.period, self.only_err, self.hide_a, b):
            row.addWidget(w)
        row.addStretch(1)
        al.addLayout(row); al.addWidget(self.actions)

        self.models = table(["버전", "학습 시각", "표본", "정밀도", "재현율", "F1", "결과"], 6)
        mbox = QGroupBox("재사용 예측 모델 학습 기록")
        QVBoxLayout(mbox).addWidget(self.models)

        split = QSplitter(Qt.Vertical)
        top = QSplitter(Qt.Horizontal); top.addWidget(rbox); top.addWidget(self.chart)
        top.setSizes([800, 350])
        bottom = QSplitter(Qt.Horizontal); bottom.addWidget(abox); bottom.addWidget(mbox)
        bottom.setSizes([850, 300])
        split.addWidget(top); split.addWidget(bottom); split.setSizes([300, 400])
        QVBoxLayout(self).addWidget(split)
        model.data_changed.connect(self.reload)

    def reload(self) -> None:
        self._fill_runs(); self._fill_actions(); self._fill_models()
        cur = self.scen.currentText()
        self.scen.blockSignals(True); self.scen.clear()
        self.scen.addItems(self.model.scenarios())
        i = self.scen.findText(cur if cur else "abtest")
        self.scen.setCurrentIndex(max(0, i)); self.scen.blockSignals(False)
        self._fill_cmp()

    def _fill_cmp(self) -> None:
        rows = self.model.mode_comparison(self.scen.currentText()) if self.scen.count() else []
        self.cmp.setRowCount(len(rows))
        for i, g in enumerate(rows):
            lat, ur = g.get("latency_ms_median"), g["unnecessary_rate"]
            av = g.get("avail_mb_avg")
            vals = [g["mode"], str(g["runs"]), f"{g['hours']:.1f}h",
                    "-" if g["mem_avg"] is None else f"{g['mem_avg']:.1f}%",
                    "-" if av is None else f"{av / 1024:.2f}GB",
                    str(g["executed"] or g["decided_only"]),
                    "-" if g["per_hour"] is None else f"{g['per_hour']:.2f}",
                    str(g["returns_30s"]), "-" if ur is None else f"{ur:.0%}",
                    "-" if lat is None else f"{lat / 1000:.1f}초"]
            for j, v in enumerate(vals):
                self.cmp.setItem(i, j, item(v, Qt.AlignCenter if j == 0 else R))

    def _fill_runs(self) -> None:
        runs = self.model.runs()
        self.runs.setRowCount(len(runs))
        for i, r in enumerate(runs):
            lat = r["latency_ms_avg"]
            vals = [
                (f"#{r['run_id']}", R), (r["mode"], Qt.AlignCenter), (r["scenario"], None),
                (datetime.fromtimestamp(r["started"]).strftime("%m-%d %H:%M"), None),
                (f"{r['hours']:.1f}h" + ("" if r["ended"] else " (진행 중)"), R),
                ("-" if r["mem_avg"] is None else f"{r['mem_avg']:.1f}%", R),
                ("-" if r["mem_max"] is None else f"{r['mem_max']:.0f}%", R),
                ("-" if r["critical_ratio"] is None else f"{r['critical_ratio']:.0%}", R),
                (str(r["executed"]), R), (str(r["decided_only"]), R), (str(r["failed"]), R),
                (str(r["returns"]), R), (str(r["returns_30s"]), R),
                ("-" if lat is None else f"{lat / 1000:.1f}초", R)]
            for j, (v, a) in enumerate(vals):
                self.runs.setItem(i, j, item(v, a or Qt.AlignLeft | Qt.AlignVCenter))
            self.runs.item(i, 0).setData(Qt.UserRole, r["run_id"])

    def _run_selected(self) -> None:
        rows = self.runs.selectionModel().selectedRows()
        if not rows:
            return
        rid = self.runs.item(rows[0].row(), 0).data(Qt.UserRole)
        data = self.model.run_series(rid)
        self.chart.title = f"시험 #{rid} 자원 사용률"
        self.chart.set_data({"CPU": [(t, c) for t, c, _, _ in data],
                             "메모리": [(t, m) for t, _, m, _ in data]},
                            [(75, "75%"), (85, "85%")])

    def _fill_actions(self) -> None:
        hours = self.period.currentData()
        rows = self.model.actions(0 if hours is None else time.time() - hours * 3600)
        if self.only_err.isChecked():
            rows = [r for r in rows if r[6] not in ("OK", "PARTIAL", "UNEXECUTED")]
        if self.hide_a.isChecked():
            rows = [r for r in rows if r[6] != "UNEXECUTED"]
        self.actions.setRowCount(len(rows))
        for i, (aid, ts, run, key, kind, state, status, reason, p, lat, w30) in enumerate(rows):
            ok = status in ("OK", "PARTIAL")
            vals = [datetime.fromtimestamp(ts).strftime("%m-%d %H:%M:%S"),
                    f"#{run}" if run else "-", KIND_KO.get(kind, kind), key.split(":", 1)[-1],
                    state or "-", STATUS_KO.get(status, status),
                    "-" if p is None else f"{p:.0%}",
                    "-" if lat is None else f"{lat / 1000:.1f}초" + (" (30초 내)" if w30 else ""),
                    reason]
            for j, v in enumerate(vals):
                failed = status in ("DENIED", "DISCONNECTED", "REFUSED", "ERROR")
                color = None if ok or j != 5 else ("#dc2626" if failed else "#6b7280")
                self.actions.setItem(i, j, item(v, R if j in (6, 7) else
                                                Qt.AlignLeft | Qt.AlignVCenter, color))

    def _fill_models(self) -> None:
        rows = self.model.models()
        self.models.setRowCount(len(rows))
        for i, (v, ts, n, p, r, f1, mode) in enumerate(rows):
            vals = [f"v{v}", datetime.fromtimestamp(ts).strftime("%m-%d %H:%M"), str(n),
                    f"{p:.3f}", f"{r:.3f}", f"{f1:.3f}",
                    "채택" if mode.startswith("ACCEPTED") else "보류 (고정 규칙 유지)"]
            for j, val in enumerate(vals):
                self.models.setItem(i, j, item(val, R if 2 <= j <= 5 else
                                               Qt.AlignLeft | Qt.AlignVCenter))
