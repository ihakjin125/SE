"""화면 1: 실시간 상태 (FR-05, FR-26, FR-27). 관리 시작·중지와 대상별 보호/허용 전환."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QGroupBox, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QPushButton, QSplitter,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from pcrm.ui.controller import UiController
from pcrm.ui.model import KIND_KO, MEM_STATE_KO, MODE_KO, STATUS_KO, UiModel
from pcrm.ui.widgets import STATE_COLORS, Badge, LineChart, fmt_idle

COLS = ["허용", "대상", "종류", "메모리", "CPU", "비활성", "5분 내 재사용", "상태"]


def item(text: str, align=Qt.AlignLeft | Qt.AlignVCenter, color: str | None = None):
    it = QTableWidgetItem(text)
    it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
    it.setTextAlignment(align)
    if color:
        it.setForeground(QColor(color))
    return it


class LiveView(QWidget):
    def __init__(self, model: UiModel, ctl: UiController) -> None:
        super().__init__()
        self.model, self.ctl = model, ctl
        self._keys: list[str] = []

        # 상단: 관리 시작·중지
        self.mode = QComboBox()
        for m in ("A", "B", "C", "BC", "ABC"):
            self.mode.addItem(MODE_KO[m], m)
        self.mode.currentIndexChanged.connect(self._mode_picked)
        self.scenario = QLineEdit("daily"); self.scenario.setMaximumWidth(120)
        self.scenario.setToolTip("시험 시나리오 이름 (A·B·C 비교 때 같은 이름으로 묶임)")
        self.btn_start = QPushButton("관리 시작"); self.btn_stop = QPushButton("관리 중지")
        self.btn_start.clicked.connect(self._start); self.btn_stop.clicked.connect(ctl.stop)
        self.running = QLabel()
        top = QHBoxLayout()
        for w in (QLabel("실행 방식"), self.mode, QLabel("시나리오"), self.scenario,
                  self.btn_start, self.btn_stop, self.running):
            top.addWidget(w)
        top.addStretch(1)

        # 상태 줄
        self.mem_badge, self.cpu_badge, self.edge_badge, self.model_badge = (
            Badge(), Badge(), Badge(), Badge())
        self.summary = QLabel()
        bar = QHBoxLayout()
        for label, w in (("메모리", self.mem_badge), ("CPU", self.cpu_badge),
                         ("Edge", self.edge_badge), ("예측", self.model_badge)):
            bar.addWidget(QLabel(label)); bar.addWidget(w); bar.addSpacing(12)
        bar.addWidget(self.summary); bar.addStretch(1)

        self.chart = LineChart("최근 10분 자원 사용률")

        # 대상 표
        self.only_used = QCheckBox("최근 24시간에 쓴 대상·허용한 대상·탭만 보기")
        self.only_used.setChecked(True)
        self.only_used.toggled.connect(lambda _: self._fill_targets(self.model.status))
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.itemChanged.connect(self._on_item_changed)
        tbox = QGroupBox("관리 대상 (체크 = 조절 허용, 처음 보는 대상은 보호)")
        tl = QVBoxLayout(tbox); tl.addWidget(self.only_used); tl.addWidget(self.table)

        # 최근 조치
        self.recent = QTableWidget(0, 5)
        self.recent.setHorizontalHeaderLabels(["시각", "조치", "대상", "결과", "이유"])
        self.recent.verticalHeader().setVisible(False)
        self.recent.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.recent.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        rbox = QGroupBox("최근 조치와 이유")
        QVBoxLayout(rbox).addWidget(self.recent)

        split = QSplitter(Qt.Vertical)
        split.addWidget(self.chart); split.addWidget(tbox); split.addWidget(rbox)
        split.setSizes([200, 420, 170])
        lay = QVBoxLayout(self)
        lay.addLayout(top); lay.addLayout(bar); lay.addWidget(split)

        model.status_changed.connect(self.refresh)
        model.data_changed.connect(lambda: self.refresh(self.model.status))

    def _mode_picked(self) -> None:
        cur = self.scenario.text().strip()
        rot = self.mode.currentData() in ("BC", "ABC")
        if rot and cur in ("", "daily", "abtest", "abc"):
            self.scenario.setText("abc" if self.mode.currentData() == "ABC" else "abtest")
        elif not rot and cur in ("abtest", "abc"):
            self.scenario.setText("daily")

    def _start(self) -> None:
        self.ctl.start(self.mode.currentData(), self.scenario.text().strip())

    def refresh(self, st: dict) -> None:
        mode = self.ctl.mode
        rk = self.ctl.rotation_key
        alt = f" ({'·'.join(rk)} 교대 중)" if rk else ""
        self.running.setText(f"현재: {MODE_KO[mode]}{alt}" + (f" · 시험 #{st.get('run_id')}"
                                                              if mode and st.get("run_id") else ""))
        self.btn_stop.setEnabled(mode is not None)
        if mode:
            i = self.mode.findData(self.ctl.rotation_key or mode)
            if i >= 0 and not self.mode.hasFocus():
                self.mode.setCurrentIndex(i)
        if not st:
            return
        ms = st.get("mem_state")
        self.mem_badge.set(f"{st['mem_pct']:.0f}% · {MEM_STATE_KO.get(ms, '관찰 중')}",
                           STATE_COLORS.get(ms, "#6b7280"))
        hi = st.get("cpu_state") == "HIGH"
        self.cpu_badge.set(f"{st['cpu_pct']:.0f}%" + (" · 높음" if hi else ""),
                           "#dc2626" if hi else "#6b7280")
        self.edge_badge.set("연결" if st["edge_connected"] else "미연결",
                            "#16a34a" if st["edge_connected"] else "#9ca3af")
        pr = st.get("prediction")
        if pr and pr["mode"] == "MODEL":
            self.model_badge.set(f"모델 v{pr['version']}", "#7c3aed")
        else:
            self.model_badge.set("고정 규칙 (FALLBACK)", "#9ca3af")
        self.summary.setText(f"앱 {st['apps']} · 탭 {st['tabs']} · 허용 {len(st['allowed'])}"
                             f" · 가용 {st['avail_mb'] / 1024:.1f}GB")
        self.chart.set_data({"CPU": list(self.model.cpu), "메모리": list(self.model.mem)},
                            [(75, "부담 증가 75%"), (85, "자원 부족 85%")])
        self._fill_targets(st)
        self._fill_recent(st.get("recent", []))

    def _fill_targets(self, st: dict) -> None:
        rows = st.get("targets", []) if st else []
        if self.only_used.isChecked():
            used = self.model.usage_rank()
            rows = [r for r in rows if r["key"] in used or r["protection"] == "ALLOWED"
                    or r["key"].startswith("tab:") or r["active"]]
        rows.sort(key=lambda r: (r["protection"] != "ALLOWED", not r["key"].startswith("tab:"),
                                 -r["mb"]))
        self.table.blockSignals(True)
        scroll = self.table.verticalScrollBar().value()
        self.table.setRowCount(len(rows))
        self._keys = []
        for i, r in enumerate(rows):
            self._keys.append(r["key"])
            chk = QTableWidgetItem()
            browser = r["control"] == "BROWSER"
            chk.setFlags(Qt.ItemIsEnabled if browser else Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            chk.setCheckState(Qt.Checked if r["protection"] == "ALLOWED" else Qt.Unchecked)
            if browser:
                chk.setToolTip("브라우저 프로세스 전체는 조절하지 않습니다. 탭 단위로 허용하세요.")
            self.table.setItem(i, 0, chk)
            kind = "탭" if r["key"].startswith("tab:") else "앱"
            self.table.setItem(i, 1, item(r["key"].split(":", 1)[1]))
            self.table.setItem(i, 2, item(kind, Qt.AlignCenter))
            self.table.setItem(i, 3, item(f"{r['mb']} MB" if kind == "앱" else "-",
                                          Qt.AlignRight | Qt.AlignVCenter))
            self.table.setItem(i, 4, item(f"{r['cpu']:.1f}%" if kind == "앱" else "-",
                                          Qt.AlignRight | Qt.AlignVCenter))
            self.table.setItem(i, 5, item(fmt_idle(r["idle_s"]), Qt.AlignRight | Qt.AlignVCenter))
            p = r.get("p")
            self.table.setItem(i, 6, item("-" if p is None else f"{p:.0%}",
                                          Qt.AlignRight | Qt.AlignVCenter))
            notes = [n for n, on in (("사용 중", r["active"]), ("재생 중", r["audible"]),
                                     ("내려감", r["discarded"]), ("묶음", r.get("in_bundle")),
                                     ("브라우저", browser)) if on]
            self.table.setItem(i, 7, item(", ".join(notes), color="#6b7280"))
        self.table.verticalScrollBar().setValue(scroll)
        self.table.blockSignals(False)

    def _on_item_changed(self, it: QTableWidgetItem) -> None:
        if it.column() == 0 and it.row() < len(self._keys):
            self.ctl.set_allowed(self._keys[it.row()], it.checkState() == Qt.Checked)

    def _fill_recent(self, recent: list[dict]) -> None:
        self.recent.setRowCount(len(recent))
        for i, r in enumerate(recent):
            ok = r["status"] in ("OK", "PARTIAL")
            self.recent.setItem(i, 0, item(datetime.fromtimestamp(r["ts"]).strftime("%H:%M:%S")))
            self.recent.setItem(i, 1, item(KIND_KO.get(r["kind"], r["kind"])))
            self.recent.setItem(i, 2, item(r["target"].split(":", 1)[-1]))
            self.recent.setItem(i, 3, item(STATUS_KO.get(r["status"], r["status"]),
                                           color=None if ok else "#6b7280"))
            self.recent.setItem(i, 4, item(r["reason"]))
