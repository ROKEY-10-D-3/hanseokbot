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
    assert [win.tabs.tabText(i) for i in range(win.tabs.count())] == ["운영", "복구", "작업면 보정", "진단"]
    assert wait(3, lambda: win.lb["dsr"].text() == "대기")


def test_safe_stop_then_reset(win):
    wait(3, lambda: win.recovery.state == 1)
    r = win.recovery
    assert not r.btn["reset_safe_stop"].isEnabled()            # 대기일 때는 해제 버튼 꺼짐
    win.link.sim_safe_stop()
    assert wait(3, lambda: r.state == 5)
    assert wait(2, lambda: win.tabs.tabText(1) == "복구 ⚠" and "보호정지" in win.lb["dsr"].text())
    assert r.table.rowCount() >= 1 and r.table.item(0, 2).text() == "3210"   # 알람 목록
    assert r.btn["reset_safe_stop"].isEnabled() and not r.btn["servo_on"].isEnabled()
    r.btn["reset_safe_stop"].click()
    assert wait(3, lambda: r.state == 1 and r.busy is None)
    assert wait(2, lambda: win.tabs.tabText(1) == "복구")


def test_emergency_stop_not_releasable(win):
    r = win.recovery
    r.on_robot({"state": 6, "mode": 1, "pos": None})
    assert not any(r.btn[k].isEnabled() for k in ("reset_safe_stop", "servo_on"))
    assert "펜던트" in r.lb_hint.text()


def test_diag_rows(win):
    win.diag.next_at = 0
    win.diag.refresh()
    assert win.diag.lb["node"].text() == "1개"
    assert win.diag.lb["stop"].text() == "보임"
    assert win.diag.lb["version"].text() != "-"
