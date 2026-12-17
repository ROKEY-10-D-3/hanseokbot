"""admin_qt_launcher.py — 웹에서 관리자 비밀번호를 넣으면 PyQt 관리자 앱(admin_qt)을 켜고, 첫 화면으로 돌아가면 끈다.

server.py가 이 클래스 하나를 들고 있고, 웹 화면(app.js)이 REST로 부른다.
  POST /api/admin-qt/start   비밀번호 통과 → 앱이 꺼져 있으면 켬
  POST /api/admin-qt/ping    앱이 켜진 동안 5초마다 → '웹이 살아 있음'
  POST /api/admin-qt/stop    첫 화면으로 돌아감 → 앱을 끔
  GET  /api/admin-qt         상태 {mode, running, pid, msg}

브라우저 탭을 닫거나 탭이 죽거나 PC가 잠들어 stop이 안 와도, ping이 timeout_s(기본 15초) 동안 없으면 감시 스레드가 끈다.
서버가 꺼질 때도 끈다(atexit). 사람이 PyQt 창을 직접 닫으면 그대로 둔다(웹은 저절로 첫 화면으로 돌아감).

mode
  ros  (기본) python3 -m admin_qt --managed       → rclpy로 ROS와 직접 통신. server.py를 ROS·ws_dsr를 source한 터미널에서 띄울 것
  sim         python3 -m admin_qt --managed --sim → ROS 없이 앱 안의 가짜 로봇 (화면 시험용)
  off         켜지 않음
"""
from __future__ import annotations

import atexit
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


class AdminQtLauncher:
    def __init__(self, mode="ros", python=None, timeout_s=15.0, log_dir=None, cmd=None):
        self.mode = mode
        self.python = python or sys.executable
        self.timeout_s = timeout_s
        self.log_dir = Path(log_dir) if log_dir else None
        self._cmd = cmd                    # 테스트용: 실행할 명령을 직접 지정
        self.proc = None
        self.last_ping = 0.0
        self._killed = False               # stop()이 강제로 끝냄 = 창이 로봇을 세우지 못하고 꺼졌을 수 있음
        self._hold = False                 # 작업면 보정 중: 보정은 로봇 노드를 거치지 않고 움직이므로 그동안 관람객 주문을 막는다
        self.msg = ""
        self._lock = threading.Lock()
        self._watch = None
        atexit.register(self.stop)

    # ───────── 상태 ─────────
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def status(self):
        with self._lock:
            return self._status_nolock()

    def set_hold(self, on):
        with self._lock:
            self._hold = bool(on) and self.running()
            return self._status_nolock()

    def held(self):
        """정상으로 꺼지면 저절로 풀림. 보정 중에 비정상으로 꺼졌으면 로봇이 아직 움직일 수 있어 창을 다시 열 때까지 계속 막는다 (12/17)"""
        return self._hold and (self.running() or self.crashed())

    def crashed(self):
        return self._killed or (self.proc is not None and self.proc.poll() not in (None, 0))

    def _log_path(self):
        return self.log_dir / "admin_qt_proc.log" if self.log_dir else None

    def _last_log_line(self):
        """앱이 죽었을 때 이유(마지막 출력 줄)를 웹 알림에 붙인다."""
        lp = self._log_path()
        try:
            lines = [l for l in lp.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
            return lines[-1][:300] if lines else ""
        except (OSError, AttributeError):
            return ""

    def command(self):
        if self._cmd:
            return list(self._cmd)
        c = [self.python, "-m", "admin_qt", "--managed"]
        return c + (["--sim"] if self.mode == "sim" else [])

    # ───────── 켜기·끄기 ─────────
    def start(self):
        """비밀번호 통과. 이미 켜져 있으면 ping만."""
        with self._lock:
            self.last_ping = time.monotonic()
            if self.mode == "off":
                self.msg = "꺼 둠 (server.py --admin-qt off)"
                return self._status_nolock()
            if self.running():
                return self._status_nolock()
            out = subprocess.DEVNULL
            if self.log_dir:
                self.log_dir.mkdir(parents=True, exist_ok=True)
                out = open(self._log_path(), "ab")
            try:
                # start_new_session: 서버 터미널의 Ctrl+C가 앱에 바로 가지 않게 (서버가 정리하며 끔)
                env = os.environ.copy()
                # 서버가 붓 초상화 때문에 cv2(opencv-python)를 불러오면 cv2가 자기 Qt 플러그인 경로를 환경변수에 넣는다.
                # 그대로 넘기면 PyQt5 앱이 cv2의 Qt 플러그인을 읽다가 바로 죽음 ("Could not load the Qt platform plugin xcb", 코드 -6)
                for k in ("QT_QPA_PLATFORM_PLUGIN_PATH", "QT_QPA_FONTDIR"):
                    if "cv2" in env.get(k, ""):
                        env.pop(k)
                if self.log_dir:        # 앱의 명령 기록(admin_qt.log)도 서버 기록 폴더(hmi/logs)에
                    env.setdefault("HANSEOKBOT_LOG_DIR", str(self.log_dir))
                self.proc = subprocess.Popen(self.command(), cwd=HERE, stdout=out, stderr=subprocess.STDOUT,
                                             stdin=subprocess.DEVNULL, start_new_session=True, env=env)
                self._hold = self._killed = False
                self.msg = ""
            except OSError as e:
                self.proc = None
                self.msg = f"앱을 켜지 못함: {e}"
            finally:
                if out is not subprocess.DEVNULL:
                    out.close()
            self._ensure_watch()
            return self._status_nolock()

    def ping(self):
        with self._lock:
            self.last_ping = time.monotonic()
            return self._status_nolock()

    def stop(self):
        """첫 화면으로 돌아감 (또는 ping 끊김·서버 종료)."""
        with self._lock:
            p, self.proc = self.proc, None
        if p is None or p.poll() is not None:
            return
        p.terminate()                      # admin_qt는 SIGTERM을 받으면 창을 닫고 rclpy를 정리한다
        try:
            p.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self._killed = True
            p.kill()
            p.wait(timeout=3)

    def _status_nolock(self):
        if self.proc is not None and self.proc.poll() is not None and not self.msg:
            self.msg = f"앱이 종료됨 (코드 {self.proc.returncode}). {self._last_log_line()}".strip()
        return {"mode": self.mode, "running": self.running(),
                "pid": self.proc.pid if self.running() else None, "msg": self.msg, "hold": self.held()}

    # ───────── 감시: ping이 끊기면 끔 ─────────
    def _ensure_watch(self):
        if self._watch and self._watch.is_alive():
            return
        self._watch = threading.Thread(target=self._watch_loop, name="admin-qt-watch", daemon=True)
        self._watch.start()

    def _watch_loop(self):
        while True:
            time.sleep(min(1.0, self.timeout_s / 3))
            if self.running() and time.monotonic() - self.last_ping > self.timeout_s:
                self.msg = f"웹 화면에서 {self.timeout_s:g}초 동안 신호가 없어 앱을 끔"
                self.stop()
