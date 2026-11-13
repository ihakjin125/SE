"""관리 화면 공용 위젯: 선 그래프, 상태 표시. (QtCharts 없이 QPainter로 그린다)"""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QLabel, QSizePolicy, QWidget

INK = QColor("#1f2937")
MUTED = QColor("#6b7280")
GRID = QColor("#e5e7eb")
SERIES = {"CPU": QColor("#2563eb"), "메모리": QColor("#d97706")}
STATE_COLORS = {"NORMAL": "#16a34a", "ELEVATED": "#d97706", "CRITICAL": "#dc2626"}


class LineChart(QWidget):
    """0~100% 시계열 선 그래프. 기준선(예: 메모리 75·85%)을 점선으로 그린다."""

    def __init__(self, title: str = "", parent=None) -> None:
        super().__init__(parent)
        self.title = title
        self.series: dict[str, list[tuple[float, float]]] = {}
        self.guides: list[tuple[float, str]] = []
        self.setMinimumHeight(170)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_data(self, series: dict[str, list[tuple[float, float]]],
                 guides: list[tuple[float, str]] | None = None) -> None:
        self.series = series
        if guides is not None:
            self.guides = guides
        self.update()

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        left, right, top, bottom = 40, 12, 24, 22
        plot = QRectF(left, top, w - left - right, h - top - bottom)
        p.fillRect(self.rect(), QColor("white"))
        f = QFont(self.font()); f.setPointSize(9); p.setFont(f)
        p.setPen(INK)
        p.drawText(QRectF(left, 2, plot.width(), 20), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        # 범례
        x = plot.right()
        for name, color in reversed(list(SERIES.items())):
            if name not in self.series:
                continue
            tw = p.fontMetrics().horizontalAdvance(name)
            x -= tw + 22
            p.setPen(QPen(color, 2)); p.drawLine(QPointF(x, 12), QPointF(x + 14, 12))
            p.setPen(INK); p.drawText(QPointF(x + 18, 16), name)
        # 눈금
        for v in (0, 25, 50, 75, 100):
            y = plot.bottom() - plot.height() * v / 100
            p.setPen(QPen(GRID, 1)); p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(MUTED); p.drawText(QRectF(0, y - 8, left - 6, 16),
                                        Qt.AlignRight | Qt.AlignVCenter, f"{v}%")
        guide_labels = []
        for v, label in self.guides:
            y = plot.bottom() - plot.height() * v / 100
            p.setPen(QPen(MUTED, 1, Qt.DashLine))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            guide_labels.append((y, label))
        pts = [pt for s in self.series.values() for pt in s]
        if len(pts) < 2:
            p.setPen(MUTED)
            p.drawText(plot, Qt.AlignCenter, "데이터를 모으는 중")
            return
        t0, t1 = min(t for t, _ in pts), max(t for t, _ in pts)
        span = max(t1 - t0, 1.0)
        for name, data in self.series.items():
            if len(data) < 2:
                continue
            path = QPainterPath()
            for i, (t, v) in enumerate(data):
                pt = QPointF(plot.left() + plot.width() * (t - t0) / span,
                             plot.bottom() - plot.height() * max(0, min(100, v)) / 100)
                path.moveTo(pt) if i == 0 else path.lineTo(pt)
            p.setPen(QPen(SERIES.get(name, INK), 2)); p.drawPath(path)
        small = QFont(self.font()); small.setPointSize(8); p.setFont(small)
        for y, label in guide_labels:        # 선 위에 겹치지 않게 오른쪽 끝에 흰 배경으로 표시
            tw = p.fontMetrics().horizontalAdvance(label) + 8
            box = QRectF(plot.right() - tw, y - 15, tw, 14)
            p.fillRect(box, QColor(255, 255, 255, 220))
            p.setPen(MUTED); p.drawText(box, Qt.AlignCenter, label)
        p.setFont(f)
        p.setPen(MUTED)
        fmt = "%H:%M" if span < 86400 else "%m-%d %H:%M"
        p.drawText(QRectF(plot.left(), plot.bottom() + 4, 120, 16), Qt.AlignLeft,
                   datetime.fromtimestamp(t0).strftime(fmt))
        p.drawText(QRectF(plot.right() - 120, plot.bottom() + 4, 120, 16), Qt.AlignRight,
                   datetime.fromtimestamp(t1).strftime(fmt))


class Badge(QLabel):
    """둥근 배경의 상태 표시."""

    def __init__(self, text: str = "", parent=None) -> None:
        super().__init__(text, parent)
        self.set("-", "#9ca3af")

    def set(self, text: str, color: str) -> None:
        self.setText(text)
        self.setStyleSheet(f"QLabel {{ background:{color}; color:white; border-radius:9px;"
                           f" padding:2px 10px; font-weight:600; }}")


def fmt_idle(sec: float | None) -> str:
    if sec is None:
        return "-"
    if sec < 60:
        return f"{sec:.0f}초"
    if sec < 3600:
        return f"{sec / 60:.0f}분"
    if sec < 86400:
        return f"{sec / 3600:.1f}시간"
    return f"{sec / 86400:.1f}일"
