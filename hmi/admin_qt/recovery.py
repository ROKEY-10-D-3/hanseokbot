"""recovery.py — PyQt 관리자 창의 '복구' 탭과 '진단' 탭

복구: 두산 로봇이 멈췄을 때 펜던트에 가지 않고 흔한 경우를 푼다.
  ① 알람 원인 확인(아래 목록) → ② 보호정지 해제 / 서보 켜기 (SetRobotControl 2 / 3)
  → ③ 위로 올리기 → ④ 홈 이동 (③④는 운영 탭과 같은 로봇 노드 명령)
  비상정지(STATE 6)·직접 교시·설정 변경은 펜던트에서 (안전 등급 장치라 앱이 대신하지 않음).
진단: 화면·로봇이 안 움직일 때 어디가 끊겼는지 터미널 없이 좁힌다.
  웹 서버(8000)·rosbridge(9090) 포트, 로봇 노드(/admin_cmd 구독), 두산 드라이버·정지 서비스,
  로봇 노드 상태 수신, 기록 파일 위치(폴더 열기), 코드 버전(git 커밋).
"""
from __future__ import annotations

import socket
import subprocess
import time
from pathlib import Path

from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (QAbstractItemView, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                             QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import config
from .api_client import REASON_KO

LEVEL = {1: ("정보", "#455a64"), 2: ("경고", "#ef6c00"), 3: ("오류", "#c62828")}
GROUP = {1: "시스템", 2: "동작", 3: "펜던트", 4: "인버터", 5: "안전 제어기"}
REPO = Path(__file__).resolve().parents[2]


def fmt_pos(p):
    if not p:
        return "-"
    x, y, z, a, b, c = (list(p) + [0] * 6)[:6]
    return f"x {x:.1f}  y {y:.1f}  z {z:.1f} mm   ·   A {a:.1f}  B {b:.1f}  C {c:.1f}°"


class RecoveryPanel(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.state = None          # 두산 robot_state (int) 또는 None(모름)
        self.mode = None
        self.pos = None
        self.at = 0.0              # 마지막으로 상태를 읽은 시각 (monotonic)
        self.busy = None           # 보내고 결과를 기다리는 복구 명령 이름

        v = QVBoxLayout(self)
        v.setSpacing(12)
        self.lb_fault = QLabel("")               # 마지막 로봇 오류 (어느 글자 몇 번째 획)
        self.lb_fault.setObjectName("warn")
        self.lb_fault.setWordWrap(True)
        self.lb_fault.hide()
        v.addWidget(self.lb_fault)
        # 로봇 노드(FSM) 오류: 두산 로봇은 '대기'인데 노드만 오류(E6 붓펜 낙하 등)면 예전에는 이 탭에 아무 표시가 없었음 (12/15 QA)
        self.lb_node = QLabel("")
        self.lb_node.setObjectName("nodeErr")
        self.lb_node.setWordWrap(True)
        self.lb_node.hide()
        v.addWidget(self.lb_node)
        top = QHBoxLayout()
        v.addLayout(top)

        st = QGroupBox("두산 로봇 상태")
        g = QGridLayout(st)
        self.lb = {}
        for r, (key, title) in enumerate([("state", "상태"), ("mode", "모드"), ("pos", "손끝 위치 (베이스)"),
                                          ("read", "읽은 시각")]):
            k = QLabel(title)
            k.setProperty("class", "k")
            val = QLabel("-")
            val.setObjectName("val")
            g.addWidget(k, r, 0)
            g.addWidget(val, r, 1)
            self.lb[key] = val
        g.setColumnStretch(1, 1)
        g.setRowStretch(4, 1)
        g.setVerticalSpacing(14)
        top.addWidget(st, 3)

        steps = QGroupBox("멈췄을 때 순서")
        sv = QVBoxLayout(steps)
        sv.setSpacing(8)
        sv.addWidget(QLabel("① 아래 알람에서 원인을 봅니다 (사람·물건이 닿았는지 먼저 확인)"))
        row = QHBoxLayout()
        sv.addWidget(QLabel("② 상태에 맞는 해제를 누릅니다"))
        self.btn = {}
        for key, (code, label, states) in config.CONTROL.items():
            b = QPushButton(label)
            b.setProperty("class", "rc")
            b.setProperty("kind", "primary")          # 지금 눌러야 할 때(켜졌을 때)만 청록으로 눈에 띄게
            b.clicked.connect(lambda _=False, key=key: self.control(key))
            row.addWidget(b)
            self.btn[key] = b
        sv.addLayout(row)
        sv.addWidget(QLabel("③ 붓이 종이에 닿아 있으면 위로 올린 뒤 ④ 홈으로 보냅니다"))
        row2 = QHBoxLayout()
        for cmd in ("lift", "home"):
            b = QPushButton(config.LABEL[cmd])
            b.setProperty("class", "rc")
            b.clicked.connect(lambda _=False, cmd=cmd: self.win.send(cmd))
            row2.addWidget(b)
            self.btn[cmd] = b
        sv.addLayout(row2)
        row3 = QHBoxLayout()
        self.btn_unlock = QPushButton("⑤ 관람객 화면 잠금 풀기")
        self.btn_unlock.setToolTip("로봇 통신 끊김·오류로 잠긴 관람객 화면을 다시 쓸 수 있게 (웹 관리자 '사용자 모드 복귀'와 같음)")
        self.btn_unlock.clicked.connect(self.unlock)
        row3.addWidget(self.btn_unlock)
        self.lb_lock = QLabel("")
        self.lb_lock.setProperty("class", "k")
        self.lb_lock.setWordWrap(True)
        row3.addWidget(self.lb_lock, 1)
        sv.addLayout(row3)
        self.lb_hint = QLabel("")
        self.lb_hint.setObjectName("pending")
        self.lb_hint.setWordWrap(True)
        sv.addWidget(self.lb_hint)
        top.addWidget(steps, 4)

        al = QGroupBox("두산 알람 (최근 것이 위)")
        av = QVBoxLayout(al)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["시각", "수준", "코드", "내용"])
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        h = self.table.horizontalHeader()
        for i in range(3):
            h.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        h.setStretchLastSection(True)
        av.addWidget(self.table)
        v.addWidget(al, 1)

    # ───────── 로봇에서 온 것 ─────────
    def on_robot(self, d):
        if self.state != d.get("state"):
            self._alarm_key = None
        self.state, self.mode, self.pos = d.get("state"), d.get("mode"), d.get("pos")
        self.at = time.monotonic()
        self.refresh()

    def on_alarm(self, a):
        lv, color = LEVEL.get(a.get("level"), (str(a.get("level")), "#455a64"))
        when = "앱 켜기 전" if a.get("last") else time.strftime("%H:%M:%S")
        key = tuple(a.get(k) for k in ("level", "group", "code", "msg", "last"))
        now = time.monotonic()
        if (self.table.rowCount() and key == getattr(self, "_alarm_key", None)
                and now - self._alarm_at < 2):
            self._alarm_at = now
            self._alarm_count += 1
            self.table.item(0, 0).setText(f"{when} · {self._alarm_count}회")
            self.win.flog.info("두산 알람 반복 %s · %s", a.get("code"), a.get("msg"))
            return
        self._alarm_key, self._alarm_at, self._alarm_count = key, now, 1
        self.table.insertRow(0)
        grp = GROUP.get(a.get("group"), "")
        for i, val in enumerate([when, f"{lv} · {grp}" if grp else lv, str(a.get("code")), a.get("msg", "")]):
            it = QTableWidgetItem(val)
            if i == 1:
                it.setForeground(QColor(color))
            self.table.setItem(0, i, it)
        while self.table.rowCount() > 30:
            self.table.removeRow(self.table.rowCount() - 1)
        if a.get("level", 0) >= 2:
            self.win.add_log("info", "info", f"두산 알람 {a.get('code')}: {a.get('msg') or '(설명 없음 — 펜던트 알람 기록에서 확인)'}"[:120])
        self.win.refresh()

    def on_control_done(self, ok, msg):
        name = self.busy or "복구"
        self.busy = None
        self.win.add_log("info", "ok" if ok else "fail", f"{name}: {msg}")
        self.win.link.poll_robot()
        self.refresh()

    # ───────── 복구 명령 ─────────
    def control(self, key):
        code, label, states = config.CONTROL[key]
        if self.state not in states or self.busy:
            return
        box = QMessageBox(QMessageBox.Warning, label, f"{label}를 할까요?", parent=self)
        box.setInformativeText("사람·물건이 로봇에 닿아 있지 않은지, 알람 원인을 없앴는지 먼저 확인하세요.\n"
                               "해제해도 로봇은 움직이지 않습니다. 그다음 '위로 올리기' → '홈 이동' 순서로 복구하세요.")
        yes = box.addButton(label, QMessageBox.AcceptRole)
        box.addButton("취소", QMessageBox.RejectRole)
        box.setDefaultButton(box.buttons()[-1])
        if self.win.confirm_hook is not None:
            go = self.win.confirm_hook(label)
        else:
            box.exec_()
            go = box.clickedButton() is yes
        if not go:
            return
        self.busy = label
        self.win.add_log("info", "sent", f"{label} (SetRobotControl {code})")
        self.win.link.robot_control(code)
        self.refresh()

    def unlock(self):
        api = getattr(self.win, "api", None)
        if api is None:
            return
        try:
            lk = api.lock()
        except Exception as e:
            self.lb_lock.setText(f"서버에 연결할 수 없음: {e}")
            return
        if not lk.get("locked"):
            self.lb_lock.setText("관람객 화면은 잠겨 있지 않습니다")
            return
        why = self.unlock_blocker()
        if why:
            self.lb_lock.setText(f"아직 못 풉니다: {why}")
            self.win.add_log("info", "fail", f"관람객 화면 잠금 풀기 안 함 — {why}")
            return
        reason = REASON_KO.get(lk.get("reason"), lk.get("reason") or "?")
        go = self.win.confirm_hook("잠금 풀기") if self.win.confirm_hook else (
            QMessageBox.question(self, "잠금 풀기", f"관람객 화면 잠금을 풀까요?\n처음 사유: {reason}  {lk.get('detail', '')}\n"
                                 f"잠긴 시각: {lk.get('since', '')}\n\n로봇 노드는 지금 정상(대기)입니다. 종이·붓펜도 확인했나요?") == QMessageBox.Yes)
        if not go:
            return
        try:
            api.release_lock()
            self.win.add_log("info", "ok", f"관람객 화면 잠금 풀기 ({reason})")
            self.lb_lock.setText("잠금을 풀었습니다")
        except Exception as e:
            self.lb_lock.setText(f"풀지 못함: {e}")

    # ───────── 표시 ─────────
    def state_text(self):
        if self.state is None:
            return ("모름 (드라이버 꺼짐?)" if self.win.link.dsr_ready() is False else "-"), "#757575"
        return config.DSR_STATE.get(self.state, (f"상태 {self.state}", "#555"))

    def refresh(self):
        text, color = self.state_text()
        stale = self.at and time.monotonic() - self.at > 3 * config.DSR_POLL_S + 1
        if stale:
            text, color = text + " — 응답 없음", "#757575"
        self.lb["state"].setText(text)
        self.lb["state"].setStyleSheet(f"color:{color}; font-weight:700")
        self.lb["mode"].setText(config.DSR_MODE.get(self.mode, "-") if self.mode is not None else "-")
        self.lb["pos"].setText(fmt_pos(self.pos))
        self.lb["read"].setText(time.strftime("%H:%M:%S") if self.at and not stale else "-")
        calibrating = self.win.calib.running() if hasattr(self.win, "calib") else False
        for key, (code, label, states) in config.CONTROL.items():
            self.btn[key].setEnabled(self.state in states and not self.busy and not calibrating)
        for cmd in ("lift", "home"):
            self.btn[cmd].setEnabled(self.win.btns[cmd].isEnabled())
        hint = ""
        if self.state == 6:
            hint = "비상정지 상태입니다. 펜던트·비상정지 버튼을 풀고 펜던트에서 복구하세요 (앱으로는 풀지 않습니다)."
        elif self.state in (5, 9):
            hint = "보호정지입니다. 원인을 확인한 뒤 '보호정지 해제'를 누르세요."
        elif self.state in (3, 10):
            hint = "안전 꺼짐(서보 꺼짐)입니다. 주변을 확인한 뒤 '서보 켜기'를 누르세요."
        elif self.state == 4:
            hint = "직접 교시 모드입니다. 펜던트에서 끝내세요."
        elif self.busy:
            hint = f"{self.busy} 결과를 기다리는 중…"
        self.lb_hint.setText(hint)
        node = self.node_problem()
        self.lb_node.setVisible(bool(node))
        if node:
            self.lb_node.setText("⚠ " + node)
        lk = self.unlock_blocker()
        self.btn_unlock.setToolTip(lk or "로봇 통신 끊김·오류로 잠긴 관람객 화면을 다시 쓸 수 있게 (웹 관리자 '사용자 모드 복귀'와 같음)")

    def node_problem(self):
        """로봇 노드 쪽 문제와 할 일 한 문장 (없으면 '')"""
        w = self.win
        out = []
        if w.robot_state == "error":
            # 오류 문구 자체는 위 '마지막 로봇 오류' 줄과 상태 카드에 있으므로 여기서는 할 일만 (같은 문장 반복 줄임)
            err = "" if self.lb_fault.isVisible() else f" ({(w.node_detail or {}).get('error') or '이유 모름'})"
            out.append(f"로봇 노드 오류{err} → 붓이 종이에 닿아 있으면 ③ 위로 올리기, 그다음 ④ 홈 이동을 누르면 '대기'로 돌아옵니다.")
        if w.pen_drop_active():
            out.append("붓펜 낙하 신호가 계속 옵니다 → 붓펜을 거치대에 꽂고 [로봇] 탭 '펜 들기'로 다시 집으면 멈춥니다.")
        return "  ".join(out)

    def unlock_blocker(self):
        """관람객 화면 잠금을 풀면 곧바로 다시 잠길 상황이면 그 이유 (12/15 QA: 풀자마자 다른 사유로 다시 잠겼음)"""
        w = self.win
        if w.robot_state == "error":
            return "로봇 노드가 아직 오류 상태라 풀어도 바로 다시 잠깁니다. 먼저 ④ 홈 이동으로 '대기'를 만드세요."
        if w.pen_drop_active():
            return "붓펜 낙하 신호가 아직 와서 풀어도 바로 다시 잠깁니다. 먼저 '펜 들기'로 붓펜을 다시 집게 하세요."
        if w.robot_state in ("busy", "writing"):
            return "로봇이 동작 중입니다. 끝난 뒤 푸세요."
        return ""


class DiagPanel(QWidget):
    """진단: 무엇이 살아 있는지 한눈에 (2초마다 다시 봄)"""
    ROWS = [("web", "웹 서버 (localhost:8000)"), ("rosbridge", "rosbridge (localhost:9090)"),
            ("node", "로봇 노드 (/admin_cmd 구독)"), ("status", "로봇 노드 상태 수신"),
            ("dsr", "두산 드라이버 (상태 서비스)"), ("stop", "정지 서비스"),
            ("log", "기록 파일"), ("version", "코드 버전")]

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.next_at = 0.0
        v = QVBoxLayout(self)
        box = QGroupBox("연결 점검 (2초마다)")
        g = QGridLayout(box)
        self.lb = {}
        for r, (key, title) in enumerate(self.ROWS):
            k = QLabel(title)
            k.setProperty("class", "k")
            val = QLabel("-")
            val.setObjectName("val")
            val.setWordWrap(True)
            k.setMinimumWidth(190)
            g.addWidget(k, r, 0)
            g.addWidget(val, r, 1)
            self.lb[key] = val
        g.setColumnStretch(1, 1)
        self.btn_log = QPushButton("기록 폴더 열기")
        self.btn_log.clicked.connect(self.open_log)
        g.addWidget(self.btn_log, len(self.ROWS), 1)
        v.addWidget(box)
        self.lb["log"].setText(str(win.flog_path))
        self.lb["version"].setText(self.version())

    @staticmethod
    def version():
        try:
            r = subprocess.run(["git", "-C", str(REPO), "log", "-1", "--format=%h %ad %s", "--date=format:%m-%d %H:%M"],
                               capture_output=True, text=True, timeout=3)
            b = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--abbrev-ref", "HEAD"],
                               capture_output=True, text=True, timeout=3)
            return f"{b.stdout.strip()} · {r.stdout.strip()[:60]}" if r.returncode == 0 else "git 정보 없음"
        except (OSError, subprocess.SubprocessError):
            return "git 정보 없음"

    @staticmethod
    def port_open(port):
        with socket.socket() as s:
            s.settimeout(0.15)
            return s.connect_ex(("127.0.0.1", port)) == 0

    def open_log(self):
        try:
            subprocess.Popen(["xdg-open", str(Path(self.win.flog_path).parent)], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            self.win.add_log("info", "fail", f"폴더를 열지 못함: {e}")

    def set(self, key, ok, text):
        self.lb[key].setText(text)
        self.lb[key].setStyleSheet("" if ok is None else ("color:#2e7d32; font-weight:600" if ok
                                                          else "color:#c62828; font-weight:700"))

    def refresh(self):
        now = time.monotonic()
        if now < self.next_at:
            return
        self.next_at = now + 2.0
        w, L = self.win, self.win.link
        web, rb = w.server_ports()
        self.set("web", web, "열림" if web else "닫힘 — hmi/server.py가 꺼짐")
        self.set("rosbridge", rb, "열림" if rb else "닫힘 — 관람객 화면이 로봇과 통신 못 함 (rosbridge 실행)")
        n = L.listeners()
        self.set("node", None if n < 0 else n > 0, "알 수 없음" if n < 0 else (f"{n}개" if n else "없음 — 로봇 노드 꺼짐"))
        if not w.status_at:
            self.set("status", False, "받은 적 없음")
        else:
            ago = now - w.status_at
            self.set("status", ago <= config.STATUS_STALE_S, f"{ago:.0f}초 전 ({w.robot_state})")
        d = L.dsr_ready()
        self.set("dsr", d, {True: "보임", False: "안 보임 — 두산 드라이버 꺼짐·이름공간 확인", None: "알 수 없음"}[d])
        sr = L.stop_ready()
        self.set("stop", sr, {True: "보임", False: "안 보임!", None: "알 수 없음"}[sr])
