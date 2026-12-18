"""admin_qt_launcher: 관리자 페이지에 들어가면 켜고, 나가거나 ping이 끊기면 끄는지 (PyQt 없이 sleep 프로세스로 시험)"""
import sys
import time

import pytest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from admin_qt_launcher import AdminQtLauncher  # noqa: E402

SLEEP = [sys.executable, "-c", "import time; time.sleep(60)"]


def test_command_by_mode():
    assert AdminQtLauncher("ros", python="py").command() == ["py", "-m", "admin_qt", "--managed"]
    assert AdminQtLauncher("sim", python="py").command() == ["py", "-m", "admin_qt", "--managed", "--sim"]


def test_start_ping_stop(tmp_path):
    q = AdminQtLauncher("ros", cmd=SLEEP, log_dir=tmp_path)
    s = q.start()
    assert s["running"] and s["pid"]
    pid = s["pid"]
    assert q.start()["pid"] == pid          # 두 번 들어와도(탭 두 개 등) 하나만
    assert q.ping()["running"]
    q.stop()
    assert not q.status()["running"]
    assert (tmp_path / "admin_qt_proc.log").exists()


def test_off_mode_never_starts():
    q = AdminQtLauncher("off", cmd=SLEEP)
    s = q.start()
    assert not s["running"] and "off" in s["msg"]


def test_ping_timeout_kills():
    q = AdminQtLauncher("ros", cmd=SLEEP, timeout_s=0.6)
    assert q.start()["running"]
    t0 = time.monotonic()
    while q.running() and time.monotonic() - t0 < 5:
        time.sleep(0.1)
    assert not q.running()
    assert "신호가 없어" in q.status()["msg"]


def test_ping_keeps_alive():
    q = AdminQtLauncher("ros", cmd=SLEEP, timeout_s=0.6)
    q.start()
    for _ in range(12):                     # 1.2초 동안 ping → 꺼지면 안 됨
        q.ping()
        time.sleep(0.1)
    assert q.running()
    q.stop()


def test_crash_reported_and_restart():
    q = AdminQtLauncher("ros", cmd=[sys.executable, "-c", "raise SystemExit(3)"])
    q.start()
    time.sleep(0.5)
    s = q.status()
    assert not s["running"] and "코드 3" in s["msg"]
    q._cmd = SLEEP
    assert q.start()["running"]             # 사람이 창을 닫았거나 죽었으면 다음에 들어올 때 다시 켬
    q.stop()


def test_bad_python_message():
    q = AdminQtLauncher("ros", python="/nonexistent/python3")
    s = q.start()
    assert not s["running"] and "켜지 못함" in s["msg"]


def test_cv2_qt_plugin_path_not_passed_to_app(tmp_path, monkeypatch):
    """서버가 cv2를 불러와 cv2의 Qt 플러그인 경로가 환경변수에 들어가도, PyQt 앱에는 넘기지 않는다 (12/15 통합 버그)."""
    monkeypatch.setenv("QT_QPA_PLATFORM_PLUGIN_PATH", "/x/site-packages/cv2/qt/plugins")
    monkeypatch.setenv("QT_QPA_FONTDIR", "/x/site-packages/cv2/qt/fonts")
    out = tmp_path / "env.txt"
    cmd = [sys.executable, "-c",
           f"import os; open({str(out)!r}, 'w').write(repr((os.environ.get('QT_QPA_PLATFORM_PLUGIN_PATH'), os.environ.get('QT_QPA_FONTDIR'))))"]
    q = AdminQtLauncher("sim", cmd=cmd)
    q.start()
    t0 = time.monotonic()
    while not out.exists() and time.monotonic() - t0 < 5:
        time.sleep(0.05)
    q.stop()
    assert out.read_text() == "(None, None)"


def test_hold_blocks_orders_only_while_app_runs():
    q = AdminQtLauncher("ros", cmd=SLEEP)
    assert q.status()["hold"] is False
    assert q.set_hold(True)["hold"] is False            # 앱이 꺼져 있으면 막지 않음
    q.start()
    assert q.set_hold(True)["hold"] is True and q.held()
    q.stop()
    assert not q.held()                                  # 앱이 꺼지면 저절로 풀림
    q.start()
    assert not q.held()
    q.stop()


def test_order_refused_while_held(monkeypatch):
    import server
    from fastapi import HTTPException
    monkeypatch.setattr(server.admin_qt, "held", lambda: True)
    for fn in (server.post_log, server.start_write_session):
        with pytest.raises(HTTPException) as e:
            fn(server.WriteLogIn(mode="name", text="가"))
        assert e.value.status_code == 409


def test_hold_stays_when_app_crashes_while_calibrating():
    """보정 중에 창이 비정상으로 죽으면 로봇이 아직 움직일 수 있다 → 창을 다시 열 때까지 주문을 막는다 (12/17)"""
    q = AdminQtLauncher("ros", cmd=SLEEP)
    q.start()
    q.set_hold(True)
    q.proc.kill()
    q.proc.wait(3)
    assert q.held() and q.status()["hold"] is True
    q.start()
    assert not q.held()
    q.stop()
