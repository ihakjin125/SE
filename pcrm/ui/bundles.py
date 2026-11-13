"""화면 2: 작업 묶음 설정 (FR-07~FR-10, NFR-04). 묶음 편집·적용, 새로 발견된 대상 알림, 이력 초기화."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QGroupBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QVBoxLayout, QWidget)

from pcrm.ui.controller import UiController
from pcrm.ui.model import UiModel


class BundleView(QWidget):
    def __init__(self, model: UiModel, ctl: UiController) -> None:
        super().__init__()
        self.model, self.ctl = model, ctl
        self._bid: int | None = None

        # 왼쪽: 묶음 목록
        self.list = QListWidget()
        self.list.currentItemChanged.connect(lambda cur, _: self._select(cur))
        b_new, b_ren, b_del = QPushButton("새 묶음"), QPushButton("이름 바꾸기"), QPushButton("삭제")
        b_new.clicked.connect(self._new); b_ren.clicked.connect(self._rename)
        b_del.clicked.connect(self._delete)
        self.b_apply, self.b_off = QPushButton("이 묶음 적용"), QPushButton("적용 해제")
        self.b_apply.clicked.connect(lambda: self._bid and ctl.apply_bundle(self._bid))
        self.b_off.clicked.connect(lambda: ctl.apply_bundle(None))
        self.active = QLabel()
        left = QGroupBox("작업 묶음")
        ll = QVBoxLayout(left)
        ll.addWidget(QLabel("적용한 묶음의 앱·탭은 오래 안 써도 정리하지 않고 함께 유지합니다."))
        ll.addWidget(self.list)
        row = QHBoxLayout(); [row.addWidget(b) for b in (b_new, b_ren, b_del)]; ll.addLayout(row)
        row = QHBoxLayout(); [row.addWidget(b) for b in (self.b_apply, self.b_off)]
        ll.addLayout(row); ll.addWidget(self.active)

        # 가운데: 구성원 편집
        self.search = QLineEdit(); self.search.setPlaceholderText("대상 검색")
        self.search.textChanged.connect(self._filter)
        self.members = QListWidget()
        b_save = QPushButton("구성원 저장"); b_save.clicked.connect(self._save)
        mid = QGroupBox("구성원 (체크한 대상이 묶음에 들어감)")
        ml = QVBoxLayout(mid); ml.addWidget(self.search); ml.addWidget(self.members)
        ml.addWidget(b_save)

        # 오른쪽: 새 대상 알림·초기화
        self.new_list = QListWidget()
        self.new_list.setSelectionMode(QListWidget.ExtendedSelection)
        b_allow = QPushButton("선택한 대상 조절 허용")
        b_allow.clicked.connect(self._allow_selected)
        self.b_reset = QPushButton("사용 이력 초기화…")
        self.b_reset.clicked.connect(self._reset)
        right = QGroupBox("최근 24시간에 새로 발견된 대상 (보호 중)")
        rl = QVBoxLayout(right); rl.addWidget(self.new_list); rl.addWidget(b_allow)
        rl.addSpacing(16)
        rl.addWidget(QLabel("사용 이력·조치 기록·학습 표본을 지웁니다.\n보호 설정과 묶음은 유지됩니다."))
        rl.addWidget(self.b_reset)

        lay = QHBoxLayout(self)
        lay.addWidget(left, 2); lay.addWidget(mid, 3); lay.addWidget(right, 2)
        model.data_changed.connect(self.reload)
        self.reload()

    def reload(self) -> None:
        cur = self._bid
        self.list.blockSignals(True)
        self.list.clear()
        active = self.model.active_bundle()
        bundles = self.model.bundles()
        for bid, name, keys in bundles:
            it = QListWidgetItem(f"{'● ' if bid == active else ''}{name}  ({len(keys)})")
            it.setData(Qt.UserRole, bid)
            self.list.addItem(it)
            if bid == cur or (cur is None and (bid == active or active is None)):
                self.list.setCurrentItem(it)
                cur = bid
        self.list.blockSignals(False)
        name = next((n for b, n, _ in bundles if b == active), None)
        self.active.setText(f"적용 중: {name}" if name else "적용 중인 묶음 없음")
        self._select(self.list.currentItem())
        self.new_list.clear()
        for key, kind, disp, prot, first in self.model.new_protected_targets():
            it = QListWidgetItem(f"{key.split(':', 1)[1]}  ({'탭' if kind == 'tab' else '앱'}, "
                                 f"{datetime.fromtimestamp(first):%H:%M} 발견)")
            it.setData(Qt.UserRole, key)
            self.new_list.addItem(it)
        self.b_reset.setEnabled(self.ctl.mode is None)
        self.b_reset.setToolTip("" if self.ctl.mode is None else "관리를 중지한 뒤 초기화할 수 있습니다.")

    def _select(self, it: QListWidgetItem | None) -> None:
        self._bid = it.data(Qt.UserRole) if it else None
        keys = next((k for b, _, k in self.model.bundles() if b == self._bid), [])
        self.members.clear()
        if self._bid is None:
            return
        for key, kind, *_ in self.model.all_targets():
            if kind == "app" and key[4:] in ("msedge.exe",):
                continue
            m = QListWidgetItem(f"{'[탭] ' if kind == 'tab' else '[앱] '}{key.split(':', 1)[1]}")
            m.setData(Qt.UserRole, key)
            m.setFlags(m.flags() | Qt.ItemIsUserCheckable)
            m.setCheckState(Qt.Checked if key in keys else Qt.Unchecked)
            self.members.addItem(m)
        self._filter(self.search.text())

    def _filter(self, text: str) -> None:
        for i in range(self.members.count()):
            m = self.members.item(i)
            m.setHidden(bool(text) and text.lower() not in m.text().lower())

    def _new(self) -> None:
        name, ok = QInputDialog.getText(self, "새 묶음", "묶음 이름 (예: 과제, 강의 듣기)")
        if ok and name.strip():
            self._bid = self.ctl.create_bundle(name.strip())
            self.reload()

    def _rename(self) -> None:
        if self._bid is None:
            return
        name, ok = QInputDialog.getText(self, "이름 바꾸기", "새 이름")
        if ok and name.strip():
            self.ctl.rename_bundle(self._bid, name.strip())

    def _delete(self) -> None:
        if self._bid is not None and QMessageBox.question(self, "삭제", "이 묶음을 삭제할까요?") \
                == QMessageBox.Yes:
            self.ctl.delete_bundle(self._bid)
            self._bid = None
            self.reload()

    def _save(self) -> None:
        if self._bid is None:
            return
        keys = [self.members.item(i).data(Qt.UserRole) for i in range(self.members.count())
                if self.members.item(i).checkState() == Qt.Checked]
        self.ctl.save_members(self._bid, keys)

    def _allow_selected(self) -> None:
        for it in self.new_list.selectedItems():
            self.ctl.set_allowed(it.data(Qt.UserRole), True)

    def _reset(self) -> None:
        if QMessageBox.question(self, "사용 이력 초기화",
                                "사용 이력, 조치 기록, 시험 기록을 모두 지웁니다. 계속할까요?") \
                == QMessageBox.Yes:
            self.ctl.reset_history()
