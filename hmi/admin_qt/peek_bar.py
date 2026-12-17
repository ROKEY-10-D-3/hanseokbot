"""peek_bar.py — 관람객 화면을 보는 동안 떠 있는 작은 막대 (관리자 창은 숨김, 닫지 않음)

전체 화면 관리자 창이 관람객 화면을 덮으므로, '관람객 화면 보기'를 누르면 이 막대만 맨 위에 남긴다.
정지 단추와 로봇 상태는 늘 보여야 해서 막대에도 있다. 막대 글 부분을 마우스로 끌어 옮길 수 있다.
"""
from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

STYLE = """
QFrame#peek { background: #2b2520; border: 2px solid #5a4f43; border-radius: 14px; }
QFrame#peek[alert="true"] { border-color: #e53935; background: #5a1f1c; }
QLabel { color: #f5efe0; background: transparent; }
QLabel#state { font-size: 18px; font-weight: 800; }
QLabel#todo { font-size: 14px; }
QPushButton { font-size: 17px; font-weight: 800; color: white; border: none; border-radius: 10px; padding: 0 18px; }
QPushButton#stop { background: #b8312f; }
QPushButton#stop:hover { background: #c94340; }
QPushButton#back { background: #1f7a74; }
QPushButton#back:hover { background: #26928b; }
"""


class PeekBar(QWidget):
    def __init__(self, on_stop, on_back):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("한석봇 관리자 (관람객 화면 보는 중)")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self.setStyleSheet(STYLE)
        self.grab_at = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.box = QFrame()
        self.box.setObjectName("peek")
        lay.addWidget(self.box)
        h = QHBoxLayout(self.box)
        h.setContentsMargins(12, 8, 12, 8)
        h.setSpacing(14)
        self.btn_stop = QPushButton("■  정지")
        self.btn_stop.setObjectName("stop")
        self.btn_stop.clicked.connect(on_stop)
        v = QVBoxLayout()
        v.setSpacing(0)
        self.lb_state, self.lb_todo = QLabel("-"), QLabel("")
        self.lb_state.setObjectName("state")
        self.lb_todo.setObjectName("todo")
        for lb in (self.lb_state, self.lb_todo):
            lb.setFixedWidth(330)
            v.addWidget(lb)
        self.btn_back = QPushButton("관리자 화면으로")
        self.btn_back.setObjectName("back")
        self.btn_back.clicked.connect(on_back)
        for b in (self.btn_stop, self.btn_back):
            b.setFixedHeight(52)
            b.setFocusPolicy(Qt.NoFocus)                  # 마우스로만 (키보드 조작 없음)
            b.setCursor(Qt.PointingHandCursor)
        h.addWidget(self.btn_stop)
        h.addLayout(v)
        h.addWidget(self.btn_back)
        self.adjustSize()

    def open_at_top(self, screen=None):
        g = (screen or QApplication.primaryScreen()).availableGeometry()
        self.move(g.x() + (g.width() - self.width()) // 2, g.y() + 6)
        self.show()
        self.raise_()

    def set_state(self, title, todo, alert):
        for lb, t in ((self.lb_state, title), (self.lb_todo, todo)):
            lb.setText(lb.fontMetrics().elidedText(t, Qt.ElideRight, lb.width()))
            lb.setToolTip(t)
        a = "true" if alert else "false"
        if self.box.property("alert") != a:
            self.box.setProperty("alert", a)
            self.box.style().unpolish(self.box)
            self.box.style().polish(self.box)

    # ───────── 마우스로 끌어 옮기기 ─────────
    def mousePressEvent(self, ev):
        self.grab_at = ev.globalPos() - self.pos() if ev.button() == Qt.LeftButton else None

    def mouseMoveEvent(self, ev):
        if self.grab_at is not None:
            self.move(ev.globalPos() - self.grab_at)

    def mouseReleaseEvent(self, _ev):
        self.grab_at = None
