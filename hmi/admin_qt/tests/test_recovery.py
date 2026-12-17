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


def test_menu_and_first_page(win):
    """12/17: 왼쪽 메뉴 5개, 첫 화면 '운영'에 조작·위치·복구가 다 있다"""
    names = ["운영", "현황", "콘텐츠", "설정", "기록·진단"]
    assert [win.tabs.tabText(i) for i in range(win.tabs.count())] == names == [b.text() for b in win.menu]
    page = win.tabs.currentWidget()
    assert page is win.robot_view and win.menu[0].isChecked()
    assert all(page.isAncestorOf(w) for w in (*win.btns.values(), *win.recovery.btn.values(), win.recovery.btn_reconnect,
                                              *win.recovery.btn_auth.values(), win.recovery.btn_unlock, win.recovery.table))
    assert not any(page.isAncestorOf(w) for w in (win.btn_stop, win.lb["robot"]))          # 정지·상태는 모든 화면에서 같은 자리
    win.menu[3].click()
    assert win.tabs.tabText(win.tabs.currentIndex()) == "설정" and win.menu[3].isChecked()
    assert wait(3, lambda: win.recovery.lb["state"].text() == "대기")


def test_pages_start_at_the_same_place(win):
    from PyQt5.QtCore import QPoint
    win.resize(1366, 768)
    win.show()
    at = set()
    for b in win.menu:
        b.click()
        wait(0.1)
        area = win.tabs.widget(win.tabs.currentIndex())
        head = area.inner.layout().itemAt(0).widget()
        at.add((head.mapTo(win, QPoint(0, 0)).y(), head.height(), area.viewport().width()))
    assert len(at) == 1


def test_robot_cell_tells_what_is_wrong(win, monkeypatch):
    tip = lambda: win.lb["robot"].toolTip()                        # noqa: E731 (글자는 폭에 맞춰 잘려 전체는 툴팁에)
    wait(1, lambda: win.robot_state == "idle")
    assert tip() == "준비됨" and win.btn_go.isHidden()
    win.menu[1].click()
    win.on_status("error")
    win.on_detail({"status": "error", "error": "E9 x"})
    win.refresh()
    assert tip() == "오류 — E9 x" and win.btn_go.text() == "복구 순서 보기" and "위로 올리기" in win.lb_todo.toolTip()
    win.btn_go.click()
    assert win.tabs.currentWidget() is win.robot_view
    win.on_status("idle")
    win.opened_at -= 10
    monkeypatch.setattr(win.link, "stop_ready", lambda: False)
    monkeypatch.setattr(win.link, "listeners", lambda: 0)
    win.refresh()
    assert "정지 서비스 안 보임" in tip() and "로봇 노드 꺼짐" in tip() and "비상정지" in win.lb_todo.toolTip()
    win.btn_go.click()
    assert win.diag_open() and win.diag.lb["link"].text() == win.link.name


def test_safe_stop_then_reset(win):
    wait(3, lambda: win.recovery.state == 1)
    r = win.recovery
    assert not r.btn["reset_safe_stop"].isEnabled()            # 대기일 때는 해제 버튼 꺼짐
    win.link.sim_safe_stop()
    assert wait(3, lambda: r.state == 5)
    assert wait(2, lambda: "보호정지" in win.lb["robot"].toolTip() and win.robot_cell.property("alert") == "true")
    assert r.table.rowCount() >= 1 and r.table.item(0, 2).text() == "3210"   # 알람 목록
    assert r.btn["reset_safe_stop"].isEnabled() and not r.btn["servo_on"].isEnabled()
    r.btn["reset_safe_stop"].click()
    assert wait(3, lambda: r.state == 1 and r.busy is None)
    assert wait(2, lambda: win.lb["robot"].toolTip() == "준비됨" and win.robot_cell.property("alert") == "false")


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


def test_reconnect_button_only_in_error(win):
    r = win.recovery
    wait(1, lambda: win.robot_state == "idle")
    r.refresh()
    assert not r.btn_reconnect.isEnabled()
    win.on_status("error")
    r.refresh()
    assert r.btn_reconnect.isEnabled()


def test_alarm_noise_is_not_logged(win):
    n = win.table.rowCount()
    r = win.recovery
    r.on_alarm({"level": 2, "group": 2, "code": 7171, "msg": "0"})                          # 연결할 때마다 나오는 것
    r.on_alarm({"level": 2, "group": 2, "code": 1205, "msg": "Blend", "last": True})        # 창을 켜기 전의 예전 알람
    assert win.table.rowCount() == n and r.table.rowCount() == 2
    r.on_alarm({"level": 2, "group": 2, "code": 1205, "msg": "Blend"})
    assert "거부" in win.table.item(0, 3).text()


def test_joints_and_singularity_warning(win):
    import math
    win.robot_view.on_joints([0, 0, math.radians(90), 0, math.radians(2), 0])
    assert win.robot_view.jl[2].text() == "90.0°" and "특이점" in win.robot_view.lb_warn.text()
    win.robot_view.on_joints([0, 0, math.radians(90), 0, math.radians(90), 0])
    assert win.robot_view.lb_warn.text() == ""
    win.robot_view.on_joints([-1e-9] * 6)
    assert win.robot_view.jl[0].text() == "0.0°"                  # -0.0으로 보이지 않게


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


def test_authority_buttons(win):
    r = win.recovery
    r.on_authority("pc")
    wait(1, lambda: win.robot_state == "idle")
    r.refresh()
    assert r.btn_auth["authority_give"].isEnabled() and not r.btn_auth["authority_take"].isEnabled()
    r.on_authority("pendant")
    assert "펜던트" in r.lb["auth"].text()
    assert r.btn_auth["authority_take"].isEnabled() and not r.btn_auth["authority_give"].isEnabled()


@pytest.mark.parametrize("state,key,code,after", [(9, "reset_safe_stop", 4, 8), (10, "servo_on", 5, 8), (8, "end_recovery", 7, 1)])
def test_second_kind_of_stop_goes_through_recovery(win, monkeypatch, state, key, code, after):
    r, sent = win.recovery, []
    real = win.link.robot_control
    monkeypatch.setattr(win.link, "robot_control", lambda c: (sent.append(c), real(c)))
    win.link.dsr_state = state
    assert wait(3, lambda: r.state == state)
    assert [k for k in ("reset_safe_stop", "servo_on", "end_recovery") if r.btn[k].isEnabled()] == [key]
    r.btn[key].click()
    assert wait(3, lambda: r.state == after) and sent == [code]


def test_last_fault_line_goes_away_after_recovery(win):
    r, err = win.recovery, {"status": "error", "text": "", "error": "E9 x"}
    for _ in range(2):                                             # 같은 오류가 다시 나도 다시 알린다
        win.faults.feed(err)
        win.on_status("error")
        assert not r.lb_fault.isHidden()
        win.faults.feed({"status": "busy", "text": "", "error": "E9 x"})
        win.on_status("busy")
        assert not r.lb_fault.isHidden()                           # 올리는 중에는 아직 남김
        win.faults.feed({"status": "idle", "text": "", "error": ""})
        win.on_status("idle")
        assert r.lb_fault.isHidden()


def test_unlock_waits_for_the_same_things_as_the_web(win, monkeypatch):
    r = win.recovery
    assert wait(2, lambda: win.robot_state == "idle") and r.unlock_blocker() == ""
    monkeypatch.setattr(win, "sim", False)
    monkeypatch.setattr(win, "server_ports", lambda: (True, False))
    assert "rosbridge" in r.unlock_blocker()
    monkeypatch.setattr(win, "server_ports", lambda: (True, True))
    assert r.unlock_blocker() == ""
    win.link.beat.stop()
    win.status_at -= 60
    assert "상태가 오지 않아" in r.unlock_blocker()


def test_command_log_is_in_logs_tab_with_last_line(win):
    """12/17: 명령 기록은 '기록·진단' 안. 방금 누른 명령의 결과는 맨 아래 줄에 하나만, 누르면 기록을 연다"""
    assert not win.tabs.currentWidget().isAncestorOf(win.table)
    win.add_log("home", "sent", cid="a1")
    assert "홈" in win.last_cmd.text() and "보냄" in win.last_cmd.text() and not win.last_cmd.isHidden()
    win.add_log("home", "ok", "홈 도착", cid="a1")
    assert "완료" in win.last_cmd.text() and "홈 도착" in win.last_cmd.text()
    win.last_cmd.click()
    assert win.tabs.tabText(win.tabs.currentIndex()) == "기록·진단" and win.logs.tabs.currentWidget() is win.logbox
