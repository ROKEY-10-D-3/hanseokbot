#!/usr/bin/env python3
"""virtual_check.py — 다른 노트북에서 한 줄로 돌리는 가상(또는 가짜) 시험 (12/18).

  python3 scripts/virtual_check.py                 # mode virtual (두산 에뮬레이터) + domain 99
  python3 scripts/virtual_check.py --mode fake     # 드라이버 없이 (가짜 로봇 동작)

하는 일: scripts/run_hanseokbot.sh 로 전체를 켜고 → 아래 항목을 차례로 시험 → 결과 표 → Ctrl+C로 다 끔.
  실제 로봇 모드(real)는 받지 않는다. 로봇 동작은 에뮬레이터(virtual) 안에서만 일어난다.
결과: 화면 표 + logs/virtual_check_<시각>.md (launch 로그 포함, 저장소에는 올리지 않음)

시험 항목
  1 기동        웹 서버 /api/health 응답, 게이트웨이 robot_link=connected
  2 노드 상태    웹 게이트웨이로 robot_status 'idle' 수신 (드라이버 연결 → 홈까지)
  3 관리자 서비스 /hanseokbot/admin  home → ok
  4 Action      /hanseokbot/write_job  'abc!' → 거절(reject), '가' → 성공
  5 웹 경로      WebSocket /ws/robot  '가' → progress 1 → done true
  6 정지        Action 쓰는 중 취소 → 정지(E17) → admin home으로 복구
  7 끄기        Ctrl+C 한 번에 30초 안에 전부 꺼짐

가상 모드에서 못 보는 것(실기 필요): 힘 제어·접촉(가상은 힘 함수가 그냥 성공), 그리퍼 폭(펜 집기 판정), 글씨 품질.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = ROOT / "logs"


def sh(cmd, env, timeout=60):
    r = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, env=env, timeout=timeout)
    return r.returncode, r.stdout + r.stderr


def health():
    try:
        with urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=1) as r:
            return json.loads(r.read().decode())
    except Exception:  # noqa: BLE001
        return None


async def ws_until(ws, pred, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        m = json.loads(await asyncio.wait_for(ws.recv(), max(0.1, end - time.monotonic())))
        if pred(m):
            return m
    return None


async def web_checks(results, job_timeout):
    import websockets
    async with websockets.connect("ws://127.0.0.1:8000/ws/robot") as ws:
        m = await ws_until(ws, lambda m: m["evt"] == "robot" and m["arg"] == "idle", 180)
        results.append(("2 노드 상태 idle", m is not None, "웹 게이트웨이로 받음" if m else "3분 안에 idle 아님 (드라이버·홈 이동 확인)"))
        if m is None:
            return False
        await ws.send(json.dumps({"op": "write_text", "text": "가"}))
        prog = []

        def watch(m):
            if m["evt"] == "progress":
                prog.append(m["arg"])
            return m["evt"] in ("done", "rejected")
        m = await ws_until(ws, watch, job_timeout)
        ok = m is not None and m["evt"] == "done" and m["arg"] is True and 1 in prog
        results.append(("5 웹 경로 '가'", ok, f"{m} progress={prog}" if m else f"{job_timeout}초 안에 끝 없음"))
        return True


def wait_idle(timeout=600):
    """작업 끝(done) 뒤에도 로봇은 펜 꽂기 등으로 잠시 바쁘다 → 다음 시험 전에 'idle'을 기다린다.
    'error'면 기다려도 안 풀리므로 바로 돌아간다 (12/18 MSI: E14에서 10분씩 기다렸음)"""
    import websockets

    async def go():
        async with websockets.connect("ws://127.0.0.1:8000/ws/robot") as ws:
            m = await ws_until(ws, lambda m: m["evt"] == "robot" and m["arg"] in ("idle", "error"), timeout)
            return m is not None and m["arg"] == "idle"
    try:
        return asyncio.run(go())
    except Exception:  # noqa: BLE001
        return False


def brief(out):
    """ros2 cli 출력에서 결과 줄만"""
    keep = [ln.strip() for ln in out.splitlines() if ln.strip().startswith(("ok", "code:", "message:", "Goal finished", "hanseokbot_interfaces"))]
    return " / ".join(keep)[:200] or out.strip()[-200:].replace("\n", " ")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["virtual", "fake"], default="virtual")
    ap.add_argument("--domain", default="99")
    ap.add_argument("--job-timeout", type=float, default=600, help="글자 하나 작업 한도(초). 가상은 펜 집기·꽂기 포함이라 김")
    a = ap.parse_args()

    env = dict(os.environ)
    for k in ("ROS_DISCOVERY_SERVER", "ROS_SUPER_CLIENT"):
        env.pop(k, None)
    env["ROS_DOMAIN_ID"] = a.domain
    LOG_DIR.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    launch_log = LOG_DIR / f"virtual_check_{stamp}_launch.log"
    src = f"source /opt/ros/jazzy/setup.bash; [ -f {ROOT}/ros2_ws/install/setup.bash ] && source {ROOT}/ros2_ws/install/setup.bash; " \
          f"[ -f ${{WS_DSR:-$HOME/ws_cobot_pjt/ws_dsr}}/install/setup.bash ] && source ${{WS_DSR:-$HOME/ws_cobot_pjt/ws_dsr}}/install/setup.bash; "

    # 붓펜 위치 기록: 새 노트북엔 없고 가상엔 그리퍼 폭도 안 옴 → 노드가 E14(펜 위치 모름)로 멈춤 (12/18 MSI).
    # 기록이 없을 때만 '거치대에 있음(empty)'으로 둔다. 실기 PC의 기록은 건드리지 않는다 (real 모드는 이 스크립트가 받지 않음)
    pen_note = "기록 있음"
    sys.path.insert(0, str(ROOT / "ros2_ws/tools"))
    import pen_state as PST
    if not PST.STATE_FILE.exists():
        PST.save("empty", "virtual_check", "가상 시험: 펜은 거치대에 있다고 둠")
        pen_note = "기록 없어서 '거치대(empty)'로 만듦"
    if health() is not None:
        sys.exit("이미 웹 서버(8000)가 켜져 있음 → scripts/stop_hanseokbot.sh 로 끄고 다시")
    print(f"켜는 중: mode={a.mode} domain={a.domain}  (로그 {launch_log})")
    p = subprocess.Popen(["bash", str(ROOT / "scripts/run_hanseokbot.sh"), f"mode:={a.mode}", f"domain:={a.domain}", "kiosk:=false"],
                         stdout=open(launch_log, "w"), stderr=subprocess.STDOUT, env=env,
                         preexec_fn=lambda: (signal.signal(signal.SIGINT, signal.SIG_DFL), os.setsid()))
    results = [("0 펜 위치 기록", True, pen_note)]
    try:
        h = None
        for _ in range(90):
            h = health()
            if h and h.get("robot_link") == "connected":
                break
            if p.poll() is not None:
                break
            time.sleep(1)
        results.append(("1 기동", bool(h and h.get("robot_link") == "connected"), json.dumps(h, ensure_ascii=False) if h else "웹 서버 응답 없음"))
        if results[-1][1] and asyncio.run(web_checks(results, a.job_timeout)):
            wait_idle()
            rc, out = sh(src + "timeout 400 ros2 service call /hanseokbot/admin hanseokbot_interfaces/srv/AdminCommand '{cmd: home}'", env, 420)
            results.append(("3 관리자 서비스 home", "ok=True" in out, brief(out)))
            wait_idle()
            rc, out = sh(src + "timeout 60 ros2 action send_goal /hanseokbot/write_job hanseokbot_interfaces/action/WriteJob \"{kind: text, text: 'abc!'}\"", env, 70)
            results.append(("4a Action 거절 'abc!'", "code: reject" in out and "ABORTED" in out and "문자" in out, brief(out)))
            wait_idle()
            rc, out = sh(src + f"timeout {int(a.job_timeout)} ros2 action send_goal /hanseokbot/write_job hanseokbot_interfaces/action/WriteJob \"{{kind: text, text: '가'}}\"", env, a.job_timeout + 10)
            results.append(("4b Action 성공 '가'", "SUCCEEDED" in out, brief(out)))
            wait_idle()
            # 6 정지: 쓰는 중 취소
            g = subprocess.Popen(["bash", "-c", src + f"timeout {int(a.job_timeout)} ros2 action send_goal /hanseokbot/write_job hanseokbot_interfaces/action/WriteJob \"{{kind: text, text: '가나다라'}}\""],
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
            time.sleep(8)
            sh(src + "python3 -c \"import rclpy;from rclpy.node import Node;from action_msgs.srv import CancelGoal as C;rclpy.init();n=Node('vc_cancel');"
                     "c=n.create_client(C,'/hanseokbot/write_job/_action/cancel_goal');c.wait_for_service(5);f=c.call_async(C.Request());"
                     "rclpy.spin_until_future_complete(n,f,timeout_sec=10)\"", env, 30)
            out = g.communicate(timeout=120)[0]
            results.append(("6a 정지(취소)", "CANCELED" in out, brief(out)))
            rc, out = sh(src + "timeout 400 ros2 service call /hanseokbot/admin hanseokbot_interfaces/srv/AdminCommand '{cmd: home}'", env, 420)
            results.append(("6b 복구 home", "ok=True" in out, brief(out)))
    except Exception as e:  # noqa: BLE001
        results.append(("시험 중 오류", False, repr(e)))
    finally:
        t = time.monotonic()
        try:
            os.killpg(p.pid, signal.SIGINT)
            p.wait(30)
            results.append(("7 끄기", True, f"{time.monotonic() - t:.1f}초"))
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            results.append(("7 끄기", False, "30초 안에 안 꺼짐 → 강제 종료 (scripts/stop_hanseokbot.sh로 남은 것 확인)"))
        except ProcessLookupError:
            pass

    # 가상 한계: 꽂기(place)는 힘이 올라가는 것으로 '바닥'을 판단하는데 가상은 접촉 힘이 없다 → E7이 정상 (12/18 이 PC·MSI).
    # 펜 꽂기 코드(pen_station.py)는 main과 같음. 가상에서 E7만으로 실패한 줄은 '가상 한계'로 표시한다
    if a.mode == "virtual":
        results = [(n, ok, d) if ok or "E7" not in d else (n, True, "가상 한계(예상): 꽂기는 힘으로 판단 → 실기에서 확인 / " + d)
                   for n, ok, d in results]
    lines = [f"# 가상 시험 {stamp} (mode {a.mode}, domain {a.domain})", "",
             f"git: {sh('git -C ' + str(ROOT) + ' log --oneline -1', env)[1].strip()}", "", "| 항목 | 결과 | 내용 |", "|---|---|---|"]
    lines += [f"| {n} | {'통과' if ok else '실패'} | {d.replace('|', '/')} |" for n, ok, d in results]
    lines += ["", f"launch 로그: {launch_log}"]
    report = LOG_DIR / f"virtual_check_{stamp}.md"
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"\n결과 파일: {report}")
    sys.exit(0 if results and all(ok for _, ok, _ in results) else 1)


if __name__ == "__main__":
    main()
