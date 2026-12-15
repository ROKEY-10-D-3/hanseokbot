"""대시보드·콘텐츠·기록 탭 + 차트 (네트워크 없이 FakeApi로)

  cd hmi && QT_QPA_PLATFORM=offscreen python3 -m pytest -q admin_qt/tests/test_dashboard_content_logs.py
"""
import json
import os
from datetime import datetime

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PyQt5.QtWidgets")

from admin_qt import api_client, charts, content, dashboard, logs_tab  # noqa: E402
from admin_qt.api_client import ApiError  # noqa: E402

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
NOW = datetime(2026, 12, 15, 14, 30, 0)

WRITES = [
    {"id": 6, "created_at": "2026-12-15 14:05:00", "mode": "name", "text": "김철수", "result": "writing", "detail": "", "ended_at": None},
    {"id": 5, "created_at": "2026-12-15 13:10:00", "mode": "word", "text": "사랑 해", "result": "failed", "detail": "붓 낙하", "ended_at": "2026-12-15 13:11:00"},
    {"id": 4, "created_at": "2026-12-15 13:00:00", "mode": "star", "text": "지민", "result": "done", "detail": "", "ended_at": "2026-12-15 13:01:00"},
    {"id": 3, "created_at": "2026-12-15 09:00:00", "mode": "name", "text": "홍 길동", "result": "done", "detail": "", "ended_at": "2026-12-15 09:02:00"},
    {"id": 2, "created_at": "2026-12-12 10:00:00", "mode": "portrait", "text": "행복", "result": "timeout", "detail": "", "ended_at": "2026-12-12 10:09:00"},
    {"id": 1, "created_at": "2026-11-01 10:00:00", "mode": "word", "text": "꿈", "result": "done", "detail": "", "ended_at": "2026-11-01 10:01:00"},
]
ERRORS = [
    {"id": 3, "started_at": "2026-12-15 13:10:30", "reason": "pen_drop", "detail": "", "ended_at": None},
    {"id": 2, "started_at": "2026-12-15 08:00:00", "reason": "network", "detail": "rosbridge", "ended_at": "2026-12-15 08:05:00"},
    {"id": 1, "started_at": "2026-12-14 08:00:00", "reason": "network", "detail": "", "ended_at": "2026-12-14 08:01:00"},
]


class FakeApi:
    """ApiClient와 같은 메서드 이름. fail=True면 모든 호출이 ApiError"""

    def __init__(self, fail=False):
        self.fail = fail
        self.calls = []
        self.pen_count = 85
        self.recording = True
        self.writes = [dict(r) for r in WRITES]
        self.errors = [dict(r) for r in ERRORS]
        self.rows = {
            "phrases": [{"id": 1, "text": "사랑", "roman": "sa-rang", "meaning": "Love", "proverb": "", "proverb_en": "",
                         "kind": "속담", "sort": 0}],
            "stars": [{"id": 1, "tab": "idol", "grp": "BTS", "name_ko": "지민", "name_en": "Jimin", "sort": 0}],
            "exceptions": [{"id": 1, "ch": "똠"}],
        }
        self.next_id = 100

    def _c(self, name, *a):
        self.calls.append((name,) + a)
        if self.fail:
            raise ApiError("서버가 꺼져 있음 (연결 거부: http://test)")

    def health(self):
        return not self.fail

    def stats(self):
        self._c("stats")
        return {"today": 2, "pen": {"count": self.pen_count, "reset_at": None}, "recording": self.recording}

    def set_recording(self, enabled):
        self._c("set_recording", enabled)
        self.recording = enabled
        return {"enabled": enabled}

    def pen(self):
        self._c("pen")
        return {"count": self.pen_count, "reset_at": None}

    def reset_pen(self):
        self._c("reset_pen")
        self.pen_count = 0
        return {"count": 0, "reset_at": "2026-12-15 14:30:00"}

    def logs(self, kind, limit=2000):
        self._c("logs", kind, limit)
        return list(self.errors if kind == "error" else self.writes)

    def logs_csv(self):
        self._c("logs_csv")
        return "﻿번호,시각\n1,x\n".encode("utf-8")

    def lock(self):
        self._c("lock")
        return {"locked": True, "reason": "pen_drop", "detail": "", "since": "2026-12-15 13:10:30", "error_id": 3}

    def release_lock(self):
        self._c("release_lock")
        return {"locked": False}

    # 목록 공통
    def _list(self, key):
        self._c(key)
        return [dict(r) for r in self.rows[key]]

    def _add(self, key, d):
        self._c("add_" + key, d)
        self.next_id += 1
        self.rows[key].append(dict(d, id=self.next_id))
        return {"id": self.next_id}

    def _update(self, key, rid, d):
        self._c("update_" + key, rid, d)
        for r in self.rows[key]:
            if r["id"] == rid:
                r.update(d)
        return {"ok": True}

    def _delete(self, key, rid):
        self._c("delete_" + key, rid)
        self.rows[key] = [r for r in self.rows[key] if r["id"] != rid]
        return {"ok": True}

    def phrases(self):
        return self._list("phrases")

    def add_phrase(self, d):
        return self._add("phrases", d)

    def update_phrase(self, rid, d):
        return self._update("phrases", rid, d)

    def delete_phrase(self, rid):
        return self._delete("phrases", rid)

    def stars(self):
        return self._list("stars")

    def add_star(self, d):
        return self._add("stars", d)

    def update_star(self, rid, d):
        return self._update("stars", rid, d)

    def delete_star(self, rid):
        return self._delete("stars", rid)

    def exceptions(self):
        return self._list("exceptions")

    def add_exception(self, ch):
        if len(ch) != 1:
            raise ApiError("서버 오류 400: 예외 글자는 한 글자씩 추가합니다", 400)
        return self._add("exceptions", {"ch": ch})

    def delete_exception(self, rid):
        return self._delete("exceptions", rid)


def called(api, name):
    return [c for c in api.calls if c[0] == name]


# ───────── api_client ─────────
def test_api_client_connection_refused_is_korean_error():
    api = api_client.ApiClient("http://127.0.0.1:9", timeout=0.5)
    assert api.health() is False
    with pytest.raises(ApiError) as e:
        api.stats()
    assert "서버" in str(e.value)


def test_api_client_methods_match_fake():
    names = [n for n in dir(api_client.ApiClient) if not n.startswith("_")]
    missing = [n for n in names if not hasattr(FakeApi, n) and n not in ("base", "timeout")]
    assert missing == []


# ───────── summarize ─────────
def test_summarize_numbers():
    s = dashboard.summarize(WRITES, ERRORS, NOW)
    assert s["orders"] == 4                  # 오늘 행 4개 (작성 중 포함)
    assert s["done"] == 2 and s["finished"] == 3 and s["failed"] == 1 and s["writing"] == 1
    assert s["chars"] == len("지민") + len("홍길동")  # 완료 건만, 띄어쓰기 빼고
    assert s["errors"] == 2
    assert s["error_reasons"] == {"pen_drop": 1, "network": 1}
    assert s["success_rate"] == pytest.approx(2 / 3)
    assert s["hourly"][13] == 2 and s["hourly"][9] == 1 and s["hourly"][14] == 1 and sum(s["hourly"]) == 4
    assert s["daily_labels"][0] == "12/9" and s["daily_labels"][-1] == "12/15"
    assert s["daily"][-1] == 4 and s["daily"][3] == 1 and sum(s["daily"]) == 5   # 11/1은 7일 밖
    assert s["modes"]["name"] == 2 and s["modes"]["word"] == 1 and s["modes"]["star"] == 1 and s["modes"]["portrait"] == 0


def test_summarize_empty_and_bad_rows():
    s = dashboard.summarize([{"created_at": "엉망"}, {}], [], NOW)
    assert s["orders"] == 0 and s["success_rate"] is None and sum(s["daily"]) == 0


def test_pen_level():
    assert dashboard.pen_level(10, None) == (None, "unset")
    assert dashboard.pen_level(50, 100) == (0.5, "ok")
    assert dashboard.pen_level(80, 100)[1] == "warn"
    assert dashboard.pen_level(100, 100)[1] == "replace"
    assert dashboard.pen_level(130, 100)[1] == "replace"


# ───────── DashboardPanel ─────────
def make_dash(api, pen=100):
    p = dashboard.DashboardPanel(api, pen_replace_at=pen)
    p.now = lambda: NOW
    p.resize(1300, 800)
    return p


def test_recording_setting_requires_confirmation():
    api = FakeApi()
    p = make_dash(api)
    p.refresh()
    p.confirm = lambda *_: False
    p.btn_record.click()
    assert api.recording
    p.confirm = lambda *_: True
    p.btn_record.click()
    assert not api.recording and "OFF" in p.btn_record.text()
    p.btn_record.click()
    assert api.recording and "ON" in p.btn_record.text()


def test_dashboard_renders_with_data():
    api = FakeApi()
    p = make_dash(api)
    assert p.refresh() is True
    assert p.banner.isHidden()
    assert p.card_orders.value() == "4명"
    assert p.card_chars.value() == "5자"
    assert p.card_errors.value() == "2건"
    assert "잠금 중" in p.card_errors.sub_label.text()
    assert p.card_rate.value() == "67%"
    assert p.card_pen.value() == "85 / 100" and p.pen_level == "warn"
    assert p.chart_hourly.highlight_index == 14 and p.chart_hourly.values[13] == 2
    assert p.chart_daily.labels[-1] == "12/15"
    assert {name for name, _, _ in p.chart_modes.items} == {"이름", "원하는 글자", "K-스타"}
    assert not p.grab().isNull()


def test_dashboard_pen_replace_and_unset():
    api = FakeApi()
    api.pen_count = 120
    p = make_dash(api, pen=100)
    p.refresh()
    assert p.pen_level == "replace" and "교체하세요" in p.card_pen.sub_label.text()
    p2 = make_dash(api, pen=None)
    p2.refresh()
    assert p2.pen_level == "unset" and p2.card_pen.value() == "120회" and p2.card_pen.progress.isHidden()


def test_dashboard_server_down_shows_banner():
    api = FakeApi(fail=True)
    p = make_dash(api)
    assert p.refresh() is False
    assert not p.banner.isHidden()
    assert p.banner.text().startswith("서버에 연결할 수 없음:")
    assert not p.grab().isNull()
    # 다시 살아나면 띠가 사라짐
    api.fail = False
    assert p.refresh() is True and p.banner.isHidden()


def test_dashboard_pen_reset_confirm():
    api = FakeApi()
    p = make_dash(api)
    p.refresh()
    asked = []
    p.confirm = lambda title, text: asked.append(text) or False
    assert p.on_reset_pen() is False
    assert called(api, "reset_pen") == [] and asked
    p.confirm = lambda title, text: True
    assert p.on_reset_pen() is True
    assert len(called(api, "reset_pen")) == 1
    assert p.pen_count == 0 and p.card_pen.value() == "0 / 100"


def test_dashboard_pen_reset_failure_shows_banner():
    api = FakeApi()
    p = make_dash(api)
    p.refresh()
    p.confirm = lambda title, text: True
    api.fail = True
    assert p.on_reset_pen() is False and not p.banner.isHidden()


# ───────── ContentPanel ─────────
def test_content_add_edit_delete_phrase():
    api = FakeApi()
    p = content.ContentPanel(api)
    assert p.refresh() is True
    t = p.phrases
    assert t.table.rowCount() == 1 and t.table.item(0, 1).text() == "사랑"
    # 취소하면 아무것도 안 함
    p.form = lambda title, fields, initial: None
    assert t.on_add() is False and called(api, "add_phrases") == []
    # 추가
    seen = {}
    p.form = lambda title, fields, initial: seen.update(initial) or {**initial, "text": "행복", "kind": "사자성어"}
    assert t.on_add() is True
    assert seen["kind"] == "속담" and seen["sort"] == 1       # 기본값: 첫 종류, 다음 순서
    assert t.table.rowCount() == 2 and t.selected()["text"] == "행복"
    # 수정 (선택된 행)
    p.form = lambda title, fields, initial: {**initial, "meaning": "Happiness"}
    assert t.on_edit() is True
    assert called(api, "update_phrases")[0][1] == 101
    # 삭제: 확인 아니오 → 그대로, 예 → 지움
    p.confirm = lambda title, text: False
    assert t.on_delete() is False and t.table.rowCount() == 2
    p.confirm = lambda title, text: True
    t.select_id(101)
    assert t.on_delete() is True
    assert t.table.rowCount() == 1 and called(api, "delete_phrases") == [("delete_phrases", 101)]
    assert "지움" in p.status.text()


def test_content_star_tab_shown_in_korean_and_search():
    api = FakeApi()
    p = content.ContentPanel(api)
    p.refresh()
    assert p.stars.table.item(0, 1).text() == "아이돌"
    p.form = lambda title, fields, initial: {**initial, "name_ko": "뷔", "tab": "drama"}
    assert p.stars.on_add() is True
    assert api.rows["stars"][-1]["tab"] == "drama"
    p.stars.search.setText("뷔")
    assert p.stars.table.rowCount() == 1 and "전체 2" in p.stars.count.text()


def test_content_exception_add_error_and_delete():
    api = FakeApi()
    p = content.ContentPanel(api)
    p.refresh()
    t = p.exceptions
    assert t.btn_edit.isHidden()
    p.form = lambda title, fields, initial: {"ch": "가나"}
    assert t.on_add() is False
    assert "한 글자" in p.status.text()
    p.form = lambda title, fields, initial: {"ch": "뷁"}
    assert t.on_add() is True and t.table.rowCount() == 2
    p.confirm = lambda title, text: True
    t.select_id(1)
    assert t.on_delete() is True and [r["ch"] for r in api.rows["exceptions"]] == ["뷁"]


def test_content_server_down_status():
    p = content.ContentPanel(FakeApi(fail=True))
    assert p.refresh() is False
    assert "서버" in p.status.text()


def test_form_dialog_values_and_required():
    d = content.FormDialog("t", content.STAR_SPEC.fields, {"tab": "character", "name_ko": "", "sort": 3})
    v = d.values()
    assert v["tab"] == "character" and v["sort"] == 3
    d._ok()
    assert "한글 이름" in d.msg.text() and d.result() != QtWidgets.QDialog.Accepted


# ───────── LogsPanel ─────────
def make_logs(api, tmp_path):
    p = logs_tab.LogsPanel(api, tmp_path / "logs")
    p.now = lambda: NOW
    return p


def test_reset_view_keeps_active_and_new_records(tmp_path):
    api = FakeApi()
    p = make_logs(api, tmp_path)
    p.f_date.setCurrentIndex(p.f_date.findData("all"))
    p.add_robot_fault({"msg": "before"})
    original = p.fault_path.read_bytes()
    p.btn_reset.click()
    assert p.fault_path.read_bytes() == original
    assert [r["id"] for r in p.filtered_writes()] == [6]
    assert p.t_errors.rowCount() == 1 and p.t_faults.rowCount() == 0
    api.writes.insert(0, dict(api.writes[1], id=7))
    p.add_robot_fault({"msg": "after"})
    assert p.refresh()
    assert p.t_writes.rowCount() == 2 and p.t_faults.rowCount() == 1
    p.btn_reset.click()
    assert p.t_writes.rowCount() == 7 and p.t_errors.rowCount() == 3 and p.t_faults.rowCount() == 2


def test_logs_filters(tmp_path):
    api = FakeApi()
    p = make_logs(api, tmp_path)
    assert p.refresh() is True
    p.f_date.setCurrentIndex(p.f_date.findData("all"))
    assert p.t_writes.rowCount() == 6
    p.f_date.setCurrentIndex(p.f_date.findData("today"))
    assert p.t_writes.rowCount() == 4
    p.f_date.setCurrentIndex(p.f_date.findData("7d"))
    assert p.t_writes.rowCount() == 5
    p.f_mode.setCurrentIndex(p.f_mode.findData("name"))
    assert p.t_writes.rowCount() == 2
    assert p.t_writes.item(0, 1).text() == "이름"
    p.f_result.setCurrentIndex(p.f_result.findData("done"))
    assert p.t_writes.rowCount() == 1 and p.t_writes.item(0, 3).text() == "완료"
    p.f_mode.setCurrentIndex(0)
    p.f_result.setCurrentIndex(0)
    p.f_query.setText("사랑")
    assert p.t_writes.rowCount() == 1 and p.t_writes.item(0, 3).text() == "실패"
    assert "전체 6건" in p.w_count.text()
    # 오류 기록
    assert p.t_errors.rowCount() == 3
    assert p.t_errors.item(0, 1).text() == "붓펜 낙하" and p.t_errors.item(0, 3).text() == "잠금 중"
    assert p.t_errors.item(1, 1).text() == "로봇 통신 끊김" and p.t_errors.item(1, 4).text() == "5분"


def test_filter_writes_pure():
    assert len(logs_tab.filter_writes(WRITES, "today", None, None, "", NOW)) == 4
    assert len(logs_tab.filter_writes(WRITES, "all", "word", None, "", NOW)) == 2
    assert len(logs_tab.filter_writes(WRITES, "all", None, None, "붓", NOW)) == 1   # 상세도 찾음


def test_mark_char():
    assert logs_tab.mark_char("사랑해 대한민국", 3) == "사랑해 [대]한민국"
    assert logs_tab.mark_char("사랑", None) == "사랑"
    assert logs_tab.mark_char("사랑", 9) == "사랑"


def test_robot_fault_jsonl_and_reload(tmp_path):
    api = FakeApi()
    p = make_logs(api, tmp_path)
    assert p.t_faults.rowCount() == 0
    p.add_robot_fault(dict(time="2026-12-15 12:00:00", code="E1", msg="충돌", text="사랑해 대한민국", char="대",
                           char_index=3, char_stroke=2, char_strokes=5, stroke=7, strokes=12, exact=True))
    p.add_robot_fault(dict(time="2026-12-15 12:05:00", code="E2", msg="보호 정지", text="행복", char=None,
                           char_index=None, char_stroke=None, char_strokes=None, stroke=None, strokes=9, exact=False))
    f = tmp_path / "logs" / "robot_faults.jsonl"
    lines = f.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2 and json.loads(lines[0])["char"] == "대"
    t = p.t_faults
    assert t.item(0, 1).text() == "E2"          # 최근 것이 위
    assert t.item(1, 2).text() == "사랑해 [대]한민국"
    assert t.item(1, 3).text() == "2/5" and t.item(1, 4).text() == "7/12" and t.item(1, 6).text() == "정확"
    assert t.item(0, 3).text() == "–" and t.item(0, 4).text() == "?/9" and t.item(0, 6).text() == "추정"
    # 깨진 줄은 건너뛰고 다시 읽음
    with open(f, "a", encoding="utf-8") as fh:
        fh.write("{깨진 줄\n")
    p2 = make_logs(api, tmp_path)
    assert p2.t_faults.rowCount() == 2 and p2.t_faults.item(0, 1).text() == "E2"


def test_robot_fault_reload_keeps_last_200(tmp_path):
    d = tmp_path / "logs"
    d.mkdir()
    with open(d / "robot_faults.jsonl", "w", encoding="utf-8") as fh:
        for i in range(250):
            fh.write(json.dumps({"time": str(i), "code": f"E{i}", "exact": True}) + "\n")
    p = make_logs(FakeApi(), tmp_path)
    assert p.t_faults.rowCount() == 200 and p.t_faults.item(0, 1).text() == "E249"


def test_robot_fault_signal_queued(tmp_path):
    p = make_logs(FakeApi(), tmp_path)
    p.robot_fault.emit({"time": "t", "code": "SIG", "exact": False})
    APP.processEvents()
    assert p.t_faults.item(0, 1).text() == "SIG"


def test_logs_csv_export_and_folder(tmp_path):
    api = FakeApi()
    p = make_logs(api, tmp_path)
    p.save_dialog = lambda parent, name: None
    assert p.export_csv() is False and called(api, "logs_csv") == []
    out = tmp_path / "out.csv"
    p.save_dialog = lambda parent, name: str(out)
    assert p.export_csv() is True
    assert out.read_bytes().startswith("﻿".encode("utf-8"))
    opened = []
    p.open_folder = lambda path: opened.append(path)
    p.on_open_folder()
    assert opened == [tmp_path / "logs"]


def test_logs_server_down(tmp_path):
    p = make_logs(FakeApi(fail=True), tmp_path)
    assert p.refresh() is False and "서버에 연결할 수 없음" in p.status.text()
    p.save_dialog = lambda parent, name: str(tmp_path / "x.csv")
    assert p.export_csv() is False and not (tmp_path / "x.csv").exists()


# ───────── charts ─────────
@pytest.mark.parametrize("filled", [True, False])
def test_charts_render(filled):
    bar = charts.BarChart(title="막대")
    donut = charts.DonutChart(title="도넛")
    spark = charts.Sparkline()
    card = charts.StatCard("붓펜", "3", "설명", accent=charts.RED)
    if filled:
        bar.set_data([str(h) for h in range(24)], [h % 5 for h in range(24)], highlight_index=3, unit="건")
        donut.set_data([("이름", 3, charts.TEAL), ("K-스타", 1, charts.GOLD), ("빈것", 0, charts.MUTED)])
        spark.set_data([1, 3, 2, 5])
        card.set_progress(0.85)
    else:
        bar.set_data([], [])
        donut.set_data([])
    for w, size in ((bar, (500, 220)), (donut, (420, 240)), (spark, (120, 30)), (card, (240, 130))):
        w.resize(*size)
        img = w.grab()
        assert not img.isNull() and img.width() == size[0]
    assert donut.total() == (4 if filled else 0)
    assert card.progress.isHidden() is (not filled)


def test_bar_chart_narrow_does_not_crash():
    bar = charts.BarChart()
    bar.set_data([f"{i}일" for i in range(60)], list(range(60)), highlight_index=59)
    bar.resize(120, 60)
    assert not bar.grab().isNull()


def test_nice_max():
    assert charts.nice_max(0) == 1
    assert charts.nice_max(7) == 10
    assert charts.nice_max(12) == 20
    assert charts.nice_max(1) == 1
