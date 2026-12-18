"""기록 탭: 사건(무슨 일·원인·할 일) / 작성 기록 / 화면 잠금

사건은 로봇 노드가 쓰는 <log_dir>/robot_events.jsonl 을 읽는다 (ros2_ws/tools/event_log.py). 관리자 창이 꺼져 있던 동안의 일도 보인다.
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor, QFont
from PyQt5.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
                             QLineEdit, QPushButton, QSizePolicy, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout,
                             QWidget)

from .api_client import MODE_KO, REASON_KO, RESULT_KO, ApiClient, ApiError
from .charts import GOLD, INK, MUTED, RED, TEAL
from .content import TABLE_CSS
from .dashboard import page_head, parse_time

_TOOLS = Path(__file__).resolve().parents[2] / "ros2_ws" / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))
import event_log  # noqa: E402

KIND_KO = {"job": "글쓰기", "error": "오류", "alarm": "로봇 알람", "admin": "관리자", "system": "시작·종료"}
LEVEL_COLOR = {"ok": TEAL, "info": MUTED, "bad": RED}
RESULT_COLORS = {"done": TEAL, "failed": RED, "timeout": GOLD, "writing": "#4f6d8f"}
DATE_RANGES = [("today", "오늘"), ("7d", "최근 7일"), ("all", "전체")]


def default_log_dir() -> Path:
    """app.py setup_file_log()와 같은 곳"""
    return Path(os.environ.get("HANSEOKBOT_LOG_DIR", Path.home() / ".hanseokbot"))


def filter_writes(rows: list, date_range: str = "all", mode: str | None = None, result: str | None = None,
                  query: str = "", now: datetime | None = None) -> list:
    """작성 기록 거르기 (date_range: today | 7d | all)"""
    now = now or datetime.now()
    q = (query or "").strip().lower()
    out = []
    for r in rows or []:
        if date_range != "all":
            t = parse_time(r.get("created_at"))
            if t is None:
                continue
            if date_range == "today" and t.date() != now.date():
                continue
            if date_range == "7d" and t.date() < (now - timedelta(days=6)).date():
                continue
        if mode and r.get("mode") != mode:
            continue
        if result and r.get("result") != result:
            continue
        if q and q not in str(r.get("text", "")).lower() and q not in str(r.get("detail", "")).lower():
            continue
        out.append(r)
    return out


def _item(text, color: str | None = None, bold: bool = False, tip: str | None = None) -> QTableWidgetItem:
    it = QTableWidgetItem("" if text is None else str(text))
    if color:
        it.setForeground(QColor(color))
    if bold:
        f = QFont()
        f.setBold(True)
        it.setFont(f)
    if tip:
        it.setToolTip(tip)
    return it


class _bulk:
    """표를 한꺼번에 채울 때: 칸마다 열 너비를 다시 재지 않게(ResizeToContents) 잠시 끄고, 다 채운 뒤 한 번만 맞춘다.
    12/18 실기: 사건 283줄을 채우는 데 약 4초 → 창이 멈춤(기록·진단 들어갈 때, 10초마다). 칸 수 제곱으로 느려짐"""

    def __init__(self, t: QTableWidget):
        self.t, self.h = t, t.horizontalHeader()

    def __enter__(self):
        self.modes = [self.h.sectionResizeMode(c) for c in range(self.h.count())]
        self.t.setUpdatesEnabled(False)
        for c, m in enumerate(self.modes):
            if m == QHeaderView.ResizeToContents:
                self.h.setSectionResizeMode(c, QHeaderView.Interactive)
        return self.t

    def __exit__(self, *exc):
        for c, m in enumerate(self.modes):
            self.h.setSectionResizeMode(c, m)
        self.t.setUpdatesEnabled(True)
        return False


def _table(headers: list[str]) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setAlternatingRowColors(True)
    t.verticalHeader().hide()
    t.setWordWrap(False)
    t.setStyleSheet(TABLE_CSS)
    hh = t.horizontalHeader()
    hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    hh.setSectionResizeMode(QHeaderView.ResizeToContents)
    hh.setStretchLastSection(True)
    return t


def ask_save_path(parent, default_name: str) -> str | None:
    path, _ = QFileDialog.getSaveFileName(parent, "CSV로 저장", default_name, "CSV (*.csv)")
    return path or None


def open_folder(path) -> None:
    subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class LogsPanel(QWidget):
    # 테스트에서 바꿔 끼움
    save_dialog = staticmethod(ask_save_path)     # (parent, 기본 파일 이름) -> 경로 | None
    open_folder = staticmethod(open_folder)       # (경로) -> None

    def __init__(self, api: ApiClient, log_dir: str | Path | None = None, parent=None):
        super().__init__(parent)
        self.api = api
        self.log_dir = Path(log_dir) if log_dir else default_log_dir()
        self.event_path = self.log_dir / event_log.FILE
        self.now = datetime.now
        self.write_rows: list[dict] = []
        self.error_rows: list[dict] = []
        self.events: list[dict] = []          # 오래된 것 → 최근 순
        self.hidden_writes = set()
        self.hidden_errors = set()
        self.hidden_until = ""
        self._build()
        self.load_events()

    # ───────── 화면 ─────────
    def _build(self):
        lay = QVBoxLayout(self)
        self.status = QLabel("")
        self.status.setObjectName("status")
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)      # 긴 안내가 창을 넓히지 않게
        self.btn_refresh = QPushButton("새로고침")
        self.btn_reset = QPushButton("화면 초기화")
        self.btn_reset.setToolTip("세 탭의 이전 기록을 숨깁니다. 진행 중 작업과 잠금은 표시하며 DB·파일·CSV는 유지합니다.")
        self.btn_reset.setCheckable(True)
        self.btn_reset.clicked.connect(self.toggle_history)
        self.btn_csv = QPushButton("CSV 내보내기")
        self.btn_folder = QPushButton("기록 폴더 열기")
        self.btn_refresh.clicked.connect(self.refresh)
        self.btn_csv.clicked.connect(self.export_csv)
        self.btn_folder.clicked.connect(self.on_open_folder)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_events(), "사건")
        self.tabs.addTab(self._build_writes(), "작성 기록")
        self.tabs.addTab(self._build_errors(), "화면 잠금")
        lay.addWidget(page_head("기록·진단", self.status, self.btn_reset, self.btn_refresh, self.btn_csv, self.btn_folder))
        lay.addWidget(self.tabs, 1)

    def _build_writes(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 6, 0, 0)
        bar = QHBoxLayout()
        self.f_date = QComboBox()
        for k, t in DATE_RANGES:
            self.f_date.addItem(t, k)
        self.f_mode = QComboBox()
        self.f_mode.addItem("모든 모드", None)
        for k, t in MODE_KO.items():
            self.f_mode.addItem(t, k)
        self.f_result = QComboBox()
        self.f_result.addItem("모든 결과", None)
        for k, t in RESULT_KO.items():
            self.f_result.addItem(t, k)
        self.f_query = QLineEdit()
        self.f_query.setPlaceholderText("글자·상세 찾기")
        self.f_query.setClearButtonEnabled(True)
        self.f_query.setMaximumWidth(260)
        self.w_count = QLabel("")
        self.w_count.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        for x in (QLabel("날짜"), self.f_date, QLabel("모드"), self.f_mode, QLabel("결과"), self.f_result, self.f_query):
            bar.addWidget(x)
        bar.addStretch(1)
        bar.addWidget(self.w_count)
        for c in (self.f_date, self.f_mode, self.f_result):
            c.currentIndexChanged.connect(self._fill_writes)
        self.f_query.textChanged.connect(self._fill_writes)
        v.addLayout(bar)
        self.t_writes = _table(["시각", "모드", "글자", "결과", "상세", "종료"])
        v.addWidget(self.t_writes, 1)
        return w

    def _build_errors(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 6, 0, 0)
        self.e_count = QLabel("")
        self.e_count.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        v.addWidget(self.e_count)
        self.t_errors = _table(["발생", "사유", "상세", "해제", "걸린 시간"])
        v.addWidget(self.t_errors, 1)
        return w

    def _build_events(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 6, 0, 0)
        bar = QHBoxLayout()
        self.f_kind = QComboBox()
        for t, k in (("전체", None), ("문제만", "bad"), ("글쓰기만", "job")):
            self.f_kind.addItem(t, k)
        self.f_kind.currentIndexChanged.connect(self._fill_events)
        self.v_count = QLabel("")
        self.v_count.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        bar.addWidget(self.f_kind)
        bar.addStretch(1)
        bar.addWidget(self.v_count)
        v.addLayout(bar)
        self.t_events = _table(["시각", "구분", "무슨 일", "원인", "할 일"])
        h = self.t_events.horizontalHeader()
        for c in (2, 3, 4):
            h.setSectionResizeMode(c, QHeaderView.Stretch)
        self.t_events.setWordWrap(True)            # 할 일이 …로 잘리지 않게 줄을 바꿔 다 보임
        v.addWidget(self.t_events, 1)
        return w

    def load_events(self):
        """로봇 노드가 남긴 사건 파일을 다시 읽는다"""
        self.events = event_log.read(self.event_path)
        self._fill_events()

    def shown_events(self) -> list[dict]:
        k = self.f_kind.currentData()
        rows = [d for d in self.events if str(d.get("time", "")) > self.hidden_until]
        # 오류의 원인 칸에 이미 붙은 알람은 따로 한 줄 더 보이지 않음
        linked = {d.get("cause") for d in rows if d.get("kind") == "error"}
        rows = [d for d in rows if not (d.get("kind") == "alarm" and d.get("title") in linked)]
        return [d for d in reversed(rows) if k is None or d.get("level") == k or d.get("kind") == k]

    def _fill_events(self, *_):
        with _bulk(self.t_events):
            self._fill_events_rows()

    def _fill_events_rows(self):
        rows, t = self.shown_events(), self.t_events
        t.setRowCount(len(rows))
        for i, d in enumerate(rows):
            color = LEVEL_COLOR.get(d.get("level"), INK)
            title, detail = d.get("title") or "", d.get("detail") or ""
            t.setItem(i, 0, _item(str(d.get("time", ""))[5:]))
            t.setItem(i, 1, _item(KIND_KO.get(d.get("kind"), d.get("kind")), color, True))
            # 오류는 쉬운 말만 보이고 원문(E번호·좌표)은 마우스를 올리면, 나머지는 획 수·시간 같은 내용을 바로 보임
            show = title if d.get("kind") in ("error", "alarm") or not detail else f"{title} · {detail}"
            t.setItem(i, 2, _item(show, RED if d.get("level") == "bad" else INK, d.get("level") == "bad", tip=detail or None))
            t.setItem(i, 3, _item(d.get("cause") or "", MUTED, tip=d.get("cause") or None))
            t.setItem(i, 4, _item(d.get("todo") or "", TEAL, tip=d.get("todo") or None))
        t.resizeRowsToContents()
        self.v_count.setText(f"{len(rows)}건 · 문제 {sum(d.get('level') == 'bad' for d in rows)}건")

    def set_status(self, msg: str, error: bool = False):
        self.status.setText(msg)
        self.status.setStyleSheet(f"color: {RED if error else TEAL}; font-size: 13px; font-weight: 600;")

    # ───────── 서버 기록 ─────────
    def refresh(self) -> bool:
        self.load_events()                       # 파일이라 서버가 꺼져 있어도 보임
        try:
            self.write_rows = list(self.api.logs("write", 2000) or [])
            self.error_rows = list(self.api.logs("error", 2000) or [])
        except ApiError as e:
            self.set_status(f"서버에 연결할 수 없음: {e}", error=True)
            return False
        self._fill_writes()
        self._fill_errors()
        self.set_status(f"{self.now():%H:%M:%S} 갱신")
        return True

    def toggle_history(self, hide):
        if hide and not self.refresh():
            self.btn_reset.setChecked(False)
            return
        self.hidden_writes = {r["id"] for r in self.write_rows if hide and r.get("result") != "writing"}
        self.hidden_errors = {r["id"] for r in self.error_rows if hide and r.get("ended_at")}
        self.hidden_until = f"{self.now():%Y-%m-%d %H:%M:%S}" if hide else ""
        self.btn_reset.setText("이전 기록 보기" if hide else "화면 초기화")
        self._fill_writes()
        self._fill_errors()
        self._fill_events()

    def filtered_writes(self) -> list[dict]:
        rows = [r for r in self.write_rows if r.get("id") not in self.hidden_writes]
        return filter_writes(rows, self.f_date.currentData(), self.f_mode.currentData(),
                             self.f_result.currentData(), self.f_query.text(), self.now())

    def _fill_writes(self, *_):
        with _bulk(self.t_writes):
            self._fill_writes_rows()

    def _fill_writes_rows(self):
        rows = self.filtered_writes()
        t = self.t_writes
        t.setRowCount(len(rows))
        for i, r in enumerate(rows):
            res = r.get("result") or ""
            t.setItem(i, 0, _item(r.get("created_at")))
            t.setItem(i, 1, _item(MODE_KO.get(r.get("mode"), r.get("mode"))))
            t.setItem(i, 2, _item(r.get("text"), INK, True))
            label = RESULT_KO.get(res, res)
            if res == "timeout" and (r.get("detail") or "").startswith("결과 미확인"):
                label = "결과 미확인"
            t.setItem(i, 3, _item(label, RESULT_COLORS.get(res), True))
            t.setItem(i, 4, _item(r.get("detail"), MUTED, tip=r.get("detail") or None))
            t.setItem(i, 5, _item(r.get("ended_at") or ""))
        self.w_count.setText(f"{len(rows)}건" + (f" / 전체 {len(self.write_rows)}건" if len(rows) != len(self.write_rows) else ""))

    def _fill_errors(self, *_):
        with _bulk(self.t_errors):
            self._fill_errors_rows()

    def _fill_errors_rows(self):
        rows = [r for r in self.error_rows if r.get("id") not in self.hidden_errors]
        t = self.t_errors
        t.setRowCount(len(rows))
        locked = 0
        for i, r in enumerate(rows):
            reason = r.get("reason") or ""
            end = r.get("ended_at")
            t.setItem(i, 0, _item(r.get("started_at")))
            t.setItem(i, 1, _item(REASON_KO.get(reason, reason), RED, True))
            t.setItem(i, 2, _item(r.get("detail"), MUTED, tip=r.get("detail") or None))
            if end:
                t.setItem(i, 3, _item(end))
                a, b = parse_time(r.get("started_at")), parse_time(end)
                t.setItem(i, 4, _item(self._dur(b - a) if a and b else ""))
            else:
                locked += 1
                t.setItem(i, 3, _item("잠금 중", RED, True))
                a = parse_time(r.get("started_at"))
                t.setItem(i, 4, _item(self._dur(self.now() - a) + " 째" if a else ""))
        self.e_count.setText(f"{len(rows)}건" + (f" · 지금 잠금 중 {locked}건" if locked else ""))

    @staticmethod
    def _dur(d: timedelta) -> str:
        s = max(0, int(d.total_seconds()))
        if s < 60:
            return f"{s}초"
        if s < 3600:
            return f"{s // 60}분"
        return f"{s // 3600}시간 {s % 3600 // 60}분"

    # ───────── 버튼 ─────────
    def export_csv(self) -> bool:
        path = self.save_dialog(self, f"hanseokbot_logs_{self.now():%Y%m%d_%H%M}.csv")
        if not path:
            return False
        try:
            data = self.api.logs_csv()
        except ApiError as e:
            self.set_status(f"CSV 받기 실패: {e}", error=True)
            return False
        try:
            Path(path).write_bytes(data)
        except OSError as e:
            self.set_status(f"CSV 저장 실패: {e}", error=True)
            return False
        self.set_status(f"CSV 저장함: {path}")
        return True

    def on_open_folder(self):
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            self.open_folder(self.log_dir)
        except OSError as e:
            self.set_status(f"폴더를 열 수 없음: {e}", error=True)
