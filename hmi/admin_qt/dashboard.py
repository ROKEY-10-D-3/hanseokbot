"""대시보드 탭: 붓펜 사용량 · 오늘 주문/글자/오류/성공률 · 시간대별/7일/모드별 차트

숫자 계산은 summarize()(순수 함수)에서 하고, 화면은 그 결과만 그린다.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import (QGridLayout, QGroupBox, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                             QVBoxLayout, QWidget)

from .api_client import MODE_KO, REASON_KO, ApiClient, ApiError
from .charts import GOLD, INK, MUTED, RED, TEAL, BarChart, DonutChart, StatCard

PEN_REPLACE_AT: int | None = None   # 붓펜 교체 기준 횟수 (None = 미설정, 웹 config.js PEN_REPLACE_X)
PEN_WARN_RATIO = 0.8                # 이 비율부터 주황 경고

MODE_COLORS = {"name": TEAL, "word": GOLD, "star": "#7d5a9c", "portrait": "#4f6d8f"}
FINISHED = ("done", "failed", "timeout")


def parse_time(s) -> datetime | None:
    """'YYYY-MM-DD HH:MM:SS' (또는 ISO) → datetime, 못 읽으면 None"""
    if not s:
        return None
    s = str(s).strip()
    try:
        return datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        try:
            return datetime.fromisoformat(s.replace("Z", ""))
        except ValueError:
            return None


def char_count(text) -> int:
    """띄어쓰기 뺀 글자 수"""
    return len("".join(str(text or "").split()))


def summarize(write_rows: list, error_rows: list, now: datetime) -> dict:
    """기록 행들 → 대시보드 숫자. now 기준 '오늘'·'최근 7일'."""
    today = now.date()
    hourly = [0] * 24
    days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    daily = {d: 0 for d in days}
    modes = {k: 0 for k in MODE_KO}
    orders = chars = done = finished = writing = 0
    for r in write_rows or []:
        t = parse_time(r.get("created_at"))
        if t is None:
            continue
        if t.date() in daily:
            daily[t.date()] += 1
        if t.date() != today:
            continue
        orders += 1
        hourly[t.hour] += 1
        m = r.get("mode") or "?"
        modes[m] = modes.get(m, 0) + 1
        res = r.get("result")
        if res == "done":
            done += 1
            chars += char_count(r.get("text"))
        if res in FINISHED:
            finished += 1
        elif res == "writing":
            writing += 1
    errors = 0
    reasons: dict[str, int] = {}
    for r in error_rows or []:
        t = parse_time(r.get("started_at"))
        if t is not None and t.date() == today:
            errors += 1
            reasons[r.get("reason") or "?"] = reasons.get(r.get("reason") or "?", 0) + 1
    return {
        "orders": orders,
        "chars": chars,
        "done": done,
        "finished": finished,
        "failed": finished - done,
        "writing": writing,
        "errors": errors,
        "error_reasons": reasons,
        "success_rate": (done / finished) if finished else None,
        "hourly": hourly,
        "daily_labels": [f"{d.month}/{d.day}" for d in days],
        "daily": [daily[d] for d in days],
        "modes": modes,
    }


def pen_level(count: int, replace_at: int | None, warn_ratio: float = PEN_WARN_RATIO):
    """(비율 또는 None, 'ok'|'warn'|'replace'|'unset')"""
    if not replace_at or replace_at <= 0:
        return None, "unset"
    ratio = count / replace_at
    if ratio >= 1:
        return ratio, "replace"
    if ratio >= warn_ratio:
        return ratio, "warn"
    return ratio, "ok"


def ask_confirm(title: str, text: str, parent=None) -> bool:
    """예/취소 확인 창 (기본 버튼은 취소)"""
    box = QMessageBox(QMessageBox.Warning, title, text, QMessageBox.Yes | QMessageBox.Cancel, parent)
    box.button(QMessageBox.Yes).setText("예")
    box.button(QMessageBox.Cancel).setText("취소")
    box.setDefaultButton(QMessageBox.Cancel)
    return box.exec_() == QMessageBox.Yes


class DashboardPanel(QWidget):
    # 테스트에서 바꿔 끼움: panel.confirm = lambda title, text: True
    confirm = staticmethod(ask_confirm)

    def __init__(self, api: ApiClient, parent=None, pen_replace_at: int | None = None):
        super().__init__(parent)
        self.api = api
        self.pen_replace_at = pen_replace_at if pen_replace_at is not None else PEN_REPLACE_AT
        self.now = datetime.now          # 테스트에서 고정 시각으로 바꿀 수 있음
        self.summary: dict = {}
        self.pen_count: int | None = None
        self.last_error: str = ""
        self.pen_level = "unset"
        self.timer = QTimer(self, timeout=self.refresh)
        self._build()

    # ───────── 화면 ─────────
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(10)

        top = QHBoxLayout()
        head = QLabel("오늘 현황")
        head.setStyleSheet(f"font-size: 18px; font-weight: 800; color: {INK};")
        self.updated = QLabel("")
        self.updated.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        self.btn_refresh = QPushButton("새로고침")
        self.btn_refresh.clicked.connect(self.refresh)
        self.btn_reset_pen = QPushButton("붓펜 교체 (횟수 0으로)")
        self.btn_reset_pen.setProperty("kind", "primary")
        self.btn_reset_pen.clicked.connect(self.on_reset_pen)
        top.addWidget(head)
        top.addSpacing(8)
        top.addWidget(self.updated)
        top.addStretch(1)
        self.btn_record = QPushButton("작성 기록 확인 중")
        self.btn_record.setEnabled(False)
        self.btn_record.setToolTip("다음 작업부터 적용됩니다. 붓펜 횟수와 오류·조작 기록은 항상 유지합니다.")
        self.btn_record.clicked.connect(self.toggle_recording)
        top.addWidget(self.btn_record)
        top.addWidget(self.btn_refresh)
        top.addWidget(self.btn_reset_pen)
        lay.addLayout(top)

        self.banner = QLabel("")
        self.banner.setObjectName("banner")
        self.banner.setWordWrap(True)
        self.banner.setStyleSheet(f"background: #f8e1df; color: {RED}; border: 1px solid #e9b8b5; "
                                  "border-radius: 10px; padding: 8px 12px; font-weight: 600;")
        self.banner.hide()
        lay.addWidget(self.banner)

        cards = QHBoxLayout()
        cards.setSpacing(10)
        self.card_pen = StatCard("붓펜 사용", "–", "")
        self.card_orders = StatCard("오늘 주문 (고객 수)", "–", "")
        self.card_chars = StatCard("오늘 쓴 글자", "–", "완료된 주문의 글자 수 (띄어쓰기 제외)")
        self.card_errors = StatCard("오늘 오류", "–", "")
        self.card_rate = StatCard("오늘 성공률", "–", "")
        for c in (self.card_pen, self.card_orders, self.card_chars, self.card_errors, self.card_rate):
            cards.addWidget(c, 1)
        lay.addLayout(cards)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(4)
        self.chart_hourly = BarChart()
        self.chart_daily = BarChart()
        self.chart_modes = DonutChart()
        self.chart_modes.center_caption = "오늘 주문"
        grid.addWidget(self._box("오늘 시간대별 주문", self.chart_hourly), 0, 0)
        grid.addWidget(self._box("최근 7일 주문", self.chart_daily), 1, 0)
        grid.addWidget(self._box("오늘 모드별 주문", self.chart_modes), 0, 1, 2, 1)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 2)
        lay.addLayout(grid, 1)

    @staticmethod
    def _box(title: str, w: QWidget) -> QGroupBox:
        g = QGroupBox(title)
        v = QVBoxLayout(g)
        v.setContentsMargins(6, 10, 6, 4)
        v.addWidget(w)
        return g

    def set_auto_refresh(self, ms: int | None):
        """ms마다 새로고침 (None/0이면 멈춤)"""
        if ms:
            self.timer.start(int(ms))
        else:
            self.timer.stop()

    # ───────── 자료 ─────────
    def refresh(self):
        try:
            stats = self.api.stats() or {}
            writes = self.api.logs("write", 2000)
            errors = self.api.logs("error", 2000)
        except ApiError as e:
            self.show_error(str(e))
            return False
        try:
            lock = self.api.lock() or {}
        except ApiError:
            lock = {}
        self.last_error = ""
        self.banner.hide()
        self.show_recording(stats.get("recording"))
        now = self.now()
        self.summary = summarize(writes, errors, now)
        pen = stats.get("pen") or {}
        self.pen_count = int(pen.get("count") or 0)
        self._render(self.summary, pen, lock, now)
        self.updated.setText(f"{now:%H:%M:%S} 갱신")
        return True

    def show_error(self, msg: str):
        self.show_recording(None)
        self.last_error = msg
        self.banner.setText(f"서버에 연결할 수 없음: {msg}")
        self.banner.show()

    def _render(self, s: dict, pen: dict, lock: dict, now: datetime):
        # 붓펜
        cnt = int(pen.get("count") or 0)
        ratio, level = pen_level(cnt, self.pen_replace_at)
        reset_at = pen.get("reset_at")
        since = f"마지막 교체 {str(reset_at)[:16]}" if reset_at else "교체 기록 없음"
        if level == "unset":
            self.card_pen.set_value(f"{cnt}회", f"교체 기준 미설정 · {since}")
            self.card_pen.set_accent(INK)
            self.card_pen.set_progress(None)
        else:
            col = {"ok": TEAL, "warn": GOLD, "replace": RED}[level]
            tail = {"ok": "", "warn": " · 곧 교체", "replace": " · 교체하세요"}[level]
            self.card_pen.set_value(f"{cnt} / {self.pen_replace_at}",
                                    f"{ratio * 100:.0f}% 사용{tail}\n{since}")
            self.card_pen.set_accent(col)
            self.card_pen.set_progress(ratio)
        self.pen_level = level

        self.card_orders.set_value(f"{s['orders']}명",
                                   f"완료 {s['done']} · 실패 {s['failed']}" + (f" · 작성 중 {s['writing']}" if s["writing"] else ""))
        self.card_chars.set_value(f"{s['chars']}자")

        if s["errors"]:
            top = max(s["error_reasons"].items(), key=lambda kv: kv[1])[0]
            sub = f"가장 많음: {REASON_KO.get(top, top)}"
        else:
            sub = "오류 없음"
        if lock.get("locked"):
            sub = f"지금 잠금 중 ({REASON_KO.get(lock.get('reason'), lock.get('reason') or '?')})"
        self.card_errors.set_value(f"{s['errors']}건", sub)
        self.card_errors.set_accent(RED if s["errors"] or lock.get("locked") else INK)

        rate = s["success_rate"]
        if rate is None:
            self.card_rate.set_value("–", "끝난 주문 없음")
            self.card_rate.set_accent(INK)
            self.card_rate.set_progress(None)
        else:
            self.card_rate.set_value(f"{rate * 100:.0f}%", f"완료 {s['done']} / 끝난 주문 {s['finished']}")
            self.card_rate.set_accent(TEAL if rate >= 0.9 else GOLD if rate >= 0.7 else RED)
            self.card_rate.set_progress(rate)

        self.chart_hourly.set_data([str(h) for h in range(24)], s["hourly"], highlight_index=now.hour, unit="건")
        self.chart_daily.set_data(s["daily_labels"], s["daily"], highlight_index=6, unit="건")
        self.chart_modes.set_data([(MODE_KO.get(k, k), v, MODE_COLORS.get(k, MUTED))
                                   for k, v in s["modes"].items() if v > 0])

    def show_recording(self, enabled):
        self.recording = enabled
        self.btn_record.setEnabled(isinstance(enabled, bool))
        self.btn_record.setText("작성 기록 확인 불가" if enabled is None else
                                "시연 · 작성 기록 ON" if enabled else "연습 · 작성 기록 OFF")
        self.btn_record.setStyleSheet("color: #a33825; font-weight: bold" if enabled is False else "")

    def toggle_recording(self):
        target = not self.recording
        action = "저장합니다" if target else "저장하지 않습니다"
        if not self.confirm("작성 기록 변경", f"다음 작업부터 작성 문구와 통계를 {action}.\n"
                            "다시 변경할 때까지 유지됩니다. 붓펜 횟수와 오류·조작 기록은 계속 남습니다."):
            return
        try:
            self.show_recording(self.api.set_recording(target)["enabled"])
        except ApiError as e:
            self.show_error(str(e))

    # ───────── 붓펜 교체 ─────────
    def on_reset_pen(self):
        cnt = "?" if self.pen_count is None else self.pen_count
        if not self.confirm("붓펜 교체", f"붓펜을 새것으로 바꿨나요?\n사용 횟수 {cnt}회를 0으로 되돌립니다."):
            return False
        try:
            self.api.reset_pen()
        except ApiError as e:
            self.show_error(str(e))
            return False
        self.refresh()
        return True
