"""recovery.py — PyQt 관리자 창 '운영' 화면의 복구 칸과 '기록·진단' 화면의 연결 점검

복구: 두산 로봇이 멈췄을 때 펜던트에 가지 않고 흔한 경우를 푼다. (12/17: 따로 있던 복구 탭을 운영 화면으로 합침)
  ① 알람 원인 확인 → ② 보호정지 해제 / 서보 켜기 (SetRobotControl, 상태별 값은 config.CONTROL)
  → ③ 위로 올리기 → ④ 홈 이동 (③④는 같은 화면 '조작' 칸의 버튼. 오류일 때 청록으로 바뀜) → ⑤ 관람객 화면 잠금 풀기
  비상정지(STATE 6)·직접 교시·설정 변경은 펜던트에서 (안전 등급 장치라 앱이 대신하지 않음).
진단: 화면·로봇이 안 움직일 때 어디가 끊겼는지 터미널 없이 좁힌다.
  웹 서버(8000)·로봇 게이트웨이(/api/health robot_link), 로봇 노드(/admin_cmd 구독), 두산 드라이버·정지 서비스,
  로봇 노드 상태 수신, 기록 파일 위치(폴더 열기), 코드 버전(git 커밋).
"""
from __future__ import annotations

import socket
import subprocess
import time
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (QAbstractItemView, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                             QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import config
from .logs_tab import event_log
from .api_client import REASON_KO
from .faults import error_code

LEVEL = {1: ("정보", "#455a64"), 2: ("경고", "#ef6c00"), 3: ("오류", "#c62828")}
GROUP = {1: "시스템", 2: "동작", 3: "펜던트", 4: "인버터", 5: "안전 제어기"}
REPO = Path(__file__).resolve().parents[2]


class RecoveryPanel(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.state = None          # 두산 robot_state (int) 또는 None(모름)
        self.mode = None
        self.at = 0.0              # 마지막으로 상태를 읽은 시각 (monotonic)
        self.busy = None           # 보내고 결과를 기다리는 복구 명령 이름

        self.lb = {}
        for key in ("state", "mode", "auth", "read"):
            self.lb[key] = QLabel("-")
            self.lb[key].setObjectName("val")

        # 제어권: 운영 화면 제목 줄 오른쪽에 놓는다 (robot_view.py)
        self.authority = None
        self.btn_auth = {}
        for cmd, tip in (("authority_take", "펜던트가 가진 제어권을 PC로 가져옵니다. 로봇은 움직이지 않습니다. 펜던트에 허용 창이 뜰 수 있어요."),
                         ("authority_give", "펜던트로 로봇을 움직이려 할 때. 대기 중에만 되고, 그동안 관람객 화면은 잠깁니다.")):
            b = QPushButton(config.LABEL[cmd])
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, cmd=cmd: self.win.send(cmd))
            self.btn_auth[cmd] = b

        top = QHBoxLayout(self)
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(10)
        self.steps = steps = QGroupBox("복구 — 로봇이 멈췄을 때 번호 순서대로")
        sv = QVBoxLayout(steps)
        sv.setSpacing(8)
        sv.addWidget(QLabel("① 사람·물건이 닿았는지, 원인이 무엇인지 봅니다   ② 켜져 있는 버튼을 누릅니다"))
        row = QHBoxLayout()
        self.btn = {}
        for key, (label, _codes) in config.CONTROL.items():
            b = QPushButton(label)
            b.setProperty("class", "rc")
            b.setProperty("kind", "primary")          # 지금 눌러야 할 때(켜졌을 때)만 청록으로 눈에 띄게
            b.clicked.connect(lambda _=False, key=key: self.control(key))
            row.addWidget(b)
            self.btn[key] = b
        self.btn_reconnect = QPushButton(config.LABEL["reconnect"])
        self.btn_reconnect.setProperty("class", "rc")
        self.btn_reconnect.setToolTip("로봇이 응답하지 않을 때: 드라이버를 확인하고, 멈췄으면 다시 켭니다. 로봇은 움직이지 않습니다. 오류 상태에서만 눌러집니다.")
        self.btn_reconnect.clicked.connect(lambda: self.win.send("reconnect"))
        row.addWidget(self.btn_reconnect)
        sv.addLayout(row)
        row3 = QHBoxLayout()
        row3.addWidget(QLabel("③ 위 조작 칸의 '위로 올리기'   ④ '홈 이동'"))
        row3.addStretch(1)
        self.btn_unlock = QPushButton("⑤ 관람객 화면 잠금 풀기")
        self.btn_unlock.setToolTip("로봇 통신 끊김·오류로 잠긴 관람객 화면을 다시 쓸 수 있게 (웹 관리자 '관람객 화면으로'와 같음)")
        self.btn_unlock.clicked.connect(self.unlock)
        row3.addWidget(self.btn_unlock)
        sv.addLayout(row3)
        # 안내 글은 단추 아래에만: 문제가 생겨 글이 길어져도 누르던 단추가 움직이지 않는다
        self.lb_lock = QLabel("")
        self.lb_lock.setObjectName("sub")
        self.lb_lock.hide()
        self.lb_ok = QLabel("지금은 멈춤·오류가 없습니다")
        self.lb_ok.setObjectName("sub")
        self.lb_hint = QLabel("")
        self.lb_hint.setObjectName("pending")
        # 로봇 노드(FSM) 오류: 두산 로봇은 '대기'인데 노드만 오류(E6 붓펜 낙하 등)일 때의 할 일 (12/15 QA)
        self.lb_node = QLabel("")
        self.lb_node.setObjectName("nodeErr")
        self.lb_fault = QLabel("")               # 마지막 로봇 오류 (어느 글자 몇 번째 획)
        self.lb_fault.setObjectName("sub")
        self.lb_fault.hide()
        for lb in (self.lb_lock, self.lb_ok, self.lb_hint, self.lb_node, self.lb_fault):
            lb.setWordWrap(True)
            sv.addWidget(lb)
        sv.addStretch(1)
        top.addWidget(steps, 1)

        al = QGroupBox("두산 로봇 상태와 알람 (최근 것이 위)")
        av = QVBoxLayout(al)
        srow = QHBoxLayout()
        srow.setSpacing(8)
        for key, title in (("state", "상태"), ("mode", "모드"), ("read", "읽은 시각")):
            k = QLabel(title)
            k.setProperty("class", "k")
            srow.addWidget(k)
            srow.addWidget(self.lb[key])
            srow.addSpacing(14)
        srow.addStretch(1)
        av.addLayout(srow)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["시각", "수준", "코드", "내용"])
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        h = self.table.horizontalHeader()
        h.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        for i in range(3):
            h.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        h.setStretchLastSection(True)
        self.table.setMinimumHeight(76)
        av.addWidget(self.table)
        top.addWidget(al, 1)

    # ───────── 로봇에서 온 것 ─────────
    def on_robot(self, d):
        if self.state != d.get("state"):
            self._alarm_key = None
        self.state, self.mode = d.get("state"), d.get("mode")
        self.at = time.monotonic()
        self.refresh()

    def on_authority(self, state):
        self.authority = state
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
        msg, code = str(a.get("msg") or ""), a.get("code")
        if code in event_log.QUIET_ALARMS:
            show = "로봇에 연결할 때마다 나오는 알림 (지금까지 동작에 영향 없었음)"
        else:                                         # 아는 알람은 쉬운 말을 앞에, 원문을 뒤에
            show = " — ".join(x for x in (event_log.ALARMS.get(code), msg) if x)
        for i, val in enumerate([when, f"{lv} · {grp}" if grp else lv, str(code), show]):
            it = QTableWidgetItem(val)
            it.setToolTip(f"{show}\n원문: {msg}" if msg else show)
            if i == 1:
                it.setForeground(QColor(color))
            self.table.setItem(0, i, it)
        while self.table.rowCount() > 30:
            self.table.removeRow(self.table.rowCount() - 1)
        if a.get("level", 0) >= 2 and not a.get("last") and a.get("code") not in event_log.QUIET_ALARMS:
            self.win.add_log("info", "info", event_log.alarm_text(a.get("code"), a.get("msg") or "설명 없음")[:120])
        self.win.refresh()

    def on_control_done(self, ok, msg):
        name = self.busy or "복구"
        self.busy = None
        self.win.add_log("info", "ok" if ok else "fail", f"{name}: {msg}")
        self.win.link.poll_robot()
        self.refresh()

    # ───────── 복구 명령 ─────────
    def control(self, key):
        label, codes = config.CONTROL[key]
        code = codes.get(self.state)
        if code is None or self.busy:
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

    def say_lock(self, t):
        self.lb_lock.setText(t)
        self.lb_lock.show()

    def unlock(self):
        api = getattr(self.win, "api", None)
        if api is None:
            return
        try:
            lk = api.lock()
        except Exception as e:
            self.say_lock(f"서버에 연결할 수 없음: {e}")
            return
        if not lk.get("locked"):
            self.say_lock("관람객 화면은 잠겨 있지 않습니다")
            return
        why = self.unlock_blocker()
        if why:
            self.say_lock(f"아직 못 풉니다: {why}")
            self.win.add_log("info", "fail", f"관람객 화면 잠금 풀기 안 함 — {why}")
            return
        reason = REASON_KO.get(lk.get("reason"), lk.get("reason") or "?")
        try:
            api.release_lock()
            self.win.add_log("info", "ok", f"관람객 화면 잠금 풀기 ({reason})")
            self.say_lock(f"잠금을 풀었습니다 (사유: {reason}, 잠긴 시각 {lk.get('since', '')})")
        except Exception as e:
            self.say_lock(f"풀지 못함: {e}")

    # ───────── 표시 ─────────
    def state_text(self):
        if self.state is None:
            return ("모름 (드라이버 꺼짐?)" if self.win.link.dsr_ready() is False else "-"), "#757575"
        return config.DSR_STATE.get(self.state, (f"상태 {self.state}", "#555"))

    def stale(self):
        """두산 상태를 읽다가 끊겼는지"""
        return bool(self.at) and time.monotonic() - self.at > 3 * config.DSR_POLL_S + 1

    def refresh(self):
        text, color = self.state_text()
        stale = self.stale()
        if stale:
            text, color = text + " — 응답 없음", "#757575"
        self.lb["state"].setText(text)
        self.lb["state"].setStyleSheet(f"color:{color}; font-weight:700")
        self.lb["mode"].setText(config.DSR_MODE.get(self.mode, "-") if self.mode is not None else "-")
        self.lb["read"].setText(time.strftime("%H:%M:%S") if self.at and not stale else "-")
        calibrating = self.win.calib.running() if hasattr(self.win, "calib") else False
        for key, (_label, codes) in config.CONTROL.items():
            self.btn[key].setEnabled(self.state in codes and not self.busy and not calibrating)
        text, color = config.AUTHORITY.get(self.authority, (str(self.authority), "#555"))
        self.lb["auth"].setText(text)
        self.lb["auth"].setStyleSheet(f"color:{color}; font-weight:700")
        free = self.win.btns["home"].isEnabled()
        self.btn_auth["authority_take"].setEnabled(free and self.authority not in (None, "pc"))
        self.btn_auth["authority_give"].setEnabled(free and self.authority == "pc" and self.win.robot_state == "idle")
        self.btn_reconnect.setEnabled(self.win.robot_state == "error" and self.win.btns["home"].isEnabled())
        hint, node = self.hint(), self.node_problem()
        for lb, t in ((self.lb_hint, hint), (self.lb_node, node)):
            lb.setText(t)
            lb.setVisible(bool(t))
        self.lb_ok.setVisible(not hint and not node and self.lb_fault.isHidden())
        lk = self.unlock_blocker()
        self.btn_unlock.setToolTip(lk or "로봇 통신 끊김·오류로 잠긴 관람객 화면을 다시 쓸 수 있게 (웹 관리자 '관람객 화면으로'와 같음)")

    def hint(self):
        """두산 로봇 상태에 맞는 할 일 (없으면 '')"""
        hint = ""
        if self.state == 6:
            hint = "비상정지 상태입니다. 주변을 확인하고 눌린 비상정지 버튼을 직접 푸세요 (앱으로는 풀지 않습니다). 펜던트에 안내가 뜨면 따르고, '안전 꺼짐'으로 바뀌면 '서보 켜기'를 누르세요."
        elif self.state == 8:
            hint = "복구 모드입니다. 팔이 안전 구역이나 관절 한계 밖이면 펜던트로 안쪽으로 옮긴 뒤 '복구 모드 끝내기'를 누르세요."
        elif self.state in (9, 10):
            hint = f"원인을 확인한 뒤 '{'보호정지 해제' if self.state == 9 else '서보 켜기'}'를 누르면 복구 모드로 바뀝니다. 그다음 '복구 모드 끝내기'를 누르세요."
        elif self.state == 5:
            hint = "보호정지입니다. 원인을 확인한 뒤 '보호정지 해제'를 누르세요."
        elif self.state == 3:
            hint = "안전 꺼짐(서보 꺼짐)입니다. 주변을 확인한 뒤 '서보 켜기'를 누르세요."
        elif self.state == 4:
            hint = "직접 교시 모드입니다. 펜던트에서 끝내세요."
        elif self.busy:
            hint = f"{self.busy} 결과를 기다리는 중…"
        return hint

    PEN_TODO = "붓펜을 거치대에 꽂고 '펜 들기'로 다시 집으면 낙하 신호가 멈춥니다."

    def error_todo(self):
        """로봇 노드 오류에서 벗어나는 방법 한 문장"""
        todo = event_log.explain(error_code((self.win.node_detail or {}).get("error") or ""))[1]
        return (todo.replace("관리자 운영 화면: ", "")      # 이 화면 안이므로
                or "붓이 종이에 닿아 있으면 ③ 위로 올리기, 그다음 ④ 홈 이동을 누르면 '준비됨'으로 돌아옵니다.")

    def node_problem(self):
        """로봇 노드 쪽 문제와 할 일 한 문장 (없으면 '')"""
        w = self.win
        out = []
        if w.robot_state == "error":
            # 오류 문구 자체는 '마지막 로봇 오류' 줄과 위 로봇 칸에 있으므로 여기서는 할 일만 (같은 문장 반복 줄임)
            err = "" if not self.lb_fault.isHidden() else f" ({(w.node_detail or {}).get('error') or '이유 모름'})"
            out.append(f"로봇 노드 오류{err} → " + self.error_todo())
        if w.pen_drop_active():
            out.append("붓펜 낙하 신호가 계속 옵니다 → " + self.PEN_TODO)
        return "  ".join(out)

    def unlock_blocker(self):
        """관람객 화면 잠금을 풀면 곧바로 다시 잠길 상황이면 그 이유 (12/15 QA: 풀자마자 다른 사유로 다시 잠겼음)"""
        w = self.win                           # 웹 app.js returnBlockers와 같은 조건 (12/17)
        if not w.sim and not w.server_ports()[1]:
            return "로봇 통신(웹 서버 게이트웨이)이 끊겨 있어 풀어도 바로 다시 잠깁니다. 먼저 전체 프로그램이 켜져 있는지 확인하세요."
        if not w.status_at or time.monotonic() - w.status_at > config.STATUS_STALE_S:
            return "로봇 노드에서 상태가 오지 않아 풀어도 바로 다시 잠깁니다. 먼저 로봇 노드가 켜져 있는지 확인하세요."
        if w.robot_state == "error":
            return "로봇 노드가 아직 오류 상태라 풀어도 바로 다시 잠깁니다. 먼저 ④ 홈 이동으로 '준비됨'을 만드세요."
        if w.pen_drop_active():
            return "붓펜 낙하 신호가 아직 와서 풀어도 바로 다시 잠깁니다. 먼저 '펜 들기'로 붓펜을 다시 집게 하세요."
        if w.robot_state in ("busy", "writing"):
            return "로봇이 동작 중입니다. 끝난 뒤 푸세요."
        return ""


class DiagPanel(QWidget):
    """연결 점검: 무엇이 살아 있는지 한눈에 (2초마다 다시 봄)"""
    ROWS = [("link", "이 창의 연결 방식"), ("web", "웹 서버 (localhost:8000)"), ("rosbridge", "로봇 게이트웨이 (웹 서버 안)"),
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
        v.addWidget(box)
        self.lb["link"].setText(win.link.name)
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
    def gateway_ok(port=8000):
        """웹 서버 게이트웨이가 로봇 쪽에 붙어 있는지 (/api/health robot_link, 12/18 rosbridge 대신)"""
        import json
        import urllib.request
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=0.3) as r:
                return json.loads(r.read().decode()).get("robot_link") == "connected"
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def port_open(port):
        with socket.socket() as s:
            s.settimeout(0.15)
            return s.connect_ex(("127.0.0.1", port)) == 0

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
        self.set("rosbridge", rb, "연결" if rb else "끊김 — 관람객 화면이 로봇과 통신 못 함 (웹 서버·ROS 환경 확인)")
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
