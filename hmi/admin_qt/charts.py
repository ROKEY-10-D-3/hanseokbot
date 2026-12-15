"""QPainter로 직접 그리는 작은 차트들 (pyqtgraph·QtChart 없이)

  BarChart   막대 (강조 막대 하나는 금색)
  DonutChart 도넛 + 범례(퍼센트)
  Sparkline  작은 꺾은선
  StatCard   제목 + 큰 숫자 + 설명 + (선택) 진행 막대
"""
from __future__ import annotations

import math

from PyQt5.QtCore import QRectF, QSize, Qt
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QFrame, QLabel, QSizePolicy, QVBoxLayout, QWidget

# 색 (app.py STYLE과 같은 계열)
BG = "#fffdf8"
INK = "#2b2622"
TEAL = "#1f7a74"
RED = "#b8312f"
GOLD = "#b5772b"
MUTED = "#8a7f72"
GRID = "#ece4d4"
BORDER = "#e6dcc9"
FONT_FAMILY = "Noto Sans CJK KR"


def _font(px: int, bold: bool = False) -> QFont:
    f = QFont(FONT_FAMILY)
    f.setPixelSize(px)
    f.setBold(bold)
    return f


def nice_max(v: float) -> float:
    """눈금이 깔끔하게 떨어지는 최댓값 (1, 2, 5 × 10^n)"""
    if v <= 0:
        return 1.0
    exp = 10 ** math.floor(math.log10(v))
    for m in (1, 2, 2.5, 5, 10):
        if v <= m * exp:
            return m * exp
    return 10 * exp


def _fmt(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:.1f}"


def _empty(p: QPainter, rect: QRectF, text: str = "자료 없음"):
    p.setPen(QColor(MUTED))
    p.setFont(_font(13))
    p.drawText(rect, Qt.AlignCenter, text)


class _ChartBase(QWidget):
    def __init__(self, parent=None, title: str = ""):
        super().__init__(parent)
        self._title = title
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumHeight(150)

    def set_title(self, title: str):
        self._title = title
        self.update()

    def title(self) -> str:
        return self._title

    def sizeHint(self):
        return QSize(360, 210)

    def _begin(self) -> tuple[QPainter, QRectF]:
        """배경 칠하고 제목 그린 뒤, 남은 그림 영역을 돌려준다"""
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        r = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        if self._title:
            p.setPen(QColor(INK))
            p.setFont(_font(13, True))
            p.drawText(QRectF(r.left() + 2, r.top(), r.width(), 20), Qt.AlignLeft | Qt.AlignVCenter, self._title)
            r.setTop(r.top() + 24)
        return p, r


class BarChart(_ChartBase):
    """막대 차트: set_data(labels, values, highlight_index=None, unit="")"""

    def __init__(self, parent=None, title: str = ""):
        super().__init__(parent, title)
        self.labels: list[str] = []
        self.values: list[float] = []
        self.highlight_index: int | None = None
        self.unit = ""
        self.color = QColor(TEAL)
        self.highlight_color = QColor(GOLD)

    def set_data(self, labels, values, highlight_index=None, unit: str = ""):
        self.labels = [str(x) for x in labels]
        self.values = [float(v or 0) for v in values]
        self.highlight_index = highlight_index
        self.unit = unit
        self.update()

    def paintEvent(self, _e):
        p, r = self._begin()
        try:
            if not self.values or not self.labels:
                _empty(p, r)
                return
            n = len(self.values)
            top = nice_max(max(self.values))
            fm_small = QFontMetrics(_font(11))
            y_w = max(fm_small.horizontalAdvance(_fmt(top)), fm_small.horizontalAdvance("0")) + 8
            plot = QRectF(r.left() + y_w, r.top() + 16, r.width() - y_w - 4, r.height() - 16 - 20)
            if plot.height() < 20 or plot.width() < 20:
                return
            # 가로 눈금선 (4칸)
            p.setFont(_font(11))
            for i in range(5):
                v = top * i / 4
                y = plot.bottom() - plot.height() * i / 4
                p.setPen(QPen(QColor(GRID if i else BORDER), 1))
                p.drawLine(int(plot.left()), int(y), int(plot.right()), int(y))
                if i in (0, 2, 4) and (top >= 4 or float(v).is_integer()):
                    p.setPen(QColor(MUTED))
                    p.drawText(QRectF(r.left(), y - 8, y_w - 5, 16), Qt.AlignRight | Qt.AlignVCenter, _fmt(v))
            # 막대
            slot = plot.width() / n
            bw = max(2.0, min(slot * 0.66, 46.0))
            vals_fit = all(fm_small.horizontalAdvance(_fmt(v)) <= slot + 2 for v in self.values)
            for i, v in enumerate(self.values):
                cx = plot.left() + slot * (i + 0.5)
                h = plot.height() * (v / top) if top else 0
                col = self.highlight_color if i == self.highlight_index else self.color
                if h > 0:
                    path = QPainterPath()
                    rad = min(4.0, bw / 2, h)
                    path.addRoundedRect(QRectF(cx - bw / 2, plot.bottom() - h, bw, h + rad), rad, rad)
                    p.save()
                    p.setClipRect(QRectF(plot.left(), plot.top() - 20, plot.width(), plot.height() + 20))
                    p.fillPath(path, col)
                    p.restore()
                # 값 (0은 생략 / 칸이 좁으면 강조 막대만)
                if v > 0 and (vals_fit or i == self.highlight_index):
                    p.setPen(QColor(GOLD if i == self.highlight_index else INK))
                    p.setFont(_font(11, i == self.highlight_index))
                    txt = _fmt(v)
                    tw = fm_small.horizontalAdvance(txt) + 6
                    p.drawText(QRectF(cx - tw / 2, plot.bottom() - h - 16, tw, 15), Qt.AlignCenter, txt)
            # x 이름: 겹치면 건너뜀 (강조 칸은 언제나)
            p.setFont(_font(11))
            lw = max(fm_small.horizontalAdvance(s) for s in self.labels) + 6
            step = max(1, math.ceil(lw / slot))
            for i, s in enumerate(self.labels):
                hl = i == self.highlight_index
                if i % step and not hl:
                    continue
                if not hl and self.highlight_index is not None and step > 1 and abs(i - self.highlight_index) < step:
                    continue   # 강조 이름과 겹치지 않게
                cx = plot.left() + slot * (i + 0.5)
                p.setPen(QColor(GOLD if hl else MUTED))
                p.setFont(_font(11, hl))
                p.drawText(QRectF(cx - lw / 2, plot.bottom() + 3, lw, 16), Qt.AlignHCenter | Qt.AlignTop, s)
            if self.unit:
                p.setPen(QColor(MUTED))
                p.setFont(_font(11))
                p.drawText(QRectF(r.left(), r.top() - 22, r.width() - 2, 18), Qt.AlignRight | Qt.AlignVCenter,
                           f"단위: {self.unit}")
        finally:
            p.end()


class DonutChart(_ChartBase):
    """도넛 차트: set_data([(이름, 값, 색), ...])"""

    def __init__(self, parent=None, title: str = ""):
        super().__init__(parent, title)
        self.items: list[tuple[str, float, QColor]] = []
        self.center_caption = "합계"

    def set_data(self, items):
        self.items = [(str(a), float(b or 0), QColor(c)) for a, b, c in items]
        self.update()

    def total(self) -> float:
        return sum(v for _, v, _ in self.items)

    def paintEvent(self, _e):
        p, r = self._begin()
        try:
            total = self.total()
            if not self.items or total <= 0:
                _empty(p, r)
                return
            fm = QFontMetrics(_font(12))
            leg_w = max(fm.horizontalAdvance(f"{n}  {_fmt(v)} (100%)") for n, v, _ in self.items) + 26
            d = min(r.height() - 4, r.width() - leg_w - 16, 190)
            if d < 50:                      # 좁으면 범례 아래로
                d = min(r.width(), r.height() * 0.55)
                circle = QRectF(r.center().x() - d / 2, r.top(), d, d)
                leg = QRectF(r.left(), circle.bottom() + 6, r.width(), r.bottom() - circle.bottom() - 6)
            else:                           # 도넛 + 범례를 가운데로 모음
                lw = min(r.width() - d - 18, leg_w + 60)
                x0 = r.left() + max(0.0, (r.width() - d - 18 - lw) / 2)
                circle = QRectF(x0, r.center().y() - d / 2, d, d)
                leg = QRectF(circle.right() + 18, r.top(), lw, r.height())
            thick = max(10.0, d * 0.2)
            ring = circle.adjusted(thick / 2, thick / 2, -thick / 2, -thick / 2)
            start = 90 * 16
            for _, v, col in self.items:
                if v <= 0:
                    continue
                span = -int(round(360 * 16 * v / total))
                p.setPen(QPen(col, thick, Qt.SolidLine, Qt.FlatCap))
                p.drawArc(ring, start, span)
                start += span
            # 가운데 합계
            p.setPen(QColor(INK))
            p.setFont(_font(max(14, int(d * 0.16)), True))
            p.drawText(circle.adjusted(0, -10, 0, -10), Qt.AlignCenter, _fmt(total))
            p.setPen(QColor(MUTED))
            p.setFont(_font(11))
            p.drawText(circle.adjusted(0, d * 0.22, 0, d * 0.22), Qt.AlignCenter, self.center_caption)
            # 범례
            row_h = 22
            y = leg.top() + max(0.0, (leg.height() - row_h * len(self.items)) / 2)
            for name, v, col in self.items:
                p.setPen(Qt.NoPen)
                p.setBrush(col)
                p.drawRoundedRect(QRectF(leg.left(), y + 6, 11, 11), 3, 3)
                pct = 100 * v / total
                p.setPen(QColor(INK))
                p.setFont(_font(12))
                p.drawText(QRectF(leg.left() + 18, y, leg.width() - 18, row_h), Qt.AlignLeft | Qt.AlignVCenter,
                           f"{name}")
                p.setPen(QColor(MUTED))
                p.drawText(QRectF(leg.left() + 18, y, leg.width() - 18, row_h), Qt.AlignRight | Qt.AlignVCenter,
                           f"{_fmt(v)} ({pct:.0f}%)")
                y += row_h
        finally:
            p.end()


class Sparkline(QWidget):
    """작은 꺾은선: set_data(values)"""

    def __init__(self, parent=None, color: str = TEAL):
        super().__init__(parent)
        self.values: list[float] = []
        self.color = QColor(color)
        self.setMinimumSize(60, 22)

    def sizeHint(self):
        return QSize(120, 28)

    def set_data(self, values):
        self.values = [float(v or 0) for v in values]
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        try:
            if len(self.values) < 2:
                return
            r = QRectF(self.rect()).adjusted(2, 3, -2, -3)
            lo, hi = min(self.values), max(self.values)
            span = (hi - lo) or 1.0
            n = len(self.values)
            path = QPainterPath()
            for i, v in enumerate(self.values):
                x = r.left() + r.width() * i / (n - 1)
                y = r.bottom() - r.height() * (v - lo) / span
                path.moveTo(x, y) if i == 0 else path.lineTo(x, y)
            p.setPen(QPen(self.color, 2))
            p.drawPath(path)
        finally:
            p.end()


class _Progress(QWidget):
    """얇은 진행 막대 (0..1, 1 넘으면 꽉 참)"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ratio = 0.0
        self.color = QColor(TEAL)
        self.setFixedHeight(8)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        try:
            r = QRectF(self.rect())
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#efe7d8"))
            p.drawRoundedRect(r, 4, 4)
            w = r.width() * max(0.0, min(1.0, self.ratio))
            if w > 0:
                p.setBrush(self.color)
                p.drawRoundedRect(QRectF(r.left(), r.top(), max(w, 8), r.height()), 4, 4)
        finally:
            p.end()


class StatCard(QFrame):
    """숫자 카드: 제목 / 큰 값 / 설명 / (선택) 진행 막대"""

    def __init__(self, title: str, value: str = "–", sub: str = "", accent: str | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("statCard")
        self.setStyleSheet(
            f"QFrame#statCard {{ background: {BG}; border: 1px solid {BORDER}; border-radius: 14px; }}"
            f"QLabel#statTitle {{ color: {MUTED}; font-size: 12px; font-weight: 600; }}"
            f"QLabel#statSub {{ color: {MUTED}; font-size: 12px; }}")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(4)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("statTitle")
        self.value_label = QLabel(value)
        self.value_label.setObjectName("statValue")
        self.sub_label = QLabel(sub)
        self.sub_label.setObjectName("statSub")
        self.sub_label.setWordWrap(True)
        self.progress = _Progress()
        self.progress.hide()
        lay.addWidget(self.title_label)
        lay.addWidget(self.value_label)
        lay.addWidget(self.progress)
        lay.addWidget(self.sub_label)
        lay.addStretch(1)
        self._accent = accent or INK
        self._apply_accent()

    def _apply_accent(self):
        self.value_label.setStyleSheet(f"color: {self._accent}; font-size: 28px; font-weight: 800;")
        self.progress.color = QColor(self._accent if self._accent != INK else TEAL)
        self.progress.update()

    def set_value(self, value, sub: str | None = None):
        self.value_label.setText(str(value))
        if sub is not None:
            self.sub_label.setText(sub)

    def set_sub(self, sub: str):
        self.sub_label.setText(sub)

    def set_accent(self, color: str | None):
        self._accent = color or INK
        self._apply_accent()

    def set_progress(self, ratio: float | None):
        """None이면 막대 숨김"""
        if ratio is None:
            self.progress.hide()
            return
        self.progress.ratio = float(ratio)
        self.progress.show()
        self.progress.update()

    def value(self) -> str:
        return self.value_label.text()
