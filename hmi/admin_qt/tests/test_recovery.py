"""복구·진단 탭 (시뮬레이션 링크, ROS 없이)

  cd hmi && QT_QPA_PLATFORM=offscreen python3 -m pytest -q admin_qt/tests/test_recovery.py
"""
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("HANSEOKBOT_LOG_DIR", "/tmp/hanseokbot_test_log")
QtWidgets = pytest.importorskip("PyQt5.QtWidgets")

from admin_qt import app as appmod  # noqa: E402
from admin_qt.links import SimLink  # noqa: E402

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def wait(sec, until=None):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        APP.processEvents()
        if until and until():
            return True
        time.sleep(0.01)
    return bool(until and until())


@pytest.fixture
def win():
    w = appmod.AdminWindow(SimLink(speed=20), sim=True)
    w.confirm_hook = lambda label: True
    wait(0.3)
    yield w
    w.close()


def test_tabs_and_dsr_card(win):
    assert [win.tabs.tabText(i) for i in range(win.tabs.count())] == ["대시보드", "로봇", "복구", "작업면·설정", "콘텐츠", "기록", "진단"]
    assert not win.tabs.isTabVisible(win.tabs.indexOf(win.diag))          # 진단은 개발자 모드에서만
    assert wait(3, lambda: win.lb["dsr"].text() == "대기")


def test_safe_stop_then_reset(win):
    wait(3, lambda: win.recovery.state == 1)
    r = win.recovery
    assert not r.btn["reset_safe_stop"].isEnabled()            # 대기일 때는 해제 버튼 꺼짐
    win.link.sim_safe_stop()
    assert wait(3, lambda: r.state == 5)
    assert wait(2, lambda: win.tabs.tabText(win.tabs.indexOf(win.recovery)) == "복구 ⚠" and "보호정지" in win.lb["dsr"].text())
    assert r.table.rowCount() >= 1 and r.table.item(0, 2).text() == "3210"   # 알람 목록
    assert r.btn["reset_safe_stop"].isEnabled() and not r.btn["servo_on"].isEnabled()
    r.btn["reset_safe_stop"].click()
    assert wait(3, lambda: r.state == 1 and r.busy is None)
    assert wait(2, lambda: win.tabs.tabText(win.tabs.indexOf(win.recovery)) == "복구")


def test_emergency_stop_not_releasable(win):
    r = win.recovery
    r.on_robot({"state": 6, "mode": 1, "pos": None})
    assert not any(r.btn[k].isEnabled() for k in ("reset_safe_stop", "servo_on"))
    assert "펜던트" in r.lb_hint.text()


def test_group_only_consecutive_identical_alarms(win):
    r = win.recovery
    alarm = dict(level=2, group=1, code=42, msg="test")
    r.on_alarm(alarm)
    r.on_alarm(alarm)
    assert r.table.rowCount() == 1 and "2회" in r.table.item(0, 0).text()
    r.on_alarm(dict(alarm, level=3))
    assert r.table.rowCount() == 2


def test_diag_rows(win):
    win.diag.next_at = 0
    win.diag.refresh()
    assert win.diag.lb["node"].text() == "1개"
    assert win.diag.lb["stop"].text() == "보임"
    assert win.diag.lb["version"].text() != "-"


def test_dev_mode_shows_options_and_diag(win):
    assert win.options.isHidden() and not win.tabs.isTabVisible(win.tabs.indexOf(win.diag))
    win.set_dev(True)
    assert not win.options.isHidden() and win.tabs.isTabVisible(win.tabs.indexOf(win.diag))
    win.set_dev(False)
    assert win.options.isHidden()


def test_joints_and_singularity_warning(win):
    import math
    win.robot_view.on_joints([0, 0, math.radians(90), 0, math.radians(2), 0])
    assert win.robot_view.jl[2].text().strip() == "90.0" and "특이점" in win.robot_view.lb_warn.text()
    win.robot_view.on_joints([0, 0, math.radians(90), 0, math.radians(90), 0])
    assert win.robot_view.lb_warn.text() == ""


def test_stroke_fault_goes_to_logs(win, tmp_path):
    from admin_qt import faults as F
    n = F.stroke_counts("사랑해")
    win.faults.feed({"status": "writing", "text": "사랑해", "stroke": 6, "strokes": sum(n), "chars": 1, "error": ""})
    win.faults.feed({"status": "error", "text": "", "error": "E9 획 끝 들기: 목표에서 10 mm 떨어져 멈춤"})
    wait(0.2)
    rows = [win.table.item(r, 3).text() for r in range(win.table.rowCount())]
    assert any("'랑' 3/6획" in r for r in rows)


def test_fault_after_writing_is_not_guessed():                 # PR #20 6차 QA: 다 쓴 뒤(홈 가는 중) 정지
    from admin_qt import faults as F
    got = []
    t = F.FaultTracker(got.append)
    t.feed({"status": "writing", "text": "봇", "stroke": 3, "strokes": 3, "chars": 1, "error": ""})
    t.feed({"status": "error", "text": "", "stroke": 0, "error": "E17 관리자 정지"})
    assert got[0]["after_write"] and got[0]["char_stroke"] is None
    assert F.describe(got[0]) == "'봇' 쓰기 끝난 뒤 — E17 관리자 정지"


def test_fault_guess_skips_char_stroke_when_counts_differ():   # 글자 데이터 8획 ≠ 노드 계획 3획 → 글자 안 획은 모름
    from admin_qt import faults as F
    got = []
    t = F.FaultTracker(got.append)
    t.feed({"status": "writing", "text": "봇", "stroke": 1, "strokes": 99, "chars": 0, "error": ""})
    t.feed({"status": "error", "text": "", "error": "E9 x"})
    f = got[0]
    assert f["char"] == "봇" and f["char_stroke"] is None and f["stroke"] == 2
    assert F.describe(f) == "'봇' (전체 2/99) — E9 x (추정)"
