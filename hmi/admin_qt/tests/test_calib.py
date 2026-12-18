"""작업면 보정 패널(calib.py): 가짜 calibrate.py로 저장 확인·저장 안 함·계속 ▶·정지 흐름 (ROS·로봇 없이)

  cd hmi && QT_QPA_PLATFORM=offscreen python3 -m pytest -q admin_qt/tests/test_calib.py
"""
import json
import os
import sys
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("HANSEOKBOT_LOG_DIR", "/tmp/hanseokbot_test_log")
QtWidgets = pytest.importorskip("PyQt5.QtWidgets")

from admin_qt import app as appmod, calib  # noqa: E402
from admin_qt.links import SimLink  # noqa: E402

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

FAKE = r'''
import json, os, sys, time
a = sys.argv[1:]
f = a[a.index("--file") + 1]
if a[0] == "check":
    for i in range(2):
        input(f"점 {i}: 간격을 보고 Enter: ")
        print("지나감", i, flush=True)
elif a[0] == "pen_check":
    n = input("1줄 먹이 처음 묻은 번호 (1~20) 값 입력: ")
    if n == "none":
        n = input("2줄 먹이 처음 묻은 번호 (1~12) 값 입력: ")
    w = input("그 가로선의 실제 굵기(mm, 가운데를 자로) 값 입력: ") if n not in ("", "none", "all") else ""
    if n not in ("", "none", "all"):
        d = json.load(open(f))
        d["pen_zero"] = {"offset_mm": round(int(n) * 0.1 - 1.2 + (0.18 if w == "1.9" else 0), 2), "max_press_mm": 9, "measured": "x"}
        d["version"] += 1
        json.dump(d, open(f, "w"))
elif a[0] == "workspace":
    if os.environ.get("FAKE_SLOW"):
        print("내려가는 중", flush=True); time.sleep(30)
    if os.environ.get("FAKE_FAIL"):
        raise SystemExit("중단: 접촉 못 찾음 (가짜)")
    d = json.load(open(f))
    d["workspace"]["points"]["C"]["xyz"][2] += 0.05
    d["workspace"]["heights_measured"] = "2026-12-15 12:00"
    d["version"] += 1; d["updated"] = "2026-12-15T12:00:00"
    json.dump(d, open(f, "w"))
    print("저장", f, flush=True)
'''

WS = {"version": 7, "updated": "2026-12-11T18:54:00",
      "workspace": {"points": {"C": {"xyz": [568.6, 53.7, 30.9]}}, "plane": {"a": 0.001, "b": 0.0, "rms_mm": 0.01},
                    "heights_measured": "2026-12-11 18:54", "margin_mm": 25}}


def wait(sec, until=None):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        APP.processEvents()
        if until and until():
            return True
        time.sleep(0.01)
    return bool(until and until())


@pytest.fixture
def setup(tmp_path, monkeypatch):
    ws2 = tmp_path / "ros2_ws"
    (ws2 / "tools").mkdir(parents=True)
    (ws2 / "config").mkdir()
    (ws2 / "tools" / "calibrate.py").write_text(FAKE)
    (ws2 / "config" / "workspace.json").write_text(json.dumps(WS))
    monkeypatch.setattr(calib, "ROS2_WS", ws2)
    monkeypatch.setattr(calib, "CALIB", ws2 / "tools" / "calibrate.py")
    monkeypatch.setattr(calib, "WS_JSON", ws2 / "config" / "workspace.json")
    monkeypatch.delenv("FAKE_SLOW", raising=False)
    monkeypatch.delenv("FAKE_FAIL", raising=False)
    w = appmod.AdminWindow(SimLink(speed=20), sim=False)   # 보정은 sim이면 막히므로 화면만 ros처럼
    w.calib.python = sys.executable
    w.holds = []
    monkeypatch.setattr(w.api, "hold_orders", lambda on: w.holds.append(on) or {"hold": on})      # 켜져 있는 진짜 서버에 보내지 않게
    w.calib.HOLD_WAIT_MS = 50
    wait(0.1)
    yield w, ws2 / "config" / "workspace.json"
    if w.calib.running():
        w.calib.proc.kill()
        wait(2, lambda: not w.calib.running())
    w.close()


def answers(panel, *vals):
    it = iter(vals)
    panel.ask = lambda *a: next(it)


def test_heights_saved_after_confirm(setup):
    w, real = setup
    before = real.read_text()
    answers(w.calib, True, True)                     # 시작 → 저장
    w.calib.start("heights")
    assert wait(10, lambda: w.calib.job is None)
    assert w.holds == [True, False]                  # 보정하는 동안만 관람객 주문을 막음
    assert real.read_text() != before
    assert json.loads(real.read_text())["workspace"]["points"]["C"]["xyz"][2] == pytest.approx(30.95)
    assert list((real.parent / "history").glob("workspace_v7_*.json"))   # 이전 값 보관


def test_heights_not_saved_when_declined(setup):
    w, real = setup
    before = real.read_text()
    answers(w.calib, True, False)                    # 시작 → 저장 안 함
    w.calib.start("heights")
    assert wait(10, lambda: w.calib.job is None)
    assert real.read_text() == before


def test_failure_keeps_file(setup, monkeypatch):
    w, real = setup
    monkeypatch.setenv("FAKE_FAIL", "1")
    before = real.read_text()
    answers(w.calib, True)
    w.calib.start("heights")
    assert wait(10, lambda: w.calib.job is None)
    assert real.read_text() == before
    assert any("실패" in (w.table.item(r, 2).text() if w.table.item(r, 2) else "") for r in range(w.table.rowCount()))


def test_check_waits_for_next(setup):
    w, real = setup
    before = real.read_text()
    answers(w.calib, True)
    w.calib.start("check")
    for _ in range(2):
        assert wait(10, lambda: w.calib.btn_next.isEnabled())
        assert not w.btns["home"].isEnabled()        # 보정 중에는 다른 조작 버튼 꺼짐
        w.calib.next()
    assert wait(10, lambda: w.calib.job is None)
    assert real.read_text() == before
    assert "지나감 1" in w.calib.out.toPlainText()


def test_stop_kills_and_keeps_file(setup, monkeypatch):
    w, real = setup
    monkeypatch.setenv("FAKE_SLOW", "1")
    before = real.read_text()
    answers(w.calib, True)
    w.calib.start("heights")
    assert wait(10, lambda: "내려가는" in w.calib.out.toPlainText())
    t0 = time.monotonic()
    w.stop()
    assert wait(5, lambda: w.calib.job is None)
    assert time.monotonic() - t0 < 5
    assert real.read_text() == before
    assert all(b.isEnabled() for b in w.calib.btns.values())


def test_blocked_in_sim_and_without_workspace(setup):
    w, real = setup
    w.calib.sim = True
    assert "시뮬레이션" in w.calib.blocked()
    w.calib.sim = False
    real.write_text(json.dumps({"version": 1}))
    assert "calibrate.py" in w.calib.blocked()
    w.robot_state = "writing"
    real.write_text(json.dumps(WS))
    assert "다른 일" in w.calib.blocked()


def test_options_panel_end_choice(tmp_path):
    """세로획 끝처리 방식(end: needle/hold/off)을 콤보로 고르고 needle_mm와 함께 options.json에 들어감 (12/15 D2 → D1 기본)"""
    from admin_qt.settings_panel import OptionsPanel
    p = OptionsPanel(options_path=tmp_path / "options.json", ws_path=tmp_path / "ws.json")
    w = p.inputs["end"]
    assert isinstance(w, QtWidgets.QComboBox) and w.currentText() == "needle"
    w.setCurrentText("hold")
    v = p.values()
    assert v["end"] == "hold" and v["needle_mm"] == 8.0


def test_options_save_without_popup():
    """저장은 확인 창 없이 되고 결과가 버튼 옆에 보인다 (12/16 사용자)."""
    import json
    import shutil
    import tempfile
    from pathlib import Path

    from PyQt5.QtWidgets import QApplication

    from admin_qt.settings_panel import OptionsPanel
    app = QApplication.instance() or QApplication([])
    assert app is not None
    cfg = Path(__file__).resolve().parents[3] / "ros2_ws" / "config"
    d = Path(tempfile.mkdtemp())
    for n in ("options.json", "workspace.json"):
        shutil.copy(cfg / n, d / n)
    p = OptionsPanel(options_path=d / "options.json", ws_path=d / "workspace.json")
    assert p.save() is False and "바뀐 값이 없습니다" in p.lb_saved.text()
    new = round(p.pen_inputs["pen_zero.offset_mm"].value() - 0.1, 2)
    p.pen_inputs["pen_zero.offset_mm"].setValue(new)
    assert p.save() is True and "저장되었습니다" in p.lb_saved.text()
    assert json.loads((d / "workspace.json").read_text())["pen_zero"]["offset_mm"] == new
    # 휠로는 안 바뀌고, 바뀐 칸은 색 표시, 저장은 바뀐 값만 (12/16)
    from PyQt5.QtCore import QPoint, QPointF, Qt
    from PyQt5.QtGui import QWheelEvent
    w = p.inputs["lead_mm"]
    old = w.value()
    app.sendEvent(w, QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, -120), Qt.NoButton, Qt.NoModifier,
                                 Qt.NoScrollPhase, False))
    assert w.value() == old and not w.styleSheet()
    w.setValue(old + 0.2)
    assert w.styleSheet() and "바뀐 값 1개" in p.lb_saved.text()
    f = json.loads((d / "options.json").read_text())
    f["write_text"]["speed"] = 7.0                          # 창을 연 뒤 파일이 다른 곳에서 바뀜
    (d / "options.json").write_text(json.dumps(f))
    assert p.save() is True and not w.styleSheet()
    got = json.loads((d / "options.json").read_text())["write_text"]
    assert got["speed"] == 7.0 and abs(got["lead_mm"] - (old + 0.2)) < 1e-6
    shutil.rmtree(d)


def test_not_started_when_order_slips_in(setup):
    """주문을 막기 직전에 들어간 주문으로 로봇이 쓰기 시작했으면 보정을 시작하지 않는다 (12/17)"""
    w, _ = setup
    answers(w.calib, True)
    w.calib.start("heights")
    assert w.calib.running() and w.calib.proc is None
    w.busy_robot = lambda: True
    assert wait(3, lambda: not w.calib.running())
    assert w.calib.proc is None and w.holds == [True, False]


def test_stop_before_start(setup):
    w, _ = setup
    answers(w.calib, True)
    w.calib.start("heights")
    w.calib.abort()
    wait(0.2)
    assert w.calib.proc is None and not w.calib.running() and w.holds == [True, False]


def test_not_started_when_orders_not_held(setup, monkeypatch):
    """주문을 못 막으면(터미널에서 켠 창 등) 보정을 시작하지 않는다. 서버가 꺼진 때만 예외 (12/17)"""
    w, _ = setup

    def fail(msg):
        raise RuntimeError(msg)
    for f, ok in ((lambda on: {"hold": False}, False), (lambda on: fail("서버 응답 없음 (시간 초과)"), False),
                  (lambda on: fail("서버가 꺼져 있음 (연결 거부)"), True)):
        monkeypatch.setattr(w.api, "hold_orders", f)
        answers(w.calib, True)
        w.calib.start("heights")
        assert w.calib.running() is ok
        w.calib.abort()


def test_close_while_calibrating_stops_robot(setup, monkeypatch):
    w, _ = setup
    got = []
    monkeypatch.setenv("FAKE_SLOW", "1")
    monkeypatch.setattr(w.link, "call_stop", lambda: got.append(1))
    answers(w.calib, True)
    w.calib.start("heights")
    assert wait(3, lambda: w.calib.proc is not None and w.calib.running())
    w.close()
    assert got == [1]


def test_force_limit_warns_next_to_the_box(setup, tmp_path):
    """과도한 누름 한계 (12/17): 시험값보다 높이면 옆에 경고, 범위 1.0~2.5, 저장하면 options.json에 들어감"""
    from admin_qt.settings_panel import FORCE, O, OptionsPanel
    f = tmp_path / "options.json"
    O.save_options(O.defaults(), path=f, history=False)
    p = OptionsPanel(options_path=f, ws_path=tmp_path / "none.json")
    w = p.inputs[FORCE]
    assert w.value() == 1.2 and "⚠" not in p.lb_force.text()
    w.setValue(2.0)
    assert "⚠" in p.lb_force.text()
    assert p.save() and O.load_options(f)[FORCE] == 2.0
    w.setValue(9)
    assert w.value() == 2.5
    w.setValue(0)
    assert w.value() == 1.0


def test_pen_check_asks_values_and_saves_after_confirm(setup, monkeypatch):
    w, real = setup
    lines = iter(["none", "9"])                                    # 1줄 안 묻음 → 2줄 9번째
    seen = []
    w.calib.line_answer = lambda title, n: seen.append(title) or next(lines, "X" + str(seen))
    w.calib.width_answer = lambda: seen.append("W") or "1.9"
    w.calib.ask_start = lambda: 0.8
    answers(w.calib, True, True)                                   # 시작 → 저장
    w.calib.start("pen_check")
    assert wait(10, lambda: w.calib.job is None)
    assert json.loads(real.read_text())["pen_zero"]["offset_mm"] == pytest.approx(-0.12), seen   # 9 × 0.1 − 1.2 + 0.18
    assert list((real.parent / "history").glob("workspace_v7_*.json"))


def test_pen_check_empty_answer_changes_nothing(setup, monkeypatch):
    w, real = setup
    before = real.read_text()
    w.calib.line_answer = lambda title, n: ""
    w.calib.ask_start = lambda: 0.0
    answers(w.calib, True)
    w.calib.start("pen_check")
    assert wait(10, lambda: w.calib.job is None)
    assert real.read_text() == before


def test_pen_check_start_depth_passed_and_cancel_stops(setup, monkeypatch):
    w, real = setup
    w.calib.ask_start = lambda: None
    answers(w.calib, True)
    w.calib.start("pen_check")                                     # 깊이 창 취소 → 시작 안 함
    assert w.calib.job is None and not w.calib.running() and w.holds == []
    w.calib.ask_start = lambda: 0.8
    w.calib.line_answer = lambda title, n: ""
    answers(w.calib, True)
    w.calib.start("pen_check")
    assert w.calib.extra == ["--range", "0.8", "2.0"]
    assert wait(10, lambda: w.calib.job is None)


def test_line_dialog_answers():
    d = calib.LineDialog(None, "1줄", 20)
    d.num.setValue(7)
    d.r_right.setChecked(True)
    d.done_with(str(d.num.value() * (1 if d.r_left.isChecked() else -1)))
    assert d.answer == "-7" and d.minimumWidth() >= 600
    w = calib.WidthDialog(None)
    w.num.setValue(1.6)
    w.done_with(f"{w.num.value():.1f}")
    assert w.answer == "1.6"
