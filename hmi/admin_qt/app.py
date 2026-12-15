"""app.py — 한석봇 관리자 로봇 조작 창 (PyQt5)

관리자 로봇 조작은 이 앱에만 있다 (웹 관리자 페이지의 같은 기능은 2026-12-15 뺌).
  버튼 → /admin_cmd {"id","cmd"} 발행 → 로봇 노드가 같은 id로 /admin_result {"ok","msg"}
  정지 → 두산 드라이버 /dsr01/dsr_controller2/motion/move_stop(stop_mode=1) 직접 호출 + /admin_cmd 'stop'
막는 조건 (로봇 노드도 같은 검사를 해야 한다)
  - admin_cmd를 받을 노드가 없음 → 움직이는 버튼·일시정지·재개 (ROS 직접 통신이라 알 수 있음)
  - 관람객 작업을 쓰는 중(writing)·다른 관리자 동작 중(busy)·앞 명령 결과 대기 중 → 움직이는 버튼
  - 정지는 언제나 누를 수 있다 (Esc 키도 정지)
그리퍼 열기·펜 꽂기·홈은 확인 창을 한 번 더 띄운다. 90초 안에 결과가 없으면 '응답 없음', 그 뒤 온 결과는 '늦은 결과'.
"""
import logging
import logging.handlers
import os
import time
from pathlib import Path

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QFontDatabase, QKeySequence
from PyQt5.QtWidgets import (QAbstractItemView, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                             QLineEdit, QMainWindow, QMessageBox, QPushButton, QScrollArea, QShortcut, QSplitter, QTableWidget,
                             QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from . import config, paper
from .calib import CalibPanel
from .recovery import DiagPanel, RecoveryPanel
from .robot_view import RobotView
from .settings_panel import OptionsPanel
from .faults import FaultTracker, describe
from .api_client import ApiClient
from .dashboard import DashboardPanel
from .content import ContentPanel
from .logs_tab import LogsPanel

HERE = Path(__file__).resolve().parent
FONT_CANDIDATES = [HERE.parent / "static" / "fonts" / "ChosunGs.TTF", HERE.parent / "fonts" / "ChosunGs.TTF",
                   HERE.parent / "static" / "fonts" / "ChosunGs.ttf"]

STATE_TEXT = {"idle": ("대기 (idle)", "#2e7d32"), "writing": ("관람객 작업 쓰는 중", "#1565c0"),
              "busy": ("관리자 동작 중 (busy)", "#ef6c00"), "error": ("오류 (error)", "#c62828")}
TAG = {"sent": ("보냄", "#757575"), "ok": ("완료", "#2e7d32"), "fail": ("실패", "#c62828"),
       "timeout": ("응답 없음", "#ef6c00"), "info": ("알림", "#455a64")}

# 색은 웹 관리자 화면(hmi/static/css/base.css)과 맞춘다: 한지 미색 바탕, 먹색 글자, 단청 청록·붉은색 강조
STYLE = """
QMainWindow, QWidget#root { background: #f3eee3; }
QWidget { font-family: 'Noto Sans CJK KR', 'Noto Sans KR', sans-serif; font-size: 15px; color: #2b2622; }
QLabel { background: transparent; }

/* 머리줄 */
QFrame#header { background: #2b2622; border-radius: 14px; }
QLabel#logo { color: #f5efe0; font-size: 28px; font-weight: 800; font-family: 'Noto Serif CJK KR', serif; }
QLabel#title { color: #fffdf7; font-size: 19px; font-weight: 700; }
QLabel#subtitle { color: #b9ad98; font-size: 12px; }

/* 상태 카드 */
QFrame#cell { background: #fffdf8; border: 1px solid #e6dcc9; border-radius: 12px; }
QLabel.k { color: #8a7f72; font-size: 12px; }
QLabel#val { font-size: 16px; font-weight: 600; }

/* 정지: 작고 또렷하게 (언제나 보임) */
QPushButton#stop { min-height: 58px; font-size: 22px; font-weight: 800; color: white; background: #b8312f;
  border: none; border-radius: 14px; padding: 0 28px; }
QPushButton#stop:hover { background: #c94340; }
QPushButton#stop:pressed { background: #8e2422; }
QLabel#warn { color: #9a3b38; font-size: 12px; }

/* 탭: 알약 모양 */
QTabWidget::pane { border: none; background: transparent; top: 6px; }
QTabBar::tab { background: transparent; color: #7a6f63; border: none; padding: 8px 22px; margin-right: 6px;
  border-radius: 17px; font-weight: 700; font-size: 15px; }
QTabBar::tab:hover:!selected { background: #e9e1d0; color: #2b2622; }
QTabBar::tab:selected { background: #1f7a74; color: white; }

/* 상자(카드) */
QGroupBox { background: #fffdf8; border: 1px solid #e6dcc9; border-radius: 14px; margin-top: 22px;
  padding: 14px 14px 12px 14px; font-weight: 700; }
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 4px; padding: 0 2px 4px 2px;
  color: #1f7a74; font-size: 13px; background: transparent; }

/* 버튼 */
QPushButton { background: #fffdf8; border: 1px solid #ddd2bd; border-radius: 10px; padding: 7px 14px; }
QPushButton:hover:enabled { border-color: #1f7a74; color: #1f7a74; }
QPushButton:disabled { color: #b8ad9e; background: #f1ebdf; border-color: #ebe3d4; }
QPushButton:checked { background: #1f7a74; color: white; border-color: #1f7a74; }
QPushButton.rc { min-height: 50px; font-size: 16px; font-weight: 600; border-radius: 12px; }
QPushButton.rc:hover:enabled { background: #f0f7f6; border: 2px solid #1f7a74; color: #1f7a74; }
QPushButton.rc:pressed { background: #d7ebe9; }
QPushButton.rc[pending="true"] { background: #fbe9cf; border: 2px solid #b5772b; color: #8a5414; }
QPushButton[kind="primary"]:enabled { background: #1f7a74; color: white; border: none; }
QPushButton[kind="primary"]:enabled:hover { background: #26918a; color: white; }
QLabel#pending { color: #a86a1e; font-weight: 600; }

QLineEdit { background: white; border: 1px solid #ddd2bd; border-radius: 10px; padding: 8px 12px; font-size: 16px; }
QLineEdit:focus { border: 2px solid #1f7a74; }

/* 표 */
QTableWidget { background: #fffdf8; alternate-background-color: #faf6ee; border: 1px solid #e6dcc9;
  border-radius: 12px; gridline-color: transparent; selection-background-color: transparent; }
QHeaderView::section { background: #fffdf8; color: #8a7f72; border: none; border-bottom: 1px solid #ece4d4;
  padding: 7px 8px; font-weight: 600; font-size: 12px; }
QGroupBox QTableWidget { border: none; border-radius: 0; }
QTableWidget#cmdLog { font-size: 14px; border-top-left-radius: 0; border-top-right-radius: 0; }
QFrame#logHead { background: #2b2622; border-top-left-radius: 12px; border-top-right-radius: 12px; }
QFrame#logHead QLabel { color: #f5efe0; font-weight: 700; }
QFrame#logHead QPushButton { background: transparent; color: #f5efe0; border: 1px solid #5c5248; border-radius: 8px;
  padding: 3px 12px; font-size: 13px; }
QFrame#logHead QPushButton:hover:enabled { border-color: #f5efe0; color: white; }
QFrame#logHead QPushButton:checked { background: #b5772b; border: none; }
QSplitter::handle:vertical { background: #e6dcc9; height: 6px; }
QSplitter::handle:vertical:hover { background: #1f7a74; }
QLabel#nodeErr { color: #c62828; font-weight: 700; background: #fbe9e7; border: 1px solid #e8b4b0;
  border-radius: 10px; padding: 8px 12px; }
QLabel#light { color: #b9ad98; font-size: 12px; padding: 0 4px; }
QPushButton#modeBtn { background: transparent; color: #d8ccb6; border: 1px solid #5c5248; border-radius: 14px; padding: 5px 14px; }
QPushButton#modeBtn[dev="true"] { background: #b5772b; color: white; border: none; }
QStatusBar { background: #2b2622; color: #f5efe0; }

/* 보정 패널 */
QLabel#calibStatus { color: #5c5248; font-size: 13px; background: #f7f2e7; border-radius: 10px; padding: 8px 10px; }
QPlainTextEdit#calibOut { background: #2b2622; color: #efe7d6; border-radius: 10px; font-family: 'Noto Sans Mono CJK KR', monospace;
  font-size: 12px; padding: 6px; }
QPushButton#calibNext:enabled { background: #1f7a74; color: white; border: none; font-weight: 700; }
"""


def setup_file_log():
    """명령·결과를 파일에도 남긴다 (화면을 껐다 켜도 무슨 일이 있었는지 볼 수 있게)"""
    d = Path(os.environ.get("HANSEOKBOT_LOG_DIR", Path.home() / ".hanseokbot"))
    d.mkdir(parents=True, exist_ok=True)
    log = logging.getLogger("admin_qt")
    log.setLevel(logging.INFO)
    if not log.handlers:
        h = logging.handlers.RotatingFileHandler(d / "admin_qt.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(h)
    return log, d / "admin_qt.log"


LOGO = HERE.parent / "static" / "img" / "hanseokbot_logo.jpg"


def logo_pixmap(size):
    """머리줄 왼쪽 한석봇 얼굴: 둥근 모서리 + 금색 테두리 (웹 .logo-img와 같은 모양)"""
    from PyQt5.QtCore import QRectF
    from PyQt5.QtGui import QPainter, QPainterPath, QPen, QPixmap
    src = QPixmap(str(LOGO))
    if src.isNull():
        return None
    src = src.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    out = QPixmap(size, size)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(1, 1, size - 2, size - 2), size * 0.2, size * 0.2)
    p.setClipPath(path)
    p.drawPixmap(0, 0, src)
    p.setClipping(False)
    p.setPen(QPen(QColor("#d9a441"), 2))
    p.drawPath(path)
    p.end()
    return out


def load_font():
    for f in FONT_CANDIDATES:
        if f.exists():
            fid = QFontDatabase.addApplicationFont(str(f))
            fams = QFontDatabase.applicationFontFamilies(fid)
            if fams:
                return fams[0]
    return "Noto Serif CJK KR"


def confirm(parent, title, text, ok_text):
    box = QMessageBox(QMessageBox.Warning, title, title, parent=parent)
    box.setInformativeText(text)
    ok = box.addButton(ok_text, QMessageBox.AcceptRole)
    box.addButton("취소", QMessageBox.RejectRole)
    box.setDefaultButton(box.buttons()[-1])      # Enter 실수로 움직이지 않게 기본은 취소
    box.exec_()
    return box.clickedButton() is ok


class ScrollTabs(QTabWidget):
    """탭마다 스크롤: 내용이 길어도(진단·복구 등) 창이 화면 밖으로 커지지 않고 탭 안에서 내려 본다.
    indexOf·currentWidget·setCurrentWidget은 스크롤 안쪽 위젯 기준으로 그대로 쓸 수 있다."""

    def addTab(self, w, title):
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setWidget(w)
        sa.inner = w
        return super().addTab(sa, title)

    def indexOf(self, w):
        for i in range(self.count()):
            if self.widget(i) is w or getattr(self.widget(i), "inner", None) is w:
                return i
        return -1

    def currentWidget(self):
        sa = super().currentWidget()
        return getattr(sa, "inner", sa)

    def setCurrentWidget(self, w):
        i = self.indexOf(w)
        if i >= 0:
            self.setCurrentIndex(i)


class AdminWindow(QMainWindow):
    def __init__(self, link, sim=False):
        super().__init__()
        self.link = link
        self.sim = sim
        self.flog, self.flog_path = setup_file_log()
        self.robot_state = "-"
        self.status_at = 0.0          # 마지막 robot_status 수신 시각 (monotonic)
        self.pen_dropped = False
        self.pen_drop_at = 0.0         # 마지막 낙하 신호 수신 (monotonic). 노드는 다시 집을 때까지 1초마다 보냄
        self.node_detail = {}          # 마지막 /robot_detail (오류 문구 표시용)
        self.progress_n = 0
        self.job_strokes = None
        self.job_finished = False
        self.pending = None           # {"id","cmd","t0","timer"}
        self.timed_out = set()        # 응답 없음으로 끝낸 명령 id
        self.stop_waiting = None      # 정지 서비스 응답 대기 타이머
        self.confirm_hook = None      # 테스트용: 복구 확인 창 대신 부를 함수 (None이면 확인 창)
        self.setWindowTitle("한석봇 관리자" + (" [시뮬레이션]" if sim else ""))
        self.setStyleSheet(STYLE)
        self._build()

        link.status.connect(self.on_status)
        link.result.connect(self.on_result)
        link.progress.connect(self.on_progress)
        link.done.connect(self.on_done)
        link.pen.connect(self.on_pen)
        link.stop_done.connect(self.on_stop_done)
        link.robot.connect(self.recovery.on_robot)
        link.alarm.connect(self.recovery.on_alarm)
        link.control_done.connect(self.recovery.on_control_done)
        link.robot.connect(self.robot_view.on_robot)
        link.joints.connect(self.robot_view.on_joints)
        link.detail.connect(self.faults.feed)
        link.detail.connect(self.on_detail)
        self.slow = QTimer(self, interval=10000, timeout=self.refresh_data)   # 대시보드·기록 10초마다
        self.slow.start()
        QTimer.singleShot(300, self.refresh_data)
        self.poll = QTimer(self, interval=int(config.DSR_POLL_S * 1000), timeout=link.poll_robot)
        self.poll.start()
        QTimer.singleShot(0, link.poll_robot)
        self.tick = QTimer(self, interval=500, timeout=self.refresh)
        self.tick.start()
        self.add_log("info", "info", f"시작: {link.name} · 기록 파일 {self.flog_path}")
        self.refresh()

    # ───────── 화면 구성 ─────────
    def _build(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(18, 16, 18, 14)
        outer.setSpacing(12)

        # 머리줄 (웹 관리자 화면의 옆 메뉴 '書 관리자'와 같은 느낌)
        head = QFrame()
        head.setObjectName("header")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(16, 8, 16, 8)
        hl.setSpacing(12)
        logo = QLabel("書")
        logo.setObjectName("logo")
        pix = logo_pixmap(48)
        if pix is not None:            # 웹과 같은 한석봇 얼굴 사진 (없으면 글자 '書')
            logo.setPixmap(pix)
            logo.setObjectName("logoImg")
        hl.addWidget(logo)
        tv = QVBoxLayout()
        tv.setSpacing(0)
        t1 = QLabel("한석봇 관리자" + ("  [시뮬레이션]" if self.sim else ""))
        t1.setObjectName("title")
        t2 = QLabel("통계 · 로봇 · 복구 · 작업면 · 콘텐츠 · 기록 — 웹 관리자 페이지에 들어가면 켜지고, 나가면 닫힙니다")
        t2.setObjectName("subtitle")
        tv.addWidget(t1)
        tv.addWidget(t2)
        hl.addLayout(tv)
        hl.addStretch(1)
        self.lights = {}
        for key, name in (("web", "웹 서버"), ("rosbridge", "rosbridge"), ("node", "로봇 노드"), ("dsr", "두산 드라이버")):
            lb = QLabel(f"● {name}")
            lb.setObjectName("light")
            self.lights[key] = lb
            hl.addWidget(lb)
        self.btn_mode = QPushButton("관리자 모드")
        self.btn_mode.setObjectName("modeBtn")
        self.btn_mode.setToolTip("개발자 모드: 옵션·오프셋 편집, 진단 탭")
        self.btn_mode.clicked.connect(self.toggle_dev)
        hl.addWidget(self.btn_mode)
        outer.addWidget(head)

        # 상태 줄: 항목마다 카드 한 칸 (모든 탭에서 보임)
        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.lb = {}
        for key, title, stretch in [("link", "연결", 1), ("state", "로봇 노드", 2), ("dsr", "두산 로봇", 2),
                                    ("nodes", "명령 받는 노드", 1), ("stopsrv", "정지 서비스", 1), ("job", "관람객 작업", 1)]:
            cell = QFrame()
            cell.setObjectName("cell")
            cv = QVBoxLayout(cell)
            cv.setContentsMargins(14, 8, 14, 10)
            cv.setSpacing(2)
            k = QLabel(title)
            k.setProperty("class", "k")
            v = QLabel("-")
            v.setObjectName("val")
            v.setTextInteractionFlags(Qt.TextSelectableByMouse)
            cv.addWidget(k)
            cv.addWidget(v)
            bar.addWidget(cell, stretch)
            self.lb[key] = v
        self.lb["link"].setText(self.link.name)
        outer.addLayout(bar)

        # 정지: 모든 탭에서 보임
        srow = QHBoxLayout()
        srow.setSpacing(14)
        self.btn_stop = QPushButton("■  정지   Esc")
        self.btn_stop.setObjectName("stop")
        self.btn_stop.clicked.connect(self.stop)
        srow.addWidget(self.btn_stop, 0)
        warn = QLabel("⚠ 소프트웨어 정지예요 (안전 등급 아님).\n사람이 위험하면 펜던트·비상정지 버튼을 누르세요.")
        warn.setObjectName("warn")
        warn.setWordWrap(True)
        srow.addWidget(warn, 1)
        outer.addLayout(srow)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self.stop).setAutoRepeat(False)

        self.tabs = ScrollTabs()
        # 탭 | 명령 기록 사이 경계를 끌어 크기 조절 (작은 화면에서 탭을 넓게)
        self.split = QSplitter(Qt.Vertical)
        self.split.setChildrenCollapsible(False)
        self.split.setHandleWidth(6)
        self.split.addWidget(self.tabs)
        outer.addWidget(self.split, 1)

        # 조작 버튼·안내 줄 (로봇 탭에 배치)
        self.btns = {}
        for cmd in ("home", "lift", "pen_pick", "pen_place", "grip_open", "grip_close", "pause", "resume"):
            b = QPushButton(config.LABEL[cmd])
            b.setProperty("class", "rc")
            b.clicked.connect(lambda _=False, cmd=cmd: self.send(cmd))
            self.btns[cmd] = b
        self.lb_pending = QLabel("")
        self.lb_pending.setObjectName("pending")
        self.lb_pending.setWordWrap(True)
        self.lb_why = QLabel("")
        self.lb_why.setWordWrap(True)
        self.lb_why.setProperty("class", "k")

        api = ApiClient()
        self.api = api
        # ① 대시보드: 통계·그래프 (dashboard.py)
        self.dashboard = DashboardPanel(api, pen_replace_at=config.PEN_REPLACE_AT)
        self.tabs.addTab(self.dashboard, "대시보드")
        # ② 로봇: J1~J6·XYZABC + 조작 (robot_view.py)
        self.robot_view = RobotView(self)
        self.tabs.addTab(self.robot_view, "로봇")
        # ③ 복구 (recovery.py)
        self.recovery = RecoveryPanel(self)
        self.tabs.addTab(self.recovery, "복구")
        # ④ 작업면·설정: 보정(calib.py) + 옵션·오프셋 JSON (settings_panel.py, 개발자 모드)
        cw = QWidget()
        cl = QVBoxLayout(cw)
        self.calib = CalibPanel(self, sim=self.sim)
        cl.addWidget(self.calib)
        self.options = OptionsPanel(self)
        cl.addWidget(self.options)
        # 관리자 모드에서는 옵션·오프셋이 숨겨지므로 어디서 고치는지 알려 준다
        self.lb_opt_hint = QLabel("글씨 옵션(속도·깊이 등)과 붓펜 오프셋은 <b>개발자 모드</b>에서 고칩니다 "
                                  "(위쪽 '관리자 모드' 버튼 → 비밀번호). 잘못 바꾸면 글씨가 망가질 수 있어 숨겨 두었어요.")
        self.lb_opt_hint.setWordWrap(True)
        self.lb_opt_hint.setProperty("role", "hint")
        cl.addWidget(self.lb_opt_hint)
        cl.addStretch(1)
        self.tabs.addTab(cw, "작업면·설정")
        # ⑤ 콘텐츠: 추천 문구·K-스타·예외 글자 (content.py)
        self.content = ContentPanel(api)
        self.tabs.addTab(self.content, "콘텐츠")
        # ⑥ 기록: 작성·오류·로봇 오류(획 단위) (logs_tab.py)
        self.logs = LogsPanel(api, self.flog_path.parent)
        self.tabs.addTab(self.logs, "기록")
        # ⑦ 진단 (개발자): 연결 점검 + A5 배치 미리보기 + 시뮬레이션 흉내
        self.diag = DiagPanel(self)
        prev = QGroupBox("A5 배치 미리보기 (로봇이 쓸 칸 위치)")
        rv = QVBoxLayout(prev)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("미리 볼 글자 (완성형 한글·띄어쓰기만)")
        self.edit.textChanged.connect(self.render_preview)
        rv.addWidget(self.edit)
        self.paper = paper.PaperView()
        self.paper.font_family = load_font()
        self.paper.setMinimumHeight(260)
        rv.addWidget(self.paper, 1)
        self.lb_info = QLabel("")
        self.lb_info.setWordWrap(True)
        rv.addWidget(self.lb_info)
        self.render_preview()
        self.diag.layout().addWidget(prev, 1)
        if self.sim:
            self.diag.layout().addWidget(self._sim_box())
        self.tabs.addTab(self.diag, "진단")
        # 로봇 오류 → '어느 글자 몇 번째 획' (faults.py)
        self.faults = FaultTracker(self.on_fault)
        self.dev = False
        self.set_dev(False)
        self.tabs.currentChanged.connect(self.on_tab)

        # 아래: 명령 기록 (모든 탭에서 보임)
        # 12/15 사용자: 기록이 몇 줄만 보이고 늘릴 수도 없었음(경계선이 안 보이고, 줄이 커서 5줄 남짓, 50줄만 보관)
        # → 머리줄(줄 수·크게/작게/접기·파일 열기) + 한 줄짜리 행(긴 메모는 … 표시, 더블클릭으로 전체) + 경계선 표시
        self.logbox = QWidget()
        lv = QVBoxLayout(self.logbox)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(0)
        head = QFrame()
        head.setObjectName("logHead")
        hh = QHBoxLayout(head)
        hh.setContentsMargins(14, 5, 8, 5)
        hh.setSpacing(6)
        self.lb_logcount = QLabel("명령 기록")
        hh.addWidget(self.lb_logcount)
        hint = QLabel("· 최근 것이 위 · 줄을 두 번 누르면 전체 메모")
        hint.setStyleSheet("color:#b9ad98; font-weight:400; font-size:12px")
        hh.addWidget(hint)
        hh.addStretch(1)
        self.log_btns = {}
        for key, text in (("small", "작게"), ("half", "반반"), ("big", "크게"), ("hide", "접기")):
            b = QPushButton(text)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self.set_log_size(k))
            self.log_btns[key] = b
            hh.addWidget(b)
        self.btn_log_reset = QPushButton("화면 초기화")
        self.btn_log_reset.setToolTip("이전 명령만 숨깁니다. 전체 기록 파일은 유지됩니다.")
        self.btn_log_reset.setCheckable(True)
        self.btn_log_reset.toggled.connect(self.toggle_command_history)
        hh.addWidget(self.btn_log_reset)
        bf = QPushButton("파일 열기")
        bf.setToolTip(f"전체 기록 파일: {self.flog_path}")
        bf.clicked.connect(self.open_log_file)
        hh.addWidget(bf)
        lv.addWidget(head)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["시각", "명령", "상태", "메모"])
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setObjectName("cmdLog")
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideRight)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        h = self.table.horizontalHeader()
        for i in range(3):
            h.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        h.setStretchLastSection(True)
        vh = self.table.verticalHeader()
        vh.setSectionResizeMode(QHeaderView.Fixed)
        vh.setDefaultSectionSize(26)          # 한 줄짜리 행: 같은 높이에 두세 배 더 보임
        self.table.setMinimumHeight(110)
        self.table.cellDoubleClicked.connect(self.show_log_row)
        lv.addWidget(self.table, 1)
        self.split.addWidget(self.logbox)
        self.split.setStretchFactor(0, 3)
        self.split.setStretchFactor(1, 2)
        self.log_size = "half"
        # 작은 화면(1366×768 등)에서는 탭이 200 px 남짓만 남으므로 기록은 작게로 시작
        QTimer.singleShot(0, lambda: self.set_log_size("half" if sum(self.split.sizes()) >= 600 else "small"))

    def set_log_size(self, key):
        """아래 명령 기록 칸 크기: 작게(약 4줄)·반반·크게(탭은 머리만)·접기(머리줄만). 경계선을 끌어도 됨"""
        self.log_size = key
        for k, b in self.log_btns.items():
            b.setChecked(k == key)
        total = sum(self.split.sizes()) or self.split.height()
        head = self.logbox.layout().itemAt(0).widget().sizeHint().height()
        self.table.setVisible(key != "hide")
        want = {"hide": head, "small": head + 140, "half": total // 2, "big": int(total * 0.8)}[key]
        want = min(max(want, head), total - 120)
        self.split.setSizes([total - want, want])

    def show_log_row(self, row, _col=0):
        cells = [self.table.item(row, c).text() if self.table.item(row, c) else "" for c in range(4)]
        box = QMessageBox(self)
        box.setWindowTitle("명령 기록")
        box.setText(f"{cells[0]}  {cells[1]}  [{cells[2]}]")
        box.setInformativeText(cells[3] or "(메모 없음)")
        box.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.exec_()

    def open_log_file(self):
        from PyQt5.QtCore import QUrl
        from PyQt5.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.flog_path)))

    def _sim_box(self):
        box = QGroupBox("시뮬레이션: 로봇 상황 흉내")
        h = QHBoxLayout(box)
        L = self.link
        for text, fn in [("쓰는 중", L.sim_writing), ("오류", L.sim_error), ("붓펜 낙하", L.sim_pen), ("두산 보호정지", L.sim_safe_stop), ("정상화", L.sim_idle)]:
            b = QPushButton(text)
            b.clicked.connect(fn)
            h.addWidget(b)
        silent = QPushButton("결과 안 보냄: 끔")
        silent.setCheckable(True)

        def toggle(on):
            L.silent = on
            silent.setText(f"결과 안 보냄: {'켬' if on else '끔'}")
        silent.toggled.connect(toggle)
        h.addWidget(silent)
        return box

    # ───────── 상태 표시와 버튼 켜기·끄기 ─────────
    def busy_robot(self):
        """로봇이 관람객 글씨를 쓰는 중(writing)이거나 다른 관리자 동작 중(busy)인지 — 이때는 움직이는 명령을 안 보낸다"""
        return self.robot_state in ("writing", "busy")

    def refresh(self):
        """상태 줄과 버튼 켜기·끄기를 지금 상태로 다시 그린다 (타이머로 1초마다, 그리고 상태가 바뀔 때마다 부름).

        버튼 규칙
          - 명령을 받을 노드가 없음(구독 0) → 정지 빼고 전부 끔
          - 일시정지·재개 → 동작 중이고 상세 상태가 있으면 현재 가능한 쪽만 켬
          - 나머지 움직이는 버튼 → 로봇이 writing/busy이거나 앞 명령 결과를 기다리면 끔
          - 정지 버튼은 여기서 끄지 않는다 (언제나 누를 수 있어야 함)
        """
        now = time.monotonic()
        stale = not self.status_at or now - self.status_at > config.STATUS_STALE_S
        text, color = STATE_TEXT.get(self.robot_state, (self.robot_state, "#555"))
        if not self.status_at:
            text, color = "수신 전", "#757575"
        elif stale:
            text += f" — {int(now - self.status_at)}초째 수신 없음"
            color = "#757575"
        if self.pen_dropped and not self.pen_drop_active():
            self.pen_dropped = False
            self.add_log("info", "ok", "붓펜 낙하 신호가 멈췄습니다")
        if self.pen_dropped:
            text += " · 붓펜 낙하!"
            color = "#c62828"
        err = (self.node_detail or {}).get("error") if self.robot_state == "error" else ""
        if err:
            text += f" — {err}"
        self.lb["state"].setText(text)
        self.lb["state"].setToolTip(text)
        self.lb["state"].setStyleSheet(f"color:{color}; font-weight:700")

        n = self.link.listeners()
        self.lb["nodes"].setText("알 수 없음" if n < 0 else (f"{n}개" if n else "없음 (로봇 노드 꺼짐?)"))
        self.lb["nodes"].setStyleSheet("" if n != 0 else "color:#c62828; font-weight:700")
        sr = self.link.stop_ready()
        self.lb["stopsrv"].setText({True: "보임", False: "안 보임!", None: "알 수 없음"}[sr])
        self.lb["stopsrv"].setStyleSheet("color:#c62828; font-weight:700" if sr is False else "")

        why = []
        if n == 0:
            why.append(f"{config.TOPICS['ADMIN_CMD']}를 구독하는 노드가 없습니다 (로봇 노드를 켜세요)")
        if self.busy_robot():
            why.append("로봇 동작 중에는 새 동작을 시작할 수 없습니다")
        if self.pending:
            why.append("앞 명령의 결과를 기다리는 중입니다")
        if self.stop_waiting:
            why.append("정지 서비스 응답을 기다리는 중입니다")
        self.lb_why.setText(" · ".join(why))
        calib = getattr(self, "calib", None)
        calibrating = bool(calib and calib.running())
        if calibrating:
            why.append("작업면 보정 중입니다 (멈추려면 정지)")
            self.lb_why.setText(" · ".join(why))
        for cmd, b in self.btns.items():
            if self.stop_waiting:
                b.setEnabled(False)
            elif cmd in config.ALWAYS:
                b.setEnabled(n != 0 and not calibrating and self.pause_allowed(cmd))
            else:
                b.setEnabled(n != 0 and not self.busy_robot() and not self.pending and not calibrating)
            mark = bool(self.pending and self.pending["cmd"] == cmd)
            if b.property("pending") != mark:
                b.setProperty("pending", mark)
                b.style().unpolish(b)
                b.style().polish(b)
        if self.pending:
            el = int(now - self.pending["t0"])
            self.lb_pending.setText(f"결과 기다리는 중: {config.LABEL.get(self.pending['cmd'])} "
                                    f"({el}초 / {int(config.cmd_timeout_s(self.pending['cmd']))}초)")
        else:
            self.lb_pending.setText("")
        if calib:
            calib.refresh()
        rec = getattr(self, "recovery", None)
        if rec:
            rec.refresh()
            t, c = rec.state_text()
            self.lb["dsr"].setText(t)
            self.lb["dsr"].setStyleSheet(f"color:{c}; font-weight:700")
            alert = rec.state in (3, 5, 6, 9, 10) or bool(rec.node_problem())   # 노드 오류·붓펜 낙하도 복구 탭에 표시
            ri = self.tabs.indexOf(self.recovery)
            self.tabs.setTabText(ri, "복구 ⚠" if alert else "복구")
            self.tabs.tabBar().setTabTextColor(ri, QColor("#c62828" if alert else "#2b2622"))
            self.update_lights(rec)
        if getattr(self, "diag", None) and self.tabs.currentWidget() is self.diag:
            self.diag.refresh()

    # ───────── 명령 ─────────
    def pause_allowed(self, cmd):
        if not self.busy_robot():
            return bool(self.pending)
        d = self.node_detail
        if d.get("status") != self.robot_state or not isinstance(d.get("paused"), bool):
            return True  # 상세 정보가 없는 노드의 기존 조작 유지
        return d["paused"] == (cmd == "resume")

    def send(self, cmd):
        """조작 버튼: (필요하면 확인 창) → /admin_cmd 발행 → 결과를 기다리는 동안 pending에 담고 시간 초과 타이머를 건다"""
        if cmd in config.CONFIRM and not confirm(self, *config.CONFIRM[cmd]):
            return
        if self.stop_waiting:
            return
        if cmd in config.ALWAYS and not self.pause_allowed(cmd):
            return
        if cmd not in config.ALWAYS and (self.busy_robot() or self.pending):   # 확인 창을 띄운 사이 바뀌었을 수 있음
            self.add_log(cmd, "fail", "로봇이 다른 일을 하는 중이라 보내지 않음")
            return
        cid = self.link.send_cmd(cmd)
        if cid is None:
            self.add_log(cmd, "fail", "ROS 연결이 없어 보내지 못함")
            return
        self.add_log(cmd, "sent", f"id {cid}")
        if cmd not in config.ALWAYS:
            t = QTimer(self, singleShot=True, timeout=lambda: self.on_timeout(cid))
            t.start(int(config.cmd_timeout_s(cmd) * 1000))
            self.pending = {"id": cid, "cmd": cmd, "t0": time.monotonic(), "timer": t}
        self.refresh()

    def on_timeout(self, cid):
        """ADMIN_CMD_TIMEOUT_S 안에 결과가 없을 때: '응답 없음'으로 기록하고 버튼을 푼다. 그 뒤 오는 결과는 on_result가 '늦은 결과'로 표시"""
        if not self.pending or self.pending["id"] != cid:
            return
        cmd = self.pending["cmd"]
        self.timed_out.add(cid)
        self.pending = None
        self.add_log(cmd, "timeout", f"{int(config.cmd_timeout_s(cmd))}초 안에 결과 없음 — 로봇 노드·펜던트 확인")
        self.refresh()

    def stop(self):
        """정지 버튼(Esc): 로봇 노드에 stop + 두산 정지 서비스 직접 호출. STOP_TIMEOUT_S 안에 성공 응답이 없으면 빨간 경고 창"""
        # 기록·기다림 타이머를 서비스 호출보다 먼저 만든다: 링크가 실패를 그 자리에서 바로 알려도
        # (서비스 안 보임·dsr_msgs2 없음) on_stop_done이 '늦은 응답'으로 빠지지 않고 즉시 빨간 창을 띄우게.
        self.calib.abort()               # 작업면 보정이 도는 중이면 바로 끝냄 (보정값은 그대로)
        self.add_log("stop", "sent", "정지 서비스 호출 + 로봇 노드에 stop")
        if self.stop_waiting:
            self.stop_waiting.stop()
        self.stop_waiting = QTimer(self, singleShot=True,
                                   timeout=lambda: self.on_stop_done(False, f"{config.STOP_TIMEOUT_S:g}초 안에 정지 서비스 응답 없음"))
        self.stop_waiting.start(int(config.STOP_TIMEOUT_S * 1000))
        self.link.send_cmd("stop")       # 로봇 노드: 남은 순서 중단
        self.link.call_stop()            # 드라이버: 지금 동작 정지
        self.refresh()

    def on_stop_done(self, ok, msg):
        if not self.stop_waiting:        # 이미 처리함 (시간 초과 뒤 늦게 온 응답)
            self.add_log("stop", "ok" if ok else "fail", "늦은 응답: " + msg)
            return
        self.stop_waiting.stop()
        self.stop_waiting = None
        if ok and self.pending:
            self.pending["timer"].stop()
            self.pending = None
        self.refresh()
        self.add_log("stop", "ok" if ok else "fail", msg)
        if ok:
            self.statusBar().showMessage("정지 서비스가 응답했습니다. 실제 정지 여부를 확인하세요.", 15000)
        else:
            QMessageBox.critical(self, "정지 실패", f"{msg}\n\n펜던트·비상정지 버튼을 누르세요!")

    # ───────── 로봇에서 온 것 ─────────
    def on_status(self, s):
        if s != self.robot_state:
            if s == "writing":
                self.job_finished = False
                self.progress_n = 0
                self.job_strokes = None
                self.lb["job"].setText("작성 준비 중")
            elif self.robot_state == "writing" and not self.job_finished:
                self.lb["job"].setText("오류" if s == "error" else "결과 미확인")
            if self.node_detail.get("status") != s:
                self.node_detail = {}
        self.robot_state = s
        self.status_at = time.monotonic()
        self.refresh()

    def on_result(self, r):
        """로봇 노드의 /admin_result. 기다리던 명령(같은 id)이면 pending을 풀고, 응답 없음 뒤에 온 것이면 '늦은 결과'로 기록"""
        cid, cmd = r.get("id"), r.get("cmd")
        mine = self.pending and (cid == self.pending["id"] or (cid is None and cmd == self.pending["cmd"]))
        late = cid is not None and cid in self.timed_out
        self.timed_out.discard(cid)
        pre = ("늦은 결과 (응답 없음 처리 뒤 도착): " if late else "") + ("로봇 노드: " if cmd == "stop" else "")
        ok = r.get("ok") is not False
        if cmd == "stop" and "이미 끝남" in str(r.get("msg", "")):
            # 정지 서비스가 먼저 멈춰 노드가 할 일이 없었던 것: '정지 완료'를 두 번 보이지 않고 알림 한 줄로
            self.add_log("info", "info", "로봇 노드: 버릴 동작 없음 (정지 서비스로 이미 멈춤)")
        else:
            self.add_log(cmd or (self.pending and self.pending["cmd"]) or "?", "ok" if ok else "fail", pre + str(r.get("msg", "")))
        if not ok:
            self.statusBar().showMessage(f"{config.LABEL.get(cmd, cmd)} 실패: {r.get('msg', '')}", 10000)
        if mine:
            self.pending["timer"].stop()
            self.pending = None
        self.refresh()

    def on_progress(self, n):
        if self.job_finished:
            return
        self.progress_n = n
        if not self.job_strokes:
            self.lb["job"].setText(f"{n}글자 완료")

    def on_done(self, ok):
        self.job_finished = True
        count = f"{self.progress_n}글자"
        if self.job_strokes:
            done, total = self.job_strokes
            count = f"{total if ok else done}/{total}획"
        self.lb["job"].setText(f"{'완료' if ok else '실패'} · {count}")
        self.progress_n = 0

    PEN_FRESH_S = 3.0   # 낙하 신호가 이 시간 안에 왔으면 '낙하 중' (노드는 다시 집을 때까지 1초마다 보냄)

    def on_pen(self, dropped):
        """12/15 QA: 예전에는 idle 상태가 오면 낙하 표시를 끄고 1초 뒤 낙하 신호로 다시 켜서,
        홈 이동 뒤(펜을 다시 집기 전) 기록에 '붓펜 낙하 신호 수신'이 1초마다 쌓였다. 이제 신호가 끊긴 뒤에만 끈다."""
        now = time.monotonic()
        if dropped:
            if not self.pen_dropped:
                self.add_log("info", "fail", "붓펜 낙하 신호 수신 — 붓펜을 거치대에 꽂은 뒤 '펜 들기'로 다시 집으면 멈춥니다")
            self.pen_drop_at = now
        self.pen_dropped = dropped
        self.refresh()

    def pen_drop_active(self):
        return self.pen_dropped and time.monotonic() - self.pen_drop_at < self.PEN_FRESH_S

    def on_detail(self, d):
        previous = self.node_detail
        self.node_detail = d or {}
        if not d:
            return
        if not self.job_finished and d.get("status") == "writing":
            done, total = d.get("stroke"), d.get("strokes")
            if type(done) is int and type(total) is int and 0 <= done <= total and total > 0:
                self.job_strokes = done, total
                label = "일시정지" if d.get("paused") else "작성 중"
                self.lb["job"].setText(f"{label} · {done}/{total}획")
        if any(previous.get(k) != d.get(k) for k in ("status", "paused")):
            self.refresh()

    # ───────── 기록 ─────────
    def toggle_command_history(self, hide):
        for row in range(self.table.rowCount()):
            self.table.setRowHidden(row, hide)
        self.btn_log_reset.setText("이전 기록 보기" if hide else "화면 초기화")
        self.update_log_count()

    def update_log_count(self):
        n = self.table.rowCount()
        visible = sum(not self.table.isRowHidden(i) for i in range(n)) if self.btn_log_reset.isChecked() else n
        self.lb_logcount.setText(f"명령 기록 · {visible}줄"
                                 + (f" (화면은 최근 {config.LOG_ROWS}줄, 전체는 파일)" if n >= config.LOG_ROWS else ""))

    def add_log(self, cmd, state, msg=""):
        label = config.LABEL.get(cmd, "알림" if cmd == "info" else cmd)
        tag, color = TAG[state]
        self.flog.info("%s %s %s", label, tag, msg)
        self.table.insertRow(0)
        self.table.setRowHidden(0, False)
        for i, v in enumerate([time.strftime("%H:%M:%S"), label, tag, msg]):
            it = QTableWidgetItem(v)
            if i == 1:
                f = QFont()
                f.setBold(True)
                it.setFont(f)
            if i == 2:
                it.setForeground(QColor(color))
            if i == 3:
                it.setToolTip(v)
            self.table.setItem(0, i, it)
        while self.table.rowCount() > config.LOG_ROWS:
            self.table.removeRow(self.table.rowCount() - 1)
        self.update_log_count()

    def render_preview(self):
        raw = self.edit.text()
        cleaned = paper.ALLOWED.sub("", raw)
        if cleaned != raw:                      # 쓸 수 없는 글자는 입력에서 바로 뺀다 (웹과 같음)
            pos = self.edit.cursorPosition()
            self.edit.blockSignals(True)
            self.edit.setText(cleaned)
            self.edit.setCursorPosition(max(0, pos - (len(raw) - len(cleaned))))
            self.edit.blockSignals(False)
        t = paper.clean_text(cleaned)
        self.paper.set_text(t)
        L = paper.layout()
        self.lb_info.setText(paper.info_text(t, L))
        self.lb_info.setStyleSheet("color:#c62828; font-weight:700" if len(t) > L["max"] else "")

    # ───────── 머리줄 신호등 · 모드 · 획 단위 오류 ─────────
    def server_ports(self):
        """상태등과 개발자 진단 탭이 같은 검사 결과를 사용한다."""
        now = time.monotonic()
        if now >= getattr(self, "_lights_at", 0):
            self._lights_at = now + 2.0
            self._web, self._rb = self.diag.port_open(8000), self.diag.port_open(9090)
        return self._web, self._rb

    def update_lights(self, rec=None):
        def put(key, ok, tip):
            lb = self.lights[key]
            lb.setStyleSheet("color:%s; font-weight:700" % ("#7fd1a6" if ok else ("#ff8a80" if ok is False else "#b9ad98")))
            lb.setToolTip(tip)
        web, rb = self.server_ports()
        put("web", web, "localhost:8000")
        put("rosbridge", rb, "localhost:9090")
        n = self.link.listeners()
        put("node", None if n < 0 else n > 0, f"/admin_cmd 구독 {n}")
        put("dsr", self.link.dsr_ready(), "두산 상태 서비스")

    def toggle_dev(self):
        if self.dev:
            self.set_dev(False)
            return
        from PyQt5.QtWidgets import QInputDialog, QLineEdit as _LE
        pw, ok = QInputDialog.getText(self, "개발자 모드", "관리자 비밀번호 (웹 관리자와 같음)", _LE.Password)
        if ok and config.dev_password_ok(pw):
            self.set_dev(True)
        elif ok:
            self.add_log("info", "fail", "개발자 비밀번호가 맞지 않음")

    def set_dev(self, on: bool):
        """개발자 모드: 옵션·오프셋 편집, 진단 탭 (관리자 모드에서는 숨김)"""
        self.dev = bool(on)
        self.options.setVisible(self.dev)
        self.lb_opt_hint.setVisible(not self.dev)
        self.tabs.setTabVisible(self.tabs.indexOf(self.diag), self.dev)
        self.btn_mode.setText("개발자 모드 ✓" if self.dev else "관리자 모드")
        self.btn_mode.setProperty("dev", self.dev)
        self.btn_mode.style().unpolish(self.btn_mode)
        self.btn_mode.style().polish(self.btn_mode)

    def on_fault(self, f):
        text = describe(f)
        # 같은 오류가 방금 명령 결과(실패)로 이미 찍혔으면 또 쓰지 않는다 (12/15 가상 QA: 한 번의 정지에 실패 줄이 2~3개)
        head = text.split("—")[-1].strip()[:24]
        recent = [self.table.item(r, 3).text() for r in range(min(3, self.table.rowCount())) if self.table.item(r, 3)]
        if not head or not any(head in m for m in recent):
            self.add_log("info", "fail", "로봇 오류 " + text[:160])
        self.logs.add_robot_fault(f)
        # 다른 탭을 보고 있어도 놓치지 않게: 창 아래 상태 줄(1분) + 복구 탭 맨 위 + 복구 탭 표시
        self.statusBar().showMessage(f"⚠ 로봇 오류 {f.get('time', '')[11:]}  {text[:180]}", 60000)
        self.recovery.lb_fault.setText(f"⚠ 마지막 로봇 오류 ({f.get('time', '')}): {text}")
        self.recovery.lb_fault.show()

    def on_tab(self, _i=None):
        """탭을 바꿀 때: 대시보드·기록 + 콘텐츠(문구·K-스타·예외 글자)를 서버에서 새로 받는다.
        콘텐츠는 편집 중 선택이 풀리지 않게 10초 자동 새로고침에서는 뺀다."""
        self.refresh_data()
        if self.tabs.currentWidget() is getattr(self, "diag", None) and self.tabs.currentWidget() is not None:
            self.diag.refresh()
        if self.tabs.currentWidget() is self.content:
            self.content.refresh()

    def refresh_data(self):
        """대시보드·기록은 서버(DB)에서 10초마다 (탭을 보고 있을 때만)"""
        w = self.tabs.currentWidget()
        if w is self.dashboard:
            self.dashboard.refresh()
        elif w is self.logs:
            self.logs.refresh()

    def closeEvent(self, ev):
        if self.pending and QMessageBox.question(
                self, "닫을까요?", f"'{config.LABEL.get(self.pending['cmd'])}' 결과를 기다리는 중입니다. 그래도 닫을까요?\n"
                "(로봇은 동작을 계속합니다. 멈추려면 정지를 누르세요)") != QMessageBox.Yes:
            ev.ignore()
            return
        if self.calib.running():
            self.calib.proc.kill()
        self.poll.stop()
        self.slow.stop()
        self.tick.stop()
        self.flog.info("종료")
        ev.accept()
