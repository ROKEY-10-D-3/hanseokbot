"""기록 탭: 작성 기록 / 오류 기록 / 로봇 오류(획 단위)

로봇 오류는 서버 DB가 아니라 <log_dir>/robot_faults.jsonl 에 한 줄씩 쌓는다 (앱을 다시 켜도 보이게).
다른 스레드에서는 panel.robot_fault.emit(d) 로 넘기면 화면 스레드에서 add_robot_fault가 돈다.
"""
from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont
from PyQt5.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
                             QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout,
                             QWidget)

from .api_client import MODE_KO, REASON_KO, RESULT_KO, ApiClient, ApiError
from .charts import GOLD, INK, MUTED, RED, TEAL
from .content import TABLE_CSS
from .dashboard import parse_time

FAULT_FILE = "robot_faults.jsonl"
FAULT_KEEP = 200            # 켤 때 파일에서 읽어 올 줄 수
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


def mark_char(text: str, char_index: int | None) -> str:
    """띄어쓰기 뺀 char_index번째 글자를 [ ]로 표시: '사랑해' 1 → '사[랑]해'"""
    text = str(text or "")
    if char_index is None or char_index < 0:
        return text
    n = -1
    for i, c in enumerate(text):
        if c.isspace():
            continue
        n += 1
        if n == char_index:
            return f"{text[:i]}[{c}]{text[i + 1:]}"
    return text


def _frac(a, b) -> str:
    if a is None and b is None:
        return "–"
    return f"{'?' if a is None else a}/{'?' if b is None else b}"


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
    robot_fault = pyqtSignal(dict)       # 다른 스레드에서 emit 해도 됨

    # 테스트에서 바꿔 끼움
    save_dialog = staticmethod(ask_save_path)     # (parent, 기본 파일 이름) -> 경로 | None
    open_folder = staticmethod(open_folder)       # (경로) -> None

    def __init__(self, api: ApiClient, log_dir: str | Path | None = None, parent=None):
        super().__init__(parent)
        self.api = api
        self.log_dir = Path(log_dir) if log_dir else default_log_dir()
        self.fault_path = self.log_dir / FAULT_FILE
        self.now = datetime.now
        self.write_rows: list[dict] = []
        self.error_rows: list[dict] = []
        self.faults: list[dict] = []          # 오래된 것 → 최근 순
        self.hidden_writes = set()
        self.hidden_errors = set()
        self.new_faults = 0
        self._build()
        self.robot_fault.connect(self.add_robot_fault, Qt.QueuedConnection)
        self.load_faults()

    # ───────── 화면 ─────────
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(6)

        top = QHBoxLayout()
        self.status = QLabel("")
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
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
        top.addWidget(self.status, 1)
        for b in (self.btn_reset, self.btn_refresh, self.btn_csv, self.btn_folder):
            top.addWidget(b)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_writes(), "작성 기록")
        self.tabs.addTab(self._build_errors(), "오류 기록")
        self.tabs.addTab(self._build_faults(), "로봇 오류 (획 단위)")
        lay.addLayout(top)
        lay.addWidget(self.tabs, 1)

    def _build_writes(self) -> QWidget:
        w = QWidget()
        w.setStyleSheet("QComboBox { background: white; border: 1px solid #ddd2bd; border-radius: 10px;"
                        " padding: 6px 10px; min-height: 26px; min-width: 90px; }"
                        "QComboBox::drop-down { border: none; width: 22px; }")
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

    def _build_faults(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 6, 0, 0)
        self.r_count = QLabel("")
        self.r_count.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        v.addWidget(self.r_count)
        self.t_faults = _table(["시각", "오류 코드", "글자", "글자 안 획", "전체 획", "내용", "정확도"])
        v.addWidget(self.t_faults, 1)
        return w

    def set_status(self, msg: str, error: bool = False):
        self.status.setText(msg)
        self.status.setStyleSheet(f"color: {RED if error else TEAL}; font-size: 13px; font-weight: 600;")

    # ───────── 서버 기록 ─────────
    def refresh(self) -> bool:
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
        self.new_faults = 0
        self.btn_reset.setText("이전 기록 보기" if hide else "화면 초기화")
        self._fill_writes()
        self._fill_errors()
        self._fill_faults()

    def filtered_writes(self) -> list[dict]:
        rows = [r for r in self.write_rows if r.get("id") not in self.hidden_writes]
        return filter_writes(rows, self.f_date.currentData(), self.f_mode.currentData(),
                             self.f_result.currentData(), self.f_query.text(), self.now())

    def _fill_writes(self):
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

    def _fill_errors(self):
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

    # ───────── 로봇 오류 (획 단위) ─────────
    def load_faults(self) -> int:
        """파일의 마지막 FAULT_KEEP줄을 표에 올림"""
        self.faults = []
        try:
            lines = self.fault_path.read_text(encoding="utf-8").splitlines()[-FAULT_KEEP:]
        except FileNotFoundError:
            lines = []
        except OSError as e:
            self.set_status(f"로봇 오류 기록을 못 읽음: {e}", error=True)
            lines = []
        for ln in lines:
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            if isinstance(d, dict):
                self.faults.append(d)
        self._fill_faults()
        return len(self.faults)

    def add_robot_fault(self, d: dict):
        """로봇 오류 한 건: 표 맨 위에 추가 + jsonl 한 줄 저장"""
        d = dict(d)
        d.setdefault("time", f"{self.now():%Y-%m-%d %H:%M:%S}")
        self.faults.append(d)
        self.new_faults += 1
        if len(self.faults) > FAULT_KEEP * 5:
            self.faults = self.faults[-FAULT_KEEP:]
        self._fill_faults()
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            with open(self.fault_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(d, ensure_ascii=False) + "\n")
        except OSError as e:
            self.set_status(f"로봇 오류 기록 저장 실패: {e}", error=True)

    def _fill_faults(self):
        t = self.t_faults
        rows = list(reversed(self.faults))          # 최근 것이 위
        if self.btn_reset.isChecked():
            rows = rows[:self.new_faults]
        t.setRowCount(len(rows))
        for i, d in enumerate(rows):
            exact = bool(d.get("exact"))
            text = d.get("text") or ""
            ch = d.get("char")
            shown = mark_char(text, d.get("char_index")) if text else (ch or "–")
            if not text and not ch:
                shown = "–"
            t.setItem(i, 0, _item(d.get("time")))
            t.setItem(i, 1, _item(d.get("code"), RED, True))
            t.setItem(i, 2, _item(shown, INK, True, tip=f"글자: {ch}" if ch else None))
            t.setItem(i, 3, _item(_frac(d.get("char_stroke"), d.get("char_strokes"))))
            t.setItem(i, 4, _item(_frac(d.get("stroke"), d.get("strokes"))))
            t.setItem(i, 5, _item(d.get("msg"), tip=d.get("msg") or None))
            t.setItem(i, 6, _item("정확" if exact else "추정", TEAL if exact else GOLD, True))
        self.r_count.setText(f"{len(rows)}건 · 저장 위치 {self.fault_path}")
        if hasattr(self, "tabs"):
            self.tabs.setTabText(2, "로봇 오류 (획 단위)" + (f" · {len(rows)}" if rows else ""))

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
