"""시뮬레이션 링크로 화면 동작 확인 (ROS 없이, 화면 없이: QT_QPA_PLATFORM=offscreen)

  cd hmi && QT_QPA_PLATFORM=offscreen python3 -m pytest -q admin_qt/tests
"""
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("HANSEOKBOT_LOG_DIR", "/tmp/hanseokbot_test_log")
QtWidgets = pytest.importorskip("PyQt5.QtWidgets")

from admin_qt import app as appmod, config  # noqa: E402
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


def rows(w):
    return [[w.table.item(r, c).text() for c in range(4)] for r in range(w.table.rowCount())]


@pytest.fixture
def win(monkeypatch):
    monkeypatch.setattr(appmod, "confirm", lambda *a: True)   # 확인 창은 '예'
    link = SimLink(speed=20)
    w = appmod.AdminWindow(link, sim=True)
    wait(0.1)
    yield w
    w.tick.stop()
    w.close()


def test_reset_command_view(win):
    win.add_log("info", "info", "old")
    win.btn_log_reset.click()
    assert win.table.isRowHidden(0)
    win.add_log("info", "info", "new")
    assert not win.table.isRowHidden(0) and win.table.isRowHidden(1)
    win.btn_log_reset.click()
    assert not win.table.isRowHidden(1)


def test_command_ok_and_busy_blocks(win):
    win.send("home")
    assert win.pending and not win.btns["lift"].isEnabled()
    assert win.btns["pause"].isEnabled()                       # 일시정지는 언제나
    assert wait(1, lambda: win.robot_state == "busy")
    assert wait(2, lambda: win.pending is None)
    assert rows(win)[0][2] == "완료"
    assert wait(1.5, lambda: win.btns["lift"].isEnabled())


def test_writing_blocks_motion(win):
    win.link.sim_writing()
    assert wait(1, lambda: win.robot_state == "writing")
    assert not win.btns["home"].isEnabled() and not win.btns["resume"].isEnabled()
    win.send("home")                                           # 버튼을 우회해도 보내지 않음
    assert rows(win)[0][2] == "실패" and win.pending is None


def test_stroke_progress_pause_and_next_job(win):
    win.link.jbeat.stop()
    win.link.sim_writing()
    win.link._sim_tick()
    assert "1/12획" in win.lb["job"].text()
    win.send("pause")
    assert wait(1, lambda: win.btns["resume"].isEnabled())
    win.link._sim_tick()
    assert not win.btns["pause"].isEnabled()
    assert win.lb["job"].text() == "일시정지 · 1/12획"
    win.send("resume")
    assert wait(1, lambda: win.btns["pause"].isEnabled())
    win.link._sim_tick()
    assert "2/12획" in win.lb["job"].text()
    win.on_done(True)
    win.link.sim_idle()
    assert win.lb["job"].text() == "완료 · 12/12획"
    win.link.sim_writing()
    assert "0/12획" in win.lb["job"].text()


def test_timeout_then_late_result(win, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_CMD_TIMEOUT_S", 0.2)
    win.link.silent = True
    win.send("lift")
    assert wait(1, lambda: win.pending is None)
    assert rows(win)[0][2] == "응답 없음"
    cid = next(iter(win.timed_out))
    win.on_result({"id": cid, "cmd": "lift", "ok": True, "msg": "완료"})
    assert rows(win)[0][3].startswith("늦은 결과")


def test_stop_always_and_clears_pending(win):
    win.send("pen_pick")
    assert win.pending
    win.stop()
    assert win.btn_stop.isEnabled() and not win.btns["lift"].isEnabled()
    assert wait(1, lambda: rows(win)[0][2] == "완료" and "정지 서비스" in rows(win)[0][3])
    assert win.robot_state == "idle" and win.pending is None


def test_failed_stop_keeps_command(win, monkeypatch):
    monkeypatch.setattr(appmod.QMessageBox, "critical", lambda *a: None)
    win.link.call_stop = lambda: None
    win.send("pen_pick")
    pending = win.pending
    win.stop()
    assert not win.btns["pause"].isEnabled()
    win.on_stop_done(False, "test")
    assert pending and win.pending is pending
    win.on_result({"cmd": "pen_pick", "id": pending["id"], "ok": False})


def test_stop_failure_shows_dialog(win, monkeypatch):
    shown = []
    monkeypatch.setattr(appmod.QMessageBox, "critical", lambda *a: shown.append(a))
    win.link.call_stop = lambda: None                          # 서비스가 응답하지 않음
    monkeypatch.setattr(config, "STOP_TIMEOUT_S", 0.2)
    win.stop()
    assert wait(1, lambda: shown)
    assert rows(win)[0][2] == "실패"


def test_no_listener_disables(win):
    win.link.listeners = lambda: 0
    win.refresh()
    assert not win.btns["home"].isEnabled() and not win.btns["pause"].isEnabled()
    assert win.btn_stop.isEnabled()


def test_preview_filters_input(win):
    win.edit.setText("abc가나다 라!")
    assert win.edit.text() == "가나다 라"
    assert "5칸" in win.lb_info.text()


def test_stop_immediate_failure_shows_real_reason(win, monkeypatch):
    """정지 서비스가 안 보일 때: 링크가 call_stop 안에서 바로 실패를 알려도 1초 안에 원인 문구로 창이 뜬다 (QA #1)"""
    shown = []
    monkeypatch.setattr(appmod.QMessageBox, "critical", lambda *a: shown.append((time.monotonic(), a[2])))
    reason = "정지 서비스 /dsr01/motion/move_stop 가 보이지 않음 (드라이버·이름공간 확인)"
    win.link.call_stop = lambda: win.link.stop_done.emit(False, reason)   # 같은 스레드에서 즉시 emit
    t0 = time.monotonic()
    win.stop()
    assert wait(1, lambda: shown)
    assert shown[0][0] - t0 < 1.0 and reason in shown[0][1]
    stops = [r for r in rows(win) if r[1] == "정지"]
    assert [r[2] for r in stops[:2]] == ["실패", "보냄"]                  # 표는 최신이 위: 보냄 → 실패 순서
    assert not stops[0][3].startswith("늦은")
    wait(config.STOP_TIMEOUT_S + 0.3)
    assert len(shown) == 1                                                 # 3초 뒤 시간 초과 창이 또 뜨지 않음


def test_content_tab_loads_on_open(win, monkeypatch):
    """콘텐츠 탭을 열면 서버에서 문구·K-스타·예외 글자를 불러온다 (전에는 새로고침 버튼을 눌러야 보였음)"""
    calls = []
    monkeypatch.setattr(win.content, "refresh", lambda: calls.append(1) or True)
    win.tabs.setCurrentWidget(win.content)
    wait(0.05)
    assert calls


def test_one_mode_shows_everything(win):
    """12/16 사용자: 관리자·개발자 모드 통합 → 옵션과 진단이 언제나 보임"""
    assert not win.options.isHidden() and win.logs.tabs.indexOf(win.diag_area) >= 0


def test_one_command_is_one_row(win):
    n = win.table.rowCount()
    win.send("lift")
    assert rows(win)[0][2] == "보냄" and win.table.rowCount() == n + 1
    assert wait(2, lambda: win.pending is None)
    assert rows(win)[0][2] == "완료" and "초 걸림" in rows(win)[0][3] and win.table.rowCount() == n + 1


def test_tabs_scroll_and_window_fits_small_screen(win):
    """긴 화면(설정·연결 점검)도 스크롤 안에 있어 창이 노트북 화면(1366×768)보다 커지지 않는다"""
    assert win.minimumSizeHint().height() < 700
    win.resize(1340, 720)
    wait(0.05)
    assert win.height() <= 720
    win.open_diag()
    assert win.diag_open()


def test_peek_keeps_stop_and_returns(win, monkeypatch):
    """관람객 화면 보기: 창은 닫히지 않고 숨고, 막대에서 정지·되돌아오기. 정지가 실패하면 경고가 보이게 관리자 창으로"""
    win.showFullScreen()
    win.btn_peek.click()
    assert not win.isVisible() and win.peek_bar.isVisible() and win.tick.isActive()
    win.link.status.emit("error")
    wait(0.1)
    assert win.peek_bar.box.property("alert") == "true"
    calls = []
    monkeypatch.setattr(win.link, "call_stop", lambda: calls.append(1))
    win.peek_bar.btn_stop.click()
    assert calls == [1]
    monkeypatch.setattr(QtWidgets.QMessageBox, "critical", lambda *a: calls.append(2))
    win.on_stop_done(False, "응답 없음")
    assert calls == [1, 2] and win.isVisible() and win.isFullScreen() and not win.peek_bar.isVisible()
    win.btn_peek.click()
    win.peek_bar.btn_back.click()
    assert win.isVisible() and win.isFullScreen() and not win.peek_bar.isVisible()
    win.btn_peek.click()
    win.close()                                   # 서버가 끄는 경우: 막대도 같이 닫힘
    assert not win.peek_bar.isVisible()
