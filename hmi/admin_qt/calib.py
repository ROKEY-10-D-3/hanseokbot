"""calib.py — PyQt 관리자 창의 '작업면 보정' 패널 (ros2_ws/tools/calibrate.py를 버튼으로)

보여 주는 것: calibrate.py show (현재 보정값·측정 시각·다시 잴 조건). 로봇 안 움직임.
버튼 두 개 (로봇이 움직임):
  - 높이 확인    = calibrate.py check : 기준점 5곳을 종이 위 2 mm로 지나감. 점마다 '계속 ▶'을 눌러 넘김 (저장 없음)
  - 가운데 높이  = calibrate.py workspace --heights 1 : 홈 → 종이 가운데를 손끝으로 대서 높이를 다시 잼
안전
  - 보정은 workspace.json **임시 복사본**(--file)에 저장되게 돌린다. 끝나면 이전 → 새 값을 보여 주고
    '저장'을 누를 때만 실제 파일에 반영(이전 파일은 config/history/에). 정지·실패·취소면 실제 파일은 처음 그대로.
  - 관람객 작업 중(writing)·관리자 동작 중(busy)·앞 명령 대기 중·시뮬레이션 모드에서는 버튼을 끈다.
  - workspace가 한 번도 측정되지 않았으면(기준점·5점) 버튼을 끄고 터미널 안내 (사람 손으로 잡는 단계라서).
  - 보정이 도는 동안 창의 다른 조작 버튼은 꺼진다. 정지는 보정 프로세스를 바로 끝내고(SIGKILL: 끝날 때
    홈으로 가는 정리 동작도 하지 않게) 드라이버 정지 서비스를 부른다.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from PyQt5.QtCore import QProcess, QProcessEnvironment, QTimer
import re

from PyQt5.QtWidgets import (QButtonGroup, QDialog, QDoubleSpinBox, QGroupBox, QHBoxLayout, QInputDialog, QLabel,
                             QMessageBox, QPlainTextEdit, QPushButton, QRadioButton, QSpinBox, QVBoxLayout)

DIALOG_W = 620          # 확인·입력 창 가로 (12/18 사용자: 너무 좁음)
BIG = "font-size: 16px;"


class LineDialog(QDialog):
    """붓펜 점검: 먹이 처음 묻은 줄 고르기 (12/18). 결과 answer = 'N' / '-N'(오른쪽부터) / 'none' / 'all' / ''(취소)"""

    def __init__(self, parent, title, n):
        super().__init__(parent)
        self.setWindowTitle("먹이 처음 묻은 줄")
        self.setMinimumWidth(DIALOG_W)
        self.answer = ""
        v = QVBoxLayout(self)
        head = QLabel(f"<b>{title} ({'맨 위' if title.startswith('1') else '둘째'} 줄)</b><br>종이의 짧은 선 {n}개 중 먹이 <b>처음</b> 보이는 선을 골라 주세요."
                      "<br>왼쪽이 얕고 오른쪽으로 갈수록 깊습니다.")
        head.setWordWrap(True)
        head.setStyleSheet(BIG)
        v.addWidget(head)
        row = QHBoxLayout()
        self.r_left, self.r_right = QRadioButton("왼쪽부터"), QRadioButton("오른쪽부터")
        self.r_left.setChecked(True)
        grp = QButtonGroup(self)
        for r in (self.r_left, self.r_right):
            r.setStyleSheet(BIG)
            grp.addButton(r)
            row.addWidget(r)
        self.num = QSpinBox()
        self.num.setRange(1, max(1, n))
        self.num.setSuffix(" 번째")
        self.num.setStyleSheet("font-size: 20px; min-width: 120px; min-height: 36px;")
        row.addWidget(self.num)
        ok = QPushButton("이 줄로")
        ok.setStyleSheet(BIG + "min-height: 36px; font-weight: 700;")
        ok.clicked.connect(lambda: self.done_with(str(self.num.value() * (1 if self.r_left.isChecked() else -1))))
        row.addWidget(ok)
        v.addLayout(row)
        row2 = QHBoxLayout()
        for text, ans in (("하나도 안 묻음", "none"), ("처음부터 다 묻음", "all"), ("모르겠음", "skip")):
            b = QPushButton(text)
            b.setStyleSheet(BIG + "min-height: 36px;")
            b.clicked.connect(lambda _=False, a=ans: self.done_with(a))
            row2.addWidget(b)
        v.addLayout(row2)
        tip = QLabel("하나도 안 묻음 → 다음 줄에 더 깊게 / 처음부터 다 묻음 → 다음 줄에 더 얕게 한 번 더 긋습니다.  "
                     "모르겠음 → 0점을 바꾸지 않고 끝냅니다.")
        tip.setWordWrap(True)
        tip.setStyleSheet("color: #666; font-size: 13px;")
        v.addWidget(tip)

    def done_with(self, ans):
        self.answer = ans
        self.accept()


class WidthDialog(QDialog):
    """굵기 줄을 자로 잰 값 [mm]. 결과 answer = '1.6' / ''(모름)"""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("굵기 줄")
        self.setMinimumWidth(DIALOG_W)
        self.answer = ""
        v = QVBoxLayout(self)
        head = QLabel("<b>2 mm로 예상한 가로선</b>의 가운데 굵기를 자로 재서 넣어 주세요.<br>"
                      "가늘면 0점을 더 깊게, 굵으면 더 얕게 조금 고칩니다 (한 번에 0.5 mm까지).")
        head.setWordWrap(True)
        head.setStyleSheet(BIG)
        v.addWidget(head)
        row = QHBoxLayout()
        self.num = QDoubleSpinBox()
        self.num.setRange(0.1, 6.0)
        self.num.setSingleStep(0.1)
        self.num.setDecimals(1)
        self.num.setValue(2.0)
        self.num.setSuffix(" mm")
        self.num.setStyleSheet("font-size: 20px; min-width: 140px; min-height: 36px;")
        row.addWidget(self.num)
        for text, ans in (("이 굵기로", None), ("안 잼 (0점만 저장)", "")):
            b = QPushButton(text)
            b.setStyleSheet(BIG + "min-height: 36px;" + ("font-weight: 700;" if ans is None else ""))
            b.clicked.connect(lambda _=False, a=ans: self.done_with(f"{self.num.value():.1f}" if a is None else a))
            row.addWidget(b)
        v.addLayout(row)

    def done_with(self, ans):
        self.answer = ans
        self.accept()

HERE = Path(__file__).resolve().parent
ROS2_WS = Path(os.environ.get("HANSEOKBOT_ROS2_WS", HERE.parents[1] / "ros2_ws"))
CALIB = ROS2_WS / "tools" / "calibrate.py"
WS_JSON = ROS2_WS / "config" / "workspace.json"

JOBS = {
    "check": {
        "args": ["check"], "label": "높이 확인 (2 mm 위)",
        "confirm": ("높이 확인", "로봇이 홈으로 간 뒤 기준점 5곳을 종이 위 2 mm까지 내려가 지나갑니다.\n"
                    "붓펜을 쥐고 있지 않은지 확인하세요. 점마다 간격을 보고 '계속 ▶'을 누르세요.", "시작"),
    },
    "heights": {
        "args": ["workspace", "--heights", "1"], "label": "가운데 높이 다시 재기",
        "confirm": ("가운데 높이 다시 재기", "로봇이 홈으로 간 뒤 종이 가운데를 그리퍼 손끝으로 대서 높이를 잽니다.\n"
                    "붓펜을 빼고 그리퍼를 완전히 닫아 두세요. 종이 위에 다른 물건이 없어야 합니다.\n"
                    "끝나면 새 값을 저장할지 물어봅니다 (저장 전에는 지금 보정값이 그대로).", "시작"),
    },
    "pen_check": {
        "args": ["pen_check"], "label": "붓펜 교체 점검 (0점·굵기)",
        "confirm": ("붓펜 교체 점검", "새 붓펜으로 바꾼 뒤 한 번 (종이 한 장).\n"
                    "새 종이를 놓으세요. 붓펜을 쥐고 있지 않으면 거치대에서 집고, 끝나면 다시 꽂습니다\n"
                    "(이미 쥐고 있었으면 쥔 채로 끝남).\n"
                    "① 맨 위 줄: 0.1 mm씩 깊어지는 짧은 세로선 → 먹이 처음 묻은 선을 단추로 고름\n"
                    "   (왼쪽/오른쪽부터 N번째 · 하나도 안 묻음 · 처음부터 다 묻음 → 한 줄 더)\n"
                    "② 다음 줄: 2 mm 굵기로 예상되는 가로선 하나 → 자로 잰 굵기를 넣으면 0점을 조금 고침\n"
                    "끝나면 바뀐 0점을 보여 주고 저장할지 묻습니다 (저장 전에는 지금 값 그대로).", "시작"),
    },
}


def pen_zero_text(old: dict, new: dict) -> str:
    o, n = (old.get("pen_zero") or {}), (new.get("pen_zero") or {})
    return (f"붓펜 0점: {o.get('offset_mm', '?')} → {n.get('offset_mm', '?')} mm\n"
            f"가장 깊은 누름(평면 기준): {o.get('max_press_mm', '?')} → {n.get('max_press_mm', '?')} mm\n"
            f"측정 시각: {o.get('measured', '?')} → {n.get('measured', '?')}")


def load_ws(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def summary(ws: dict) -> dict:
    """비교용 핵심 값: 가운데 높이, 평면 RMS·기울기, 측정 시각"""
    w = ws.get("workspace") or {}
    pl = w.get("plane") or {}
    c = ((w.get("points") or {}).get("C") or {}).get("xyz") or [None, None, None]
    a, b = pl.get("a"), pl.get("b")
    tilt = None if a is None or b is None else round(float((a * a + b * b) ** 0.5) * 57.2958, 3)
    return {"center_z": c[2], "rms": pl.get("rms_mm"), "tilt_deg": tilt, "measured": w.get("heights_measured"),
            "version": ws.get("version")}


def compare_text(old: dict, new: dict) -> str:
    o, n = summary(old), summary(new)
    lines = []
    if o["center_z"] is not None and n["center_z"] is not None:
        lines.append(f"가운데 높이: {o['center_z']:.3f} → {n['center_z']:.3f} mm ({n['center_z'] - o['center_z']:+.3f})")
    if o["tilt_deg"] is not None and n["tilt_deg"] is not None:
        lines.append(f"기울기: {o['tilt_deg']:.3f}° → {n['tilt_deg']:.3f}°")
    lines.append(f"측정 시각: {o['measured']} → {n['measured']}")
    return "\n".join(lines)


def accept(real: Path, new_file: Path) -> Path:
    """새 값을 실제 파일로. 이전 파일은 history/에 (workspace_lib.save와 같은 이름 규칙)"""
    old = load_ws(real)
    hist = real.parent / "history"
    hist.mkdir(parents=True, exist_ok=True)
    stamp = (old.get("updated") or "unknown").replace(":", "")
    keep = hist / f"workspace_v{old.get('version', 0)}_{stamp}.json"
    if real.exists():
        shutil.copy(real, keep)
    shutil.copy(new_file, real)
    return keep


class CalibPanel(QGroupBox):
    def __init__(self, win, sim=False, python=None):
        super().__init__("작업면 보정 (종이 높이)")
        self.win, self.sim = win, sim
        self.python = python or sys.executable
        self.proc = None
        self.job = None
        self.tmpdir = None
        self.waiting = False
        self.buf = ""

        v = QVBoxLayout(self)
        self.lb_status = QLabel("")
        self.lb_status.setObjectName("calibStatus")
        self.lb_status.setWordWrap(True)
        v.addWidget(self.lb_status)
        row = QHBoxLayout()
        self.btns = {}
        for key, j in JOBS.items():
            b = QPushButton(j["label"])
            b.clicked.connect(lambda _=False, key=key: self.start(key))
            row.addWidget(b)
            self.btns[key] = b
        self.btn_next = QPushButton("계속 ▶")
        self.btn_next.setObjectName("calibNext")
        self.btn_next.clicked.connect(self.next)
        row.addWidget(self.btn_next)
        v.addLayout(row)
        self.lb_why = QLabel("")
        self.lb_why.setProperty("class", "k")
        self.lb_why.setWordWrap(True)
        v.addWidget(self.lb_why)
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setMaximumBlockCount(300)
        self.out.setFixedHeight(84)
        self.out.hide()                 # 보정이 돌 때만 보임
        self.out.setObjectName("calibOut")
        v.addWidget(self.out)
        self.load_status()
        self.refresh()

    # ───────── 상태 ─────────
    HOLD_WAIT_MS = 1500     # 주문을 막은 뒤 시작까지: 막기 직전에 들어간 주문이 '쓰는 중'으로 보일 시간
    starting = False
    asking = False                  # 숫자 입력 창을 띄운 중 (같은 프롬프트로 두 번 띄우지 않게)

    def running(self):
        return self.starting or self.proc is not None and self.proc.state() != QProcess.NotRunning

    def load_status(self):
        """workspace.json에서 핵심 값만 요약 (로봇 안 움직임)"""
        ws = load_ws(WS_JSON)
        w = ws.get("workspace") or {}
        if not w.get("points"):
            self.lb_status.setText("작업면 보정값 없음 (calibrate.py anchor → workspace)")
            return
        sm = summary(ws)
        parts = [f"보정 v{sm['version']}", f"높이 측정 {sm['measured']}"]
        if sm["center_z"] is not None:
            parts.append(f"가운데 z {sm['center_z']:.3f} mm")
        if sm["tilt_deg"] is not None:
            parts.append(f"기울기 {sm['tilt_deg']:.2f}°")
        if sm["rms"] is not None:
            parts.append(f"평면 오차 {sm['rms']:.3f} mm")
        if w.get("margin_mm") is not None:
            parts.append(f"여백 {w['margin_mm']:g} mm")
        line2 = ""
        pz = ws.get("pen_zero") or {}
        if pz:
            line2 = f"붓펜 0점 {pz.get('offset_mm', pz.get('value', '?'))} mm" + (" — 높이를 다시 쟀으니 zero도 다시 재세요" if pz.get("stale") else "")
        self.lb_status.setText(" · ".join(parts) + ("\n" + line2 if line2 else ""))

    def blocked(self):
        """버튼을 끄는 이유 (없으면 None)"""
        if self.sim:
            return "시뮬레이션 모드에서는 보정을 실행하지 않습니다 (server.py --admin-qt ros 에서)"
        if not CALIB.exists():
            return f"보정 도구가 없습니다: {CALIB}"
        if not (load_ws(WS_JSON).get("workspace") or {}).get("points"):
            return "작업면을 한 번도 재지 않았습니다 → 터미널에서 calibrate.py anchor / workspace 먼저 (손으로 잡는 단계)"
        if self.win.busy_robot():
            return "로봇이 다른 일을 하는 중입니다"
        if self.win.pending:
            return "앞 명령의 결과를 기다리는 중입니다"
        return None

    def refresh(self):
        why = None if self.running() else self.blocked()
        for b in self.btns.values():
            b.setEnabled(not self.running() and why is None)
        self.btn_next.setEnabled(self.running() and self.waiting)
        self.lb_why.setText(("보정 중 — 다른 조작 버튼은 꺼집니다. 멈추려면 정지" if self.running() else why) or "")

    # ───────── 실행 ─────────
    def ask(self, title, text, ok, cancel):
        """확인 창 (기본 버튼은 취소 쪽: Enter 실수로 움직이거나 덮어쓰지 않게). 테스트에서 바꿔 끼움"""
        box = QMessageBox(QMessageBox.Warning, title, title, parent=self)
        box.setInformativeText(text)
        box.setStyleSheet(f"QLabel {{ min-width: {DIALOG_W - 120}px; {BIG} }} QPushButton {{ {BIG} min-height: 32px; padding: 0 14px; }}")
        yes = box.addButton(ok, QMessageBox.AcceptRole)
        box.addButton(cancel, QMessageBox.RejectRole)
        box.setDefaultButton(box.buttons()[-1])
        box.exec_()
        return box.clickedButton() is yes

    def start(self, key):
        if self.running() or self.blocked():
            return
        title, text, ok = JOBS[key]["confirm"]
        if not self.ask(title, text, ok, "취소") or self.blocked():
            return
        self.extra = []
        if key == "pen_check":                    # 시작 깊이를 창에서 (12/18: 지금 0점 −1에서 하나도 안 묻음 → 바꿀 수 있게)
            lo = self.ask_start()
            if lo is None:
                return
            self.extra = ["--range", f"{lo:.1f}", f"{min(lo + 2.0, 2.0):.1f}"]
        # 보정은 로봇 노드를 거치지 않아 노드가 '대기'로 보인다 → 먼저 관람객 주문을 막고, 그사이 들어간 주문이 없는지 다시 본다
        if not self.hold(True):
            why = "관람객 주문을 막지 못했습니다 → 관람객 화면의 관리자 버튼으로 연 창에서 하세요"
            self.win.add_log("calib", "fail", f"{JOBS[key]['label']} 시작 안 함 — {why}")
            self.lb_why.setText(why)
            return
        self.starting, self.job = True, key
        self.win.refresh()
        QTimer.singleShot(self.HOLD_WAIT_MS, lambda: self.launch(key))

    def ask_start(self):
        """붓펜 점검 첫 줄 깊이 [mm, 평면 기준, +가 더 누름]. 기본 = 지금 0점 − 1.0. 취소면 None"""
        cur = float(((load_ws(WS_JSON).get("pen_zero") or {}).get("offset_mm")) or 0.0)
        d = QInputDialog(self)
        d.setWindowTitle("첫 줄 깊이")
        d.setInputMode(QInputDialog.DoubleInput)
        d.setDoubleRange(-3.0, 2.0)
        d.setDoubleDecimals(1)
        d.setDoubleValue(round(cur - 1.0, 1))
        d.setLabelText(f"지금 0점 {cur:+.2f} mm.  첫 줄 깊이 [mm] (+가 더 누름). 여기부터 0.1 mm씩 깊게 한 줄을 긋습니다.\n"
                       "지난번에 하나도 안 묻었으면 더 크게 (예: +0.8), 처음부터 다 묻었으면 더 작게.")
        d.setMinimumWidth(DIALOG_W)
        d.setStyleSheet(BIG)
        return round(d.doubleValue(), 1) if d.exec_() else None

    def hold(self, on):
        """관람객 주문 막기·풀기. → 원하는 대로 됐나 (서버가 꺼져 있으면 웹도 주문을 못 보내므로 된 것으로 본다)"""
        try:
            return bool((self.win.api.hold_orders(on) or {}).get("hold")) == on
        except Exception as e:  # noqa: BLE001
            self.win.flog.info("관람객 주문 막기(%s) 못 보냄: %s", on, e)
            return "서버가 꺼져 있음" in str(e)

    def launch(self, key):
        if not self.starting:                     # 기다리는 사이 정지
            return
        self.starting = False
        why = self.blocked()
        if why:
            self.job = None
            self.hold(False)
            self.win.add_log("calib", "fail", f"{JOBS[key]['label']} 시작 안 함 — {why}")
            self.win.refresh()
            return
        self.tmpdir = Path(tempfile.mkdtemp(prefix="hanseokbot_calib_"))
        shutil.copy(WS_JSON, self.tmpdir / "workspace.json")
        self.job, self.waiting, self.buf = key, False, ""
        self.out.clear()
        self.out.show()
        p = QProcess(self)
        p.setProcessChannelMode(QProcess.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        p.setProcessEnvironment(env)
        p.setWorkingDirectory(str(ROS2_WS.parent))
        p.readyReadStandardOutput.connect(self.on_output)
        p.finished.connect(self.on_finished)
        self.proc = p
        # 창이 비정상으로 죽으면 보정도 같이 끝나게 (안 그러면 보정이 혼자 남아 로봇을 움직인다, 12/17)
        p.start("setpriv", ["--pdeathsig", "KILL", self.python, "-u", str(CALIB), *JOBS[key]["args"], *getattr(self, "extra", []), "--file", str(self.tmpdir / "workspace.json")])
        self.win.add_log("calib", "sent", f"{JOBS[key]['label']} 시작")
        self.win.refresh()

    def on_output(self):
        s = bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        self.buf += s
        self.out.moveCursor(self.out.textCursor().End)
        self.out.insertPlainText(s)
        self.out.ensureCursorVisible()
        tail = self.buf.rstrip(" ")
        self.waiting = tail.endswith("Enter:") and not s.endswith("\n")     # input() 프롬프트에서 기다리는 중
        # 숫자를 묻는 프롬프트 (pen_check). 빈 읽기에서 같은 질문을 또 띄우지 않게: 새 출력이 프롬프트로 끝날 때만
        if s.strip() and tail.endswith("값 입력:") and not s.endswith("\n") and not self.asking:
            self.asking = True
            QTimer.singleShot(0, lambda q=tail.splitlines()[-1]: self.ask_value(q))
        self.refresh()

    def ask_value(self, prompt):
        """보정 도구가 숫자를 물을 때 (붓펜 교체 점검). 빈칸·취소 = 입력 안 함"""
        self.asking = False
        if not self.running():
            return
        m = re.search(r"\(1~(\d+)\)", prompt)
        if "번호" in prompt and m:
            val = self.line_answer(prompt.split(" 먹이")[0], int(m.group(1)))
        elif "굵기" in prompt:
            val = self.width_answer()
        else:
            text, ok = QInputDialog.getText(self, "값 입력", prompt.replace(" 값 입력:", "").strip())
            val = text.strip() if ok else ""
        if not self.running():
            return
        self.proc.write((val + "\n").encode())
        self.buf += val + "\n"                 # 답도 기록에 (다음 질문이 같은 줄에 붙어 앞 질문으로 읽히지 않게)
        self.out.insertPlainText(val + "\n")

    def line_answer(self, title, n):
        """줄 고르기 창 → 'N' / '-N' / 'none' / 'all' / ''. 테스트에서 바꿔 끼움"""
        d = LineDialog(self, title, n)
        d.exec_()
        return d.answer

    def width_answer(self):
        d = WidthDialog(self)
        d.exec_()
        return d.answer

    def next(self):
        if self.running() and self.waiting:
            self.proc.write(b"\n")
            self.buf += "\n"
            self.waiting = False
            self.out.insertPlainText("\n")
            self.refresh()

    def abort(self):
        """정지 버튼: 보정 프로세스를 바로 끝냄 (드라이버 정지 서비스는 창이 따로 부름). 실제 보정 파일은 그대로."""
        if self.starting:
            self.starting, self.job = False, None
            self.hold(False)
            self.win.add_log("calib", "fail", "정지로 보정 시작 안 함")
        elif self.running():
            self.proc.kill()
            msg = "정지로 보정 중단 — 보정값은 바뀌지 않음"
            if self.job in ("pen_check",):
                msg += ". 붓펜이 그리퍼에 남았을 수 있음 → 운영 화면에서 확인하고 '펜 꽂기' 또는 손으로 꽂은 뒤 홈 이동"
            self.win.add_log("calib", "fail", msg)

    def on_finished(self, code, _status):
        self.hold(False)
        key, tmp = self.job, (self.tmpdir / "workspace.json") if self.tmpdir else None
        self.waiting = False
        try:
            if key == "heights" and code == 0 and tmp and tmp.exists() and tmp.read_bytes() != WS_JSON.read_bytes():
                old, new = load_ws(WS_JSON), load_ws(tmp)
                if self.ask("새로 잰 값으로 바꿀까요?",
                            compare_text(old, new) + "\n\n저장하면 붓펜 0점(zero)도 다시 재는 것이 좋습니다.",
                            "저장", "저장 안 함"):
                    keep = accept(WS_JSON, tmp)
                    self.win.add_log("calib", "ok", f"새 높이 저장 (이전 값 {keep.name})")
                else:
                    self.win.add_log("calib", "info", "새 높이를 저장하지 않음 — 보정값 그대로")
            elif key == "pen_check" and code == 0 and tmp and tmp.exists() and tmp.read_bytes() != WS_JSON.read_bytes():
                old, new = load_ws(WS_JSON), load_ws(tmp)
                if self.ask("새 0점으로 바꿀까요?", pen_zero_text(old, new), "저장", "저장 안 함"):
                    keep = accept(WS_JSON, tmp)
                    self.win.add_log("calib", "ok", f"붓펜 0점 저장 {(new.get('pen_zero') or {}).get('offset_mm')} mm (이전 값 {keep.name})")
                else:
                    self.win.add_log("calib", "info", "붓펜 0점을 저장하지 않음 — 그대로")
            elif code == 0:
                self.win.add_log("calib", "ok", f"{JOBS[key]['label']} 끝")
            elif self.proc and self.proc.exitStatus() == QProcess.NormalExit:
                last = (self.buf.strip().splitlines() or [""])[-1][:200]
                self.win.add_log("calib", "fail", f"{JOBS[key]['label']} 실패 (코드 {code}) — 보정값 그대로. {last}")
        finally:
            if self.tmpdir:
                shutil.rmtree(self.tmpdir, ignore_errors=True)
            self.tmpdir, self.job = None, None
            self.load_status()
            self.win.refresh()
