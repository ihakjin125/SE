"""C-09 관리 화면 진입점. 화면 3종을 탭으로 묶고, 창을 닫으면 알림 영역에서 계속 동작한다.

스레드: UI 스레드(Qt) + 제어 스레드(Runtime 루프, 2초) + 저장 스레드 + 학습 작업 (과제 3 2.4.8)
"""
from __future__ import annotations

import logging
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QMainWindow, QMenu, QMessageBox, QSystemTrayIcon,
                               QTabWidget)

from pcrm.runtime import Runtime
from pcrm.ui.bundles import BundleView
from pcrm.ui.controller import UiController
from pcrm.ui.history import HistoryView
from pcrm.ui.live import LiveView
from pcrm.ui.model import MODE_KO, UiModel

log = logging.getLogger(__name__)


def app_icon() -> QIcon:
    pm = QPixmap(64, 64); pm.fill(Qt.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#2563eb")); p.setPen(Qt.NoPen); p.drawRoundedRect(4, 4, 56, 56, 14, 14)
    p.setPen(QColor("white")); f = QFont(); f.setBold(True); f.setPixelSize(36); p.setFont(f)
    p.drawText(pm.rect(), Qt.AlignCenter, "P"); p.end()
    return QIcon(pm)


class MainWindow(QMainWindow):
    def __init__(self, runtime: Runtime, model: UiModel, ctl: UiController) -> None:
        super().__init__()
        self.rt, self.model, self.ctl = runtime, model, ctl
        self.setWindowTitle("PCRM 자원 관리")
        self.setWindowIcon(app_icon())
        self.resize(1200, 820)
        self.tabs = QTabWidget()
        self.live = LiveView(model, ctl)
        self.bundles = BundleView(model, ctl)
        self.history = HistoryView(model)
        self.tabs.addTab(self.live, "실시간 상태")
        self.tabs.addTab(self.bundles, "작업 묶음")
        self.tabs.addTab(self.history, "기록·비교")
        self.tabs.currentChanged.connect(self._tab_changed)
        self.setCentralWidget(self.tabs)
        self.quitting = False
        self.tray: QSystemTrayIcon | None = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(app_icon(), self)
            menu = QMenu()
            a_open, a_quit = QAction("열기", self), QAction("종료 (관리 중지)", self)
            a_open.triggered.connect(self._show)
            a_quit.triggered.connect(self.quit)
            menu.addAction(a_open); menu.addAction(a_quit)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(lambda r: r == QSystemTrayIcon.Trigger and self._show())
            self.tray.show()
        model.status_changed.connect(self._tooltip)

    def _tab_changed(self, i: int) -> None:
        if self.tabs.widget(i) is self.history:
            self.history.reload()
        elif self.tabs.widget(i) is self.bundles:
            self.bundles.reload()

    def _tooltip(self, st: dict) -> None:
        if self.tray:
            self.tray.setToolTip(f"PCRM · {MODE_KO[self.ctl.mode]}\n"
                                 f"메모리 {st['mem_pct']:.0f}% · CPU {st['cpu_pct']:.0f}%")

    def _show(self) -> None:
        self.showNormal(); self.raise_(); self.activateWindow()

    def closeEvent(self, ev) -> None:
        if self.quitting or not self.tray:
            ev.accept()
            return
        ev.ignore()               # 창을 닫아도 관리·기록은 계속한다
        self.hide()
        self.tray.showMessage("PCRM", "알림 영역에서 계속 동작합니다. 끝내려면 아이콘 메뉴의 '종료'.",
                              QSystemTrayIcon.Information, 3000)

    def quit(self) -> None:
        self.quitting = True
        self.close()
        QApplication.quit()


def build(runtime: Runtime) -> tuple[MainWindow, UiModel, UiController]:
    model = UiModel(runtime.store)
    model.preload()
    ctl = UiController(runtime, model)
    runtime.on_status = model.push_status
    runtime.status_every = 2.0
    return MainWindow(runtime, model, ctl), model, ctl


def run_gui(start_mode: str | None) -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    if sys.platform == "win32":
        app.setFont(QFont("Malgun Gothic", 9))
    try:
        rt = Runtime.for_windows()
    except Exception as e:
        log.exception("runtime start failed")
        QMessageBox.critical(None, "PCRM", f"시작하지 못했습니다:\n{e!r}")
        return 1
    win, model, ctl = build(rt)
    saved = rt.store.meta("gui_mode")
    mode = start_mode if start_mode is not None else (saved if saved is not None else "A")
    ctl.start(mode or None, {"BC": "abtest", "ABC": "abc"}.get(mode, "daily"))
    rt.start_loop()
    win.show()
    from PySide6.QtCore import QTimer

    from pcrm import config
    stop_file = config.data_dir() / "observer.stop"
    timer = QTimer(win)                    # `python -m pcrm stop`으로도 끌 수 있게
    timer.timeout.connect(lambda: stop_file.exists() and win.quit())
    timer.start(1000)
    try:
        return app.exec()
    finally:
        rt.close()
