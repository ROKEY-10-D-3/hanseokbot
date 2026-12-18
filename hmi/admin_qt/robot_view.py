"""robot_view.py — PyQt 관리자 '운영' 화면(첫 화면): 조작 버튼 + 위치 + 복구 (2026-12-15, 12/17 다시 짬)

  - 관절: 두산 /dsr01/joint_states (links.joints 시그널, 10 Hz) [deg]
  - 손끝: get_current_posx (links.robot 시그널, 1초마다) X Y Z [mm] A B C [deg]
  - 조작 버튼은 app.AdminWindow가 만든 것(win.btns)을 여기에 배치만 함 (동작·막기 규칙은 app 그대로)
  - 복구(recovery.RecoveryPanel)는 아래에 그대로 붙임. 위로 올리기·홈 이동 버튼은 조작 칸에 하나씩만 있음
  - 3D 팔 그림은 넣지 않음 (관리자가 옆에서 실물을 봄, 2026-12-15 결정)
"""
from __future__ import annotations

import math

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .dashboard import page_head

# 특이점 근처 경고: J5가 0°에 가까우면 손목 특이점 (두산 알람 3205 계열)
J5_SINGULAR_DEG = 5.0
OPS = [("이동", "lift", "home"), ("붓펜", "pen_pick", "pen_place"), ("그리퍼", "grip_open", "grip_close"),
       ("작성 중", "pause", "resume")]


def num(x, unit):
    """소수 한 자리. -0.0은 0.0으로"""
    return f"{round(x, 1) + 0.0:.1f}{unit}"


class RobotView(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        rec = win.recovery
        page = QVBoxLayout(self)
        auth = QLabel("제어권")
        auth.setProperty("class", "k")
        auth.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        page.addWidget(page_head("운영", auth, rec.lb["auth"], rec.btn_auth["authority_take"], rec.btn_auth["authority_give"]))
        h = QHBoxLayout()
        h.setSpacing(10)
        page.addLayout(h)

        ops = QGroupBox("조작")
        og = QGridLayout(ops)
        og.setHorizontalSpacing(10)
        og.setVerticalSpacing(8)
        for r, (name, *cmds) in enumerate(OPS):
            k = QLabel(name)
            k.setObjectName("group")
            og.addWidget(k, r, 0)
            for c, cmd in enumerate(cmds):
                og.addWidget(win.btns[cmd], r, c + 1)
        og.setColumnStretch(1, 1)
        og.setColumnStretch(2, 1)
        win.lb_why.setMinimumHeight(22)
        og.addWidget(win.lb_why, len(OPS), 0, 1, 3)
        og.setRowStretch(len(OPS) + 1, 1)
        h.addWidget(ops, 1)

        pos = QGroupBox("지금 위치")
        g = QGridLayout(pos)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(4)
        for c in range(3):
            g.setColumnStretch(c, 1)
        self.jl = self._block(g, 0, "관절", [f"J{i + 1}" for i in range(6)])
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet("background:#e6dcc9")
        g.addWidget(line, 3, 0, 1, 3)
        self.pl = self._block(g, 4, "손끝 (로봇 베이스 기준)", list("XYZABC"))
        self.lb_warn = QLabel("")
        self.lb_warn.setObjectName("pending")
        self.lb_warn.setMinimumHeight(22)
        g.addWidget(self.lb_warn, 7, 0, 1, 3)
        g.setRowStretch(8, 1)
        h.addWidget(pos, 1)
        page.addWidget(rec, 1)

    @staticmethod
    def _block(g, row, title, names):
        """제목 한 줄 + 여섯 값(두 줄). 이름 바로 옆에 값"""
        t = QLabel(title)
        t.setObjectName("group")
        g.addWidget(t, row, 0, 1, 3)
        out = []
        for i, name in enumerate(names):
            k, v = QLabel(name), QLabel("-")
            k.setObjectName("axis")
            k.setFixedWidth(28)
            v.setObjectName("num")
            cell = QHBoxLayout()
            cell.setSpacing(4)
            cell.addWidget(k)
            cell.addWidget(v, 1)
            g.addLayout(cell, row + 1 + i // 3, i % 3)
            out.append(v)
        return out

    def on_joints(self, q):
        deg = [math.degrees(a) for a in q]
        for v, a in zip(self.jl, deg):
            v.setText(num(a, "°"))
        near = len(deg) >= 5 and abs(deg[4]) < J5_SINGULAR_DEG
        self.jl[4].setStyleSheet("color:#b5772b" if near else "")
        self.lb_warn.setText(f"J5 {deg[4]:.1f}° — 손목 특이점 근처 (움직이면 알람이 날 수 있음)" if near else "")

    def on_robot(self, d):
        for i, (v, x) in enumerate(zip(self.pl, d.get("pos") or [])):
            v.setText(num(x, " mm" if i < 3 else "°"))
