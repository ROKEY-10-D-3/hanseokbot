"""robot_view.py — PyQt 관리자 '로봇' 탭: J1~J6·손끝 X Y Z A B C + 조작 버튼 (2026-12-15)

  - 관절: 두산 /dsr01/joint_states (links.joints 시그널, 10 Hz) [deg]
  - 손끝: get_current_posx (links.robot 시그널, 1초마다, 복구 탭과 같은 값) X Y Z [mm] A B C [deg]
  - 조작 버튼은 app.AdminWindow가 만든 것(win.btns)을 이 탭에 배치만 함 (동작·막기 규칙은 app 그대로)
  - 3D 팔 그림은 넣지 않음 (관리자가 옆에서 실물을 봄, 2026-12-15 결정)
"""
from __future__ import annotations

import math

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

# 특이점 근처 경고: J5가 0°에 가까우면 손목 특이점 (두산 알람 3205 계열)
J5_SINGULAR_DEG = 5.0


class RobotView(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        h = QHBoxLayout(self)
        h.setSpacing(14)

        pos = QGroupBox("관절 · 손끝 위치")
        g = QGridLayout(pos)
        g.setHorizontalSpacing(18)
        g.setVerticalSpacing(4)
        self.jl, self.pl = [], []
        for i in range(6):
            k = QLabel(f"J{i + 1} [°]")
            k.setProperty("class", "k")
            v = QLabel("-")
            v.setObjectName("val")
            v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            g.addWidget(k, i // 3 * 2, i % 3)
            g.addWidget(v, i // 3 * 2 + 1, i % 3)
            self.jl.append(v)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color:#e6dcc9")
        g.addWidget(line, 4, 0, 1, 3)
        for i, name in enumerate(("X", "Y", "Z", "A", "B", "C")):
            k = QLabel(name + (" [mm]" if i < 3 else " [°]"))
            k.setProperty("class", "k")
            v = QLabel("-")
            v.setObjectName("val")
            v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            g.addWidget(k, 5 + i // 3 * 2, i % 3)
            g.addWidget(v, 6 + i // 3 * 2, i % 3)
            self.pl.append(v)
        self.lb_warn = QLabel("")
        self.lb_warn.setObjectName("pending")
        self.lb_warn.setWordWrap(True)
        g.addWidget(self.lb_warn, 9, 0, 1, 3)
        left = QVBoxLayout()
        left.addWidget(pos)
        left.addStretch(1)
        h.addLayout(left, 4)

        right = QVBoxLayout()
        h.addLayout(right, 5)
        ops = QGroupBox("로봇 조작 (펜던트 대신)")
        og = QGridLayout(ops)
        order = [["home", "lift"], ["pen_pick", "pen_place"], ["grip_open", "grip_close"], ["pause", "resume"]]
        for r, row in enumerate(order):
            for c, cmd in enumerate(row):
                og.addWidget(win.btns[cmd], r, c)
        right.addWidget(ops)
        right.addWidget(win.lb_pending)
        right.addWidget(win.lb_why)
        right.addStretch(1)

    def on_joints(self, q):
        deg = [math.degrees(a) for a in q]
        for v, a in zip(self.jl, deg):
            v.setText(f"{a:7.1f}")
        near = len(deg) >= 5 and abs(deg[4]) < J5_SINGULAR_DEG
        self.jl[4].setStyleSheet("color:#b5772b; font-weight:700" if near else "")
        self.lb_warn.setText(f"J5가 {deg[4]:.1f}° — 손목 특이점 근처 (움직이면 속도·특이점 알람이 날 수 있음)" if near else "")

    def on_robot(self, d):
        p = d.get("pos")
        if p:
            for v, x in zip(self.pl, p):
                v.setText(f"{x:8.1f}")
