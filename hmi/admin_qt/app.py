"""app.py — 한석봇 관리자 로봇 조작 창 (PyQt5)

관리자 로봇 조작은 이 앱에만 있다 (웹 관리자 페이지의 같은 기능은 2026-12-15 뺌).
  버튼 → /admin_cmd {"id","cmd"} 발행 → 로봇 노드가 같은 id로 /admin_result {"ok","msg"}
  정지 → 두산 드라이버 /dsr01/dsr_controller2/motion/move_stop(stop_mode=1) 직접 호출 + /admin_cmd 'stop'
막는 조건 (로봇 노드도 같은 검사를 해야 한다)
  - admin_cmd를 받을 노드가 없음 → 움직이는 버튼·일시정지·재개 (ROS 직접 통신이라 알 수 있음)
  - 관람객 작업을 쓰는 중(writing)·다른 관리자 동작 중(busy)·앞 명령 결과 대기 중 → 움직이는 버튼
  - 정지는 언제나 누를 수 있다 (단추로만, 키보드 단축키 없음 12/17)
그리퍼 열기·펜 꽂기·홈은 확인 창을 한 번 더 띄운다. 90초 안에 결과가 없으면 '응답 없음', 그 뒤 온 결과는 '늦은 결과'.
"""
import logging
import logging.handlers
import os
import time
from pathlib import Path

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QFontDatabase, QPalette
from PyQt5.QtWidgets import (QAbstractItemView, QFrame, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                             QLineEdit, QMainWindow, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QTableWidget,
                             QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from . import config, paper
from .calib import CalibPanel
from .recovery import DiagPanel, RecoveryPanel
from .robot_view import RobotView
from .settings_panel import OptionsPanel
from .faults import FaultTracker, describe
from .peek_bar import PeekBar
from .api_client import ApiClient
from .dashboard import DashboardPanel, page_head
from .content import ContentPanel
from .logs_tab import LogsPanel

HERE = Path(__file__).resolve().parent
FONT_CANDIDATES = [HERE.parent / "static" / "fonts" / "ChosunGs.TTF", HERE.parent / "fonts" / "ChosunGs.TTF",
                   HERE.parent / "static" / "fonts" / "ChosunGs.ttf"]

STATE_TEXT = {"idle": ("준비됨", "#2e7d32"), "writing": ("쓰는 중 (관람객 작업)", "#1565c0"),
              "busy": ("움직이는 중 (관리자 조작)", "#ef6c00"), "error": ("오류", "#c62828")}
TAG = {"sent": ("보냄", "#757575"), "ok": ("완료", "#2e7d32"), "fail": ("실패", "#c62828"),
       "timeout": ("응답 없음", "#ef6c00"), "info": ("알림", "#455a64")}
LAST_COLOR = {"#2e7d32": "#8fdcae", "#c62828": "#ff9d94", "#ef6c00": "#ffc27a"}   # 맨 아래 어두운 줄 위에서 읽히는 색

# 색은 웹 관리자 화면(hmi/static/css/base.css)과 맞춘다: 한지 미색 바탕, 먹색 글자, 단청 청록·붉은색 강조
STYLE = """
QMainWindow, QWidget#root { background: #f3eee3; }
QWidget { font-family: 'Noto Sans CJK KR', 'Noto Sans KR', sans-serif; font-size: 15px; color: #2b2622; }
QLabel { background: transparent; }

/* 왼쪽 메뉴 (모든 화면에서 같은 자리) */
QFrame#side { background: #2b2622; }
QFrame#side QLabel#title { color: #fffdf7; font-size: 18px; font-weight: 800; }
QLabel#logo { color: #f5efe0; font-size: 28px; font-weight: 800; font-family: 'Noto Serif CJK KR', serif; }
QPushButton#menu { text-align: left; background: transparent; color: #d8cdb9; border: none; border-radius: 12px;
  min-height: 46px; padding: 0 16px; font-size: 18px; font-weight: 700; }
QPushButton#menu:hover { background: #40382f; color: white; }
QPushButton#peek { background: #1f7a74; color: white; border: none; border-radius: 12px; font-size: 16px; font-weight: 700; }
QPushButton#peek:hover { background: #26928b; }
QPushButton#close { background: #40382f; color: #fffdf7; border: 1px solid #5a4f43; border-radius: 12px; font-size: 16px; font-weight: 700; }
QPushButton#close:hover { background: #5a4f43; }
QPushButton#menu:checked { background: #1f7a74; color: white; }
QLabel#light { color: #b9ad98; font-size: 13px; }

/* 늘 보이는 줄: 정지 + 로봇 상태 + 관람객 작업 */
QFrame#cell { background: #fffdf8; border: 1px solid #e6dcc9; border-radius: 14px; }
QFrame#cell[alert="true"] { background: #fbe9e7; border: 2px solid #c62828; }
QLabel.k { color: #7a6f63; font-size: 13px; }
QLabel#val { font-size: 16px; font-weight: 600; }
QLabel#big { font-size: 21px; font-weight: 800; }
QLabel#sub { color: #5c5248; font-size: 14px; }
QPushButton#go { background: #c62828; color: white; border: none; font-weight: 700; }
QPushButton#go:hover { background: #a81f1f; color: white; }

/* 운영 화면 위치 값: 이름 바로 옆에 크게 */
QLabel#axis { color: #1f7a74; font-size: 18px; font-weight: 800; }
QLabel#num { font-size: 23px; font-weight: 800; }
QLabel#group { color: #5c5248; font-size: 14px; font-weight: 700; }

/* 정지 (언제나 보임) */
QPushButton#stop { font-size: 24px; font-weight: 800; color: white; background: #b8312f;
  border: none; border-radius: 14px; padding: 0 20px; }
QPushButton#stop:hover { background: #c94340; color: white; }
QPushButton#stop:pressed { background: #8e2422; }
QLabel#warn { color: #9a3b38; font-size: 13px; }

QLabel#pageTitle { font-size: 20px; font-weight: 800; }

/* 화면 안의 작은 탭: 밑줄 모양 (왼쪽 메뉴와 구분) */
QTabWidget::pane { border: none; background: transparent; }
QTabBar { background: transparent; }
QTabBar::tab { background: transparent; color: #7a6f63; border: none; border-bottom: 3px solid transparent;
  padding: 6px 14px; margin-right: 6px; font-weight: 700; font-size: 15px; }
QTabBar::tab:hover:!selected { color: #2b2622; }
QTabBar::tab:selected { color: #1f7a74; border-bottom: 3px solid #1f7a74; }

/* 스크롤 막대: 자리는 늘 같고, 내릴 것이 있을 때만 보임 */
QScrollArea { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: #cfc3ad; border-radius: 4px; min-height: 40px; margin: 0 0 0 4px; }
QScrollBar::handle:vertical:hover { background: #b3a58c; }
QScrollBar::handle:vertical:disabled { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 0; }
QScrollBar::handle:horizontal { background: #cfc3ad; border-radius: 4px; min-width: 40px; margin: 4px 0 0 0; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QToolTip { background: #2b2622; color: #f5efe0; border: none; padding: 6px 8px; font-size: 13px; font-weight: 400; }

/* 상자(카드) */
QGroupBox { background: #fffdf8; border: 1px solid #e6dcc9; border-radius: 14px; margin-top: 22px;
  padding: 4px 6px 4px 6px; font-weight: 700; }
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 4px; padding: 0 2px 4px 2px;
  color: #1f7a74; font-size: 15px; font-weight: 700; background: transparent; }

/* 버튼 */
QPushButton { background: #fffdf8; border: 1px solid #ddd2bd; border-radius: 10px; padding: 6px 14px; min-height: 22px; }
QPushButton:hover:enabled { border-color: #1f7a74; color: #1f7a74; }
QPushButton:disabled { color: #b8ad9e; background: #f1ebdf; border-color: #ebe3d4; }
QPushButton:checked { background: #1f7a74; color: white; border-color: #1f7a74; }
QPushButton.rc { min-height: 30px; font-size: 16px; font-weight: 600; border-radius: 12px; }
QPushButton.rc:hover:enabled { background: #f0f7f6; border: 2px solid #1f7a74; color: #1f7a74; }
QPushButton.rc:pressed { background: #d7ebe9; }
QPushButton.rc[pending="true"] { background: #fbe9cf; border: 2px solid #b5772b; color: #8a5414; }
QPushButton[kind="primary"]:enabled { background: #1f7a74; color: white; border: none; }
QPushButton[kind="primary"]:enabled:hover { background: #26918a; color: white; }
QLabel#pending { color: #a86a1e; font-weight: 600; }

QComboBox { min-height: 28px; min-width: 100px; }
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
QLabel#nodeErr { color: #c62828; font-weight: 700; }
QStatusBar { background: #2b2622; color: #f5efe0; min-height: 30px; }
QStatusBar::item { border: none; }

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


def scrolled(w):
    """화면을 스크롤 안에: 내용이 길어도 창이 커지지 않는다. 모든 화면이 같은 바탕·여백·폭으로 시작한다
    (메뉴를 바꿀 때 화면이 흔들려 보이지 않게, 12/17 사용자). 막대 자리는 늘 비워 둔다"""
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.NoFrame)
    sa.setWidget(w)
    sa.inner = w
    w.setAutoFillBackground(False)
    sa.viewport().setAutoFillBackground(False)
    sa.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
    bar = sa.verticalScrollBar()
    bar.setEnabled(False)
    bar.rangeChanged.connect(lambda _lo, hi: bar.setEnabled(hi > 0))
    w.layout().setContentsMargins(0, 0, 4, 4)
    w.layout().setSpacing(10)
    return sa


class Pages(QTabWidget):
    """왼쪽 메뉴가 고르는 화면들 (탭 줄은 숨김).
    indexOf·currentWidget·setCurrentWidget은 스크롤 안쪽 위젯 기준으로 그대로 쓸 수 있다."""

    def __init__(self):
        super().__init__()
        self.tabBar().hide()
        self.setDocumentMode(True)

    def addTab(self, w, title):
        return super().addTab(scrolled(w), title)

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


def set_prop(w, name, value):
    """스타일이 보는 속성을 바꾸고 다시 칠한다 (같으면 그대로)"""
    if w.property(name) != value:
        w.setProperty(name, value)
        w.style().unpolish(w)
        w.style().polish(w)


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
        mode = {"fake": " [가짜 로봇 모드]", "virtual": " [가상 로봇 모드]"}.get(os.environ.get("HANSEOKBOT_MODE", ""), "")
        self.setWindowTitle("한석봇 관리자" + (" [시뮬레이션]" if sim else mode))
        self.opened_at = time.monotonic()
        pal = self.palette()
        pal.setColor(QPalette.Window, QColor("#f3eee3"))      # 안쪽 화면도 모두 같은 한지색 (전에는 회색이 섞임)
        self.setPalette(pal)
        self.setStyleSheet(STYLE)
        self._build()
        for b in self.findChildren(QPushButton):          # 키보드(Space·Enter)로 단추가 눌리지 않게: 마우스로만 (12/17)
            b.setFocusPolicy(Qt.NoFocus)

        link.status.connect(self.on_status)
        link.result.connect(self.on_result)
        link.progress.connect(self.on_progress)
        link.done.connect(self.on_done)
        link.pen.connect(self.on_pen)
        link.stop_done.connect(self.on_stop_done)
        link.robot.connect(self.recovery.on_robot)
        link.alarm.connect(self.recovery.on_alarm)
        link.control_done.connect(self.recovery.on_control_done)
        link.authority.connect(self.recovery.on_authority)
        if hasattr(link, "announce"):              # 시뮬레이션: 제어권 처음 값
            link.announce()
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
        self.flog.info("창 열림: %s", link.name)
        self.refresh()

    # ───────── 화면 구성 ─────────
    def _build(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        frame = QHBoxLayout(root)
        frame.setContentsMargins(0, 0, 0, 0)
        frame.setSpacing(0)

        # 왼쪽 메뉴: 화면 고르기 + 맨 아래 연결 신호등
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(184)
        self.side = QVBoxLayout(side)
        self.side.setContentsMargins(12, 14, 12, 12)
        self.side.setSpacing(6)
        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel("書")
        logo.setObjectName("logo")
        pix = logo_pixmap(44)
        if pix is not None:            # 웹과 같은 한석봇 얼굴 사진 (없으면 글자 '書')
            logo.setPixmap(pix)
        brand.addWidget(logo)
        t1 = QLabel("한석봇\n관리자")
        t1.setObjectName("title")
        brand.addWidget(t1, 1)
        self.side.addLayout(brand)
        self.side.addSpacing(14)
        self.menu = []
        frame.addWidget(side)

        outer = QVBoxLayout()
        outer.setContentsMargins(16, 12, 8, 6)
        outer.setSpacing(8)
        frame.addLayout(outer, 1)

        # 늘 보이는 줄: 정지 · 로봇 상태(문제면 무엇이 문제이고 무엇을 할지) · 관람객 작업.
        # 연결 방식·명령 받는 노드·정지 서비스는 '기록·진단'으로 옮기고, 문제일 때만 로봇 칸에 나온다 (12/17 사용자)
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 16, 0)
        bar.setSpacing(10)
        self.lb = {}
        self.btn_stop = QPushButton("■  정지")
        self.btn_stop.setObjectName("stop")
        self.btn_stop.setFixedSize(196, 88)
        self.btn_stop.clicked.connect(self.stop)
        bar.addWidget(self.btn_stop)
        warn = QLabel("⚠ 소프트웨어 정지예요\n(안전 등급 아님).\n사람이 위험하면 펜던트·\n비상정지 버튼을 누르세요.")
        warn.setObjectName("warn")
        bar.addWidget(warn)

        def cell(key, title):
            f = QFrame()
            f.setObjectName("cell")
            f.setFixedHeight(88)
            h = QHBoxLayout(f)
            h.setContentsMargins(16, 6, 12, 8)
            v = QVBoxLayout()
            v.setSpacing(0)
            k = QLabel(title)
            k.setProperty("class", "k")
            val = QLabel("-")
            val.setObjectName("big")
            sub = QLabel("")
            sub.setObjectName("sub")
            for lb in (val, sub):
                lb.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)      # 긴 오류 문구가 창을 넓히지 않게
            for lb in (k, val, sub):
                v.addWidget(lb)
            h.addLayout(v, 1)
            self.lb[key] = val
            return f, h, sub
        self.robot_cell, h, self.lb_todo = cell("robot", "로봇")
        self.btn_go = QPushButton("")
        self.btn_go.setObjectName("go")
        self.btn_go.setFixedSize(150, 44)
        sp = self.btn_go.sizePolicy()
        sp.setRetainSizeWhenHidden(True)          # 문제가 생겨 단추가 나와도 자리가 밀리지 않게
        self.btn_go.setSizePolicy(sp)
        self.btn_go.clicked.connect(self.go_fix)
        self.btn_go.hide()
        h.addWidget(self.btn_go)
        bar.addWidget(self.robot_cell, 3)
        f, _h, self.lb_jobtext = cell("job", "관람객 작업")
        self.lb["job"].setText("없음")
        bar.addWidget(f, 1)
        outer.addLayout(bar)

        self.tabs = Pages()
        outer.addWidget(self.tabs, 1)

        # 조작 버튼·안내 줄 (운영 화면에 배치)
        self.btns = {}
        for cmd in ("home", "lift", "pen_pick", "pen_place", "grip_open", "grip_close", "pause", "resume"):
            b = QPushButton(config.LABEL[cmd])
            b.setProperty("class", "rc")
            b.clicked.connect(lambda _=False, cmd=cmd: self.send(cmd))
            self.btns[cmd] = b
        self.lb_why = QLabel("")              # 기다리는 중·버튼이 꺼진 이유 (조작 칸 맨 아래, 자리는 늘 비워 둠)
        self.lb_why.setObjectName("pending")
        self.lb_why.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

        api = ApiClient()
        self.api = api
        # ① 운영 (첫 화면): 조작 + 위치 + 멈췄을 때 복구. 이 화면만으로 시연을 운영한다 (robot_view.py, recovery.py)
        self.recovery = RecoveryPanel(self)
        self.robot_view = RobotView(self)
        self.add_page(self.robot_view, "운영")
        # ② 현황: 통계·그래프 (dashboard.py)
        self.dashboard = DashboardPanel(api, pen_replace_at=config.PEN_REPLACE_AT)
        self.add_page(self.dashboard, "현황")
        # ③ 콘텐츠: 추천 문구·K-스타·예외 글자 (content.py)
        self.content = ContentPanel(api)
        self.add_page(self.content, "콘텐츠")
        # ④ 설정: 보정(calib.py) + 옵션·오프셋 JSON (settings_panel.py)
        cw = QWidget()
        cl = QVBoxLayout(cw)
        cl.addWidget(page_head("설정"))
        self.calib = CalibPanel(self, sim=self.sim)
        cl.addWidget(self.calib)
        self.options = OptionsPanel(self)
        cl.addWidget(self.options)
        cl.addStretch(1)
        self.add_page(cw, "설정")
        # ⑤ 기록·진단: 사건(무슨 일·원인·할 일)·작성 기록·화면 잠금 (logs_tab.py)
        self.logs = LogsPanel(api, self.flog_path.parent)
        self.add_page(self.logs, "기록·진단")
        #    + 명령 기록 + 연결 점검·배치 미리보기 (진단)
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
        # 로봇 오류 → '어느 글자 몇 번째 획' (faults.py)
        self.faults = FaultTracker(self.on_fault)
        self.tabs.currentChanged.connect(self.on_tab)

        # 명령 기록: '기록' 탭 안 (12/17 사용자: 늘 아래에 있을 필요 없음). 방금 누른 명령의 결과는 맨 아래 줄 오른쪽에 하나만 보인다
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
        h.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        for i in range(3):
            h.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        h.setStretchLastSection(True)
        vh = self.table.verticalHeader()
        vh.setSectionResizeMode(QHeaderView.Fixed)
        vh.setDefaultSectionSize(26)          # 한 줄짜리 행: 같은 높이에 두세 배 더 보임
        self.table.setMinimumHeight(110)
        self.table.cellDoubleClicked.connect(self.show_log_row)
        lv.addWidget(self.table, 1)
        self.logs.tabs.addTab(self.logbox, "명령 기록")
        self.diag_area = scrolled(self.diag)
        self.logs.tabs.addTab(self.diag_area, "연결 점검·배치 미리보기")
        self.logs.tabs.currentChanged.connect(self.on_log_tab)
        self.last_cmd = QPushButton("")
        self.last_cmd.setObjectName("lastCmd")
        self.last_cmd.setFlat(True)
        self.last_cmd.setCursor(Qt.PointingHandCursor)
        self.last_cmd.setToolTip("누르면 명령 기록을 엽니다")
        self.last_cmd.clicked.connect(self.open_command_log)
        self.last_cmd.hide()
        self.statusBar().addPermanentWidget(self.last_cmd)

        # 왼쪽 메뉴 맨 아래: 연결 신호등
        self.side.addStretch(1)
        self.lights = {}
        for key, name in (("web", "웹 서버"), ("rosbridge", "게이트웨이"), ("node", "로봇 노드"), ("dsr", "두산 드라이버")):
            lb = QLabel(f"● {name}")
            lb.setObjectName("light")
            self.lights[key] = lb
            self.side.addWidget(lb)
        # 관람객 화면 보기: 창을 닫지 않고 작은 막대로 줄임 (12/17 사용자)
        self.side.addSpacing(8)
        self.btn_peek = QPushButton("관람객 화면\n보기")
        self.btn_peek.setObjectName("peek")
        self.btn_peek.setToolTip("관리자 창을 닫지 않고 작은 막대로 줄입니다. 문제가 없으면 관람객 화면을 그대로 쓸 수 있습니다 (정지 단추는 막대에도 있음)")
        self.btn_peek.setCursor(Qt.PointingHandCursor)
        self.btn_peek.setMinimumHeight(60)
        self.btn_peek.clicked.connect(self.peek)
        self.side.addWidget(self.btn_peek)
        self.peek_bar = PeekBar(self.stop, self.unpeek)
        # 닫기: 전체 화면이라 창 제목줄이 없고 키보드도 안 쓰므로 마우스로 닫는 단추 (12/17)
        self.btn_close = QPushButton("✕  나가기")
        self.btn_close.setObjectName("close")
        self.btn_close.setToolTip("관리자 창을 닫습니다 (웹에서 켠 경우 관람객 첫 화면으로)")
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setMinimumHeight(48)
        self.btn_close.clicked.connect(self.close)
        self.side.addWidget(self.btn_close)
        self.menu[0].setChecked(True)

    def peek(self):
        """관람객 화면 보기: 이 창을 숨기고 정지 단추가 있는 막대만 맨 위에 남긴다 (명령·타이머는 그대로)"""
        scr = self.windowHandle().screen() if self.windowHandle() else None
        self.show_robot()
        self.peek_bar.open_at_top(scr)              # 막대를 먼저 띄운다: 정지 단추가 안 보이는 순간이 없게
        self.hide()

    def unpeek(self):
        self.setVisible(True)                       # 숨기기 전 크기(전체 화면) 그대로
        self.raise_()
        self.activateWindow()
        self.peek_bar.hide()

    def add_page(self, w, name):
        """화면 하나 + 왼쪽 메뉴 단추 하나"""
        i = self.tabs.addTab(w, name)
        b = QPushButton(name)
        b.setObjectName("menu")
        b.setCheckable(True)
        b.setAutoExclusive(True)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda _=False, i=i: self.tabs.setCurrentIndex(i))
        self.side.addWidget(b)
        self.menu.append(b)

    def on_log_tab(self, i):
        """제목 줄 단추 중 앞의 세 표(사건·작성·화면 잠금)에만 쓰는 것은 그때만 보인다"""
        for b in (self.logs.btn_reset, self.logs.btn_refresh, self.logs.btn_csv):
            b.setVisible(i < 3)
        self.refresh()

    def diag_open(self):
        return self.tabs.currentWidget() is self.logs and self.logs.tabs.currentWidget() is self.diag_area

    def open_diag(self):
        self.tabs.setCurrentWidget(self.logs)
        self.logs.tabs.setCurrentWidget(self.diag_area)

    def open_command_log(self):
        self.tabs.setCurrentWidget(self.logs)
        self.logs.tabs.setCurrentWidget(self.logbox)

    def show_last_cmd(self, label, tag, color, msg):
        t = f"최근 {time.strftime('%H:%M:%S')}  {label} [{tag}]  {msg}".rstrip()
        self.last_cmd.setText(t if len(t) <= 90 else t[:89] + "…")
        self.last_cmd.setToolTip(t + "\n(누르면 명령 기록을 엽니다)")
        self.last_cmd.setStyleSheet(f"color:{LAST_COLOR.get(color, '#f5efe0')}; background:transparent; font-size:15px; "
                                    "font-weight:700; border:none; padding:2px 10px")
        self.last_cmd.show()

    def show_log_row(self, row, _col=0):
        cells = [self.table.item(row, c).text() if self.table.item(row, c) else "" for c in range(4)]
        self.statusBar().showMessage(f"{cells[0]}  {cells[1]}  [{cells[2]}]  {cells[3] or '(메모 없음)'}", 30000)   # 창 대신 아래 줄 (12/16)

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
        if self.pen_dropped and not self.pen_drop_active():
            self.pen_dropped = False
            self.add_log("info", "ok", "붓펜 낙하 신호가 멈췄습니다")
        n = self.link.listeners()
        why = []
        if n == 0:
            why.append(f"{config.TOPICS['ADMIN_CMD']}를 구독하는 노드가 없습니다 (로봇 노드를 켜세요)")
        if self.busy_robot():
            why.append("로봇 동작 중에는 새 동작을 시작할 수 없습니다")
        if self.pending:
            why.append("앞 명령의 결과를 기다리는 중입니다")
        if self.stop_waiting:
            why.append("정지 서비스 응답을 기다리는 중입니다")
        calib = getattr(self, "calib", None)
        calibrating = bool(calib and calib.running())
        if calibrating:
            why.append("작업면 보정 중입니다 (멈추려면 정지)")
        if self.pending:
            why = [f"결과 기다리는 중: {config.LABEL.get(self.pending['cmd'])} "
                   f"({int(now - self.pending['t0'])}초 / {int(config.cmd_timeout_s(self.pending['cmd']))}초)"]
        self.lb_why.setText(" · ".join(why))
        self.lb_why.setToolTip(" · ".join(why))
        for cmd, b in self.btns.items():
            if self.stop_waiting:
                b.setEnabled(False)
            elif cmd in config.ALWAYS:
                b.setEnabled(n != 0 and not calibrating and self.pause_allowed(cmd))
            else:
                b.setEnabled(n != 0 and not self.busy_robot() and not self.pending and not calibrating)
            set_prop(b, "pending", bool(self.pending and self.pending["cmd"] == cmd))
            if cmd in ("lift", "home"):          # 오류에서 벗어나는 다음 순서(③ ④)일 때만 눈에 띄게
                set_prop(b, "kind", "primary" if self.robot_state == "error" and not self.pending else "")
        if calib:
            calib.refresh()
        rec = getattr(self, "recovery", None)
        if rec:
            rec.refresh()
            self.show_robot()
            self.update_lights(rec)
        if self.diag_open():
            self.diag.refresh()

    def problems(self):
        """지금 사람이 알아야 할 문제 [(제목, 할 일, 갈 곳)]. 급한 것이 앞. 위 '로봇' 칸에 나온다"""
        now, rec, out = time.monotonic(), self.recovery, []
        settled = now - self.opened_at > 3.0              # 창을 막 열었을 때는 ROS 연결을 찾는 중
        if rec.state in config.DSR_ALERT or rec.state == 4:
            out.append((rec.state_text()[0], rec.hint(), "fix"))
        if self.robot_state == "error":
            err = (self.node_detail or {}).get("error") or ""
            out.append(("오류" + (f" — {err}" if err else ""), rec.error_todo(), "fix"))
        if self.pen_drop_active():
            out.append(("붓펜 낙하", rec.PEN_TODO, "fix"))
        if settled and self.link.stop_ready() is False:
            out.append(("정지 서비스 안 보임", "이 창의 정지가 듣지 않을 수 있습니다. 멈춰야 하면 펜던트·비상정지 버튼을 누르세요.", "diag"))
        if settled and self.link.listeners() == 0:
            out.append(("로봇 노드 꺼짐", "명령을 받을 로봇 노드가 없습니다. 로봇 노드를 켜세요.", "diag"))
        elif self.status_at and now - self.status_at > config.STATUS_STALE_S:
            last = STATE_TEXT.get(self.robot_state, (self.robot_state,))[0]
            out.append((f"{int(now - self.status_at)}초째 신호 없음", f"로봇 노드의 마지막 상태는 '{last}'입니다. 로봇 노드가 켜져 있는지 확인하세요.", "diag"))
        elif settled and not self.status_at:
            out.append(("상태 신호 없음", "로봇 노드에서 상태가 한 번도 오지 않았습니다. 로봇 노드가 켜져 있는지 확인하세요.", "diag"))
        if settled and self.link.dsr_ready() is False:
            out.append(("두산 드라이버 안 보임", "두산 드라이버가 켜져 있는지 확인하세요.", "diag"))
        elif rec.stale():
            out.append(("두산 로봇 응답 없음", "두산 로봇 상태를 읽지 못하고 있습니다. 로봇 전원과 드라이버를 확인하세요.", "diag"))
        return out

    NORMAL_TODO = {"idle": "문제 없음", "writing": "일시정지·재개만 됩니다. 급하면 정지",
                   "busy": "끝날 때까지 다른 조작 버튼은 꺼집니다"}

    def show_robot(self):
        """위 '로봇' 칸: 평소에는 상태 한 마디, 문제면 무엇이 문제인지·할 일·풀러 가는 단추"""
        probs = self.problems()
        go = ""
        if probs:
            title, color = " · ".join(p[0] for p in probs), "#c62828"
            todo = "  ".join(dict.fromkeys(p[1] for p in probs if p[1]))
            self.go_to = probs[0][2]
            if self.go_to == "diag" and not self.diag_open():
                go = "연결 점검 보기"
            elif self.go_to == "fix" and (self.tabs.currentWidget() is not self.robot_view
                                          or self.tabs.widget(self.tabs.currentIndex()).verticalScrollBar().maximum() > 20):
                go = "복구 순서 보기"             # 이미 복구 칸이 보이면 단추는 없음
        elif not self.status_at:
            title, color, todo = "연결 확인 중", "#757575", "로봇 노드의 상태를 기다리고 있습니다"
        else:
            title, color = STATE_TEXT.get(self.robot_state, (self.robot_state, "#555"))
            todo = self.NORMAL_TODO.get(self.robot_state, "")
            if self.recovery.state in (0, 7, 15):              # 대기·움직임이 아닌 드문 상태도 보이게
                title += f" · 두산 {self.recovery.state_text()[0]}"
        self.btn_go.setText(go)
        self.btn_go.setVisible(bool(go))
        for lb, t in ((self.lb["robot"], title), (self.lb_todo, todo)):
            lb.setText(lb.fontMetrics().elidedText(t, Qt.ElideRight, max(lb.width(), 200)))
            lb.setToolTip(t)
        self.lb["robot"].setStyleSheet(f"color:{color}")
        set_prop(self.robot_cell, "alert", "true" if probs else "false")
        self.peek_bar.set_state(title, todo, bool(probs))

    def go_fix(self):
        if getattr(self, "go_to", "") == "diag":
            self.open_diag()
            return
        self.tabs.setCurrentWidget(self.robot_view)
        area = self.tabs.widget(self.tabs.indexOf(self.robot_view))
        QTimer.singleShot(0, lambda: area.ensureWidgetVisible(self.recovery.steps, 0, 10))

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
        self.add_log(cmd, "sent", cid=cid)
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
        self.add_log(cmd, "timeout", f"{int(config.cmd_timeout_s(cmd))}초 안에 결과 없음 — 로봇 노드·펜던트 확인", cid=cid)
        self.refresh()

    def stop(self):
        """정지 버튼: 로봇 노드에 stop + 두산 정지 서비스 직접 호출. STOP_TIMEOUT_S 안에 성공 응답이 없으면 빨간 경고 창"""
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
            if self.peek_bar.isVisible():      # 경고 창이 막대 뒤에 숨지 않게
                self.unpeek()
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
            if s == "idle":                       # 복구됨 → 지난 오류 줄을 남겨 두지 않는다 (지난 일은 기록 탭에 있음, 12/17)
                self.recovery.lb_fault.hide()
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
            name = cmd or (self.pending and self.pending["cmd"]) or "?"
            sec = f" ({time.monotonic() - self.pending['t0']:.0f}초 걸림)" if mine else ""
            self.add_log(name, "ok" if ok else "fail", pre + str(r.get("msg", "")) + sec, cid=cid)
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

    def add_log(self, cmd, state, msg="", cid=None):
        """cid를 주면 명령 하나 = 한 줄: '보냄' 줄을 결과가 오면 '완료·실패'로 고쳐 쓴다 (12/16, 전에는 두 줄씩 쌓임)"""
        label = config.LABEL.get(cmd, "알림" if cmd == "info" else cmd)
        tag, color = TAG[state]
        self.flog.info("%s %s %s", label, tag, msg)
        self.show_last_cmd(label, tag, color, msg)
        if cid is not None and state != "sent":
            for r in range(min(50, self.table.rowCount())):
                if self.table.item(r, 0).data(Qt.UserRole) == cid:
                    self.table.item(r, 2).setText(tag)
                    self.table.item(r, 2).setForeground(QColor(color))
                    self.table.item(r, 3).setText(msg)
                    self.table.item(r, 3).setToolTip(msg)
                    return
        self.table.insertRow(0)
        self.table.setRowHidden(0, False)
        for i, v in enumerate([time.strftime("%H:%M:%S"), label, tag, msg]):
            it = QTableWidgetItem(v)
            if i == 0 and cid is not None:
                it.setData(Qt.UserRole, cid)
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
        """상태등과 진단이 같은 검사 결과를 사용한다."""
        now = time.monotonic()
        if now >= getattr(self, "_lights_at", 0):
            self._lights_at = now + 2.0
            self._web = self.diag.port_open(8000)
            self._rb = self._web and self.diag.gateway_ok(8000)       # 12/18: rosbridge 대신 웹 서버 게이트웨이
        return self._web, self._rb

    def update_lights(self, rec=None):
        def put(key, ok, tip):
            lb = self.lights[key]
            lb.setStyleSheet("color:%s; font-weight:700" % ("#7fd1a6" if ok else ("#ff8a80" if ok is False else "#b9ad98")))
            lb.setToolTip(tip)
        web, rb = self.server_ports()
        put("web", web, "localhost:8000")
        put("rosbridge", rb, "웹 서버 게이트웨이 (/api/health robot_link)")
        n = self.link.listeners()
        put("node", None if n < 0 else n > 0, f"/admin_cmd 구독 {n}")
        put("dsr", self.link.dsr_ready(), "두산 상태 서비스")

    def on_fault(self, f):
        text = describe(f)
        # 같은 오류가 방금 명령 결과(실패)로 이미 찍혔으면 또 쓰지 않는다 (12/15 가상 QA: 한 번의 정지에 실패 줄이 2~3개)
        head = text.split("—")[-1].strip()[:24]
        recent = [self.table.item(r, 3).text() for r in range(min(3, self.table.rowCount())) if self.table.item(r, 3)]
        if not head or not any(head in m for m in recent):
            self.add_log("info", "fail", "로봇 오류 " + text[:160])
        # 어느 화면에서나 위 '로봇' 칸이 오류와 할 일을 보이고, 어느 글자·획인지는 운영 화면 '복구'에 남긴다
        self.recovery.lb_fault.setText(f"⚠ 마지막 로봇 오류 ({f.get('time', '')}): {text}")
        self.recovery.lb_fault.show()

    def on_tab(self, _i=None):
        """화면을 바꿀 때: 현황·기록 + 콘텐츠(문구·K-스타·예외 글자)를 서버에서 새로 받는다.
        콘텐츠는 편집 중 선택이 풀리지 않게 10초 자동 새로고침에서는 뺀다."""
        self.refresh_data()
        self.menu[self.tabs.currentIndex()].setChecked(True)
        self.refresh()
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
        if self.pending:                              # 묻지 않고 닫음 (12/16). 로봇은 하던 동작을 계속한다
            self.flog.info(f"'{config.LABEL.get(self.pending['cmd'])}' 결과를 기다리는 중에 창을 닫음")
        if self.calib.running():
            self.calib.abort()
            self.link.call_stop()        # 이미 보낸 이동까지 세움 (주문 막기가 곧 풀린다)
        self.poll.stop()
        self.slow.stop()
        self.tick.stop()
        self.peek_bar.close()
        self.flog.info("종료")
        ev.accept()
