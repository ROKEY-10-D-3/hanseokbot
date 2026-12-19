"""웹 서버 게이트웨이 (ros_gateway.py, 12/18): 브라우저 WebSocket /ws/robot ↔ 로봇 쪽.
ROS 없이 --robot sim(진짜 FSM 코어 + 가짜 로봇)으로 브라우저가 보는 순서·내용을 확인한다.
진짜 서버(uvicorn)를 빈 포트에 띄우고 websockets로 붙는다 (TestClient는 httpx가 필요해서 안 씀)."""
import asyncio
import json
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

HMI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HMI))

import uvicorn  # noqa: E402
import websockets  # noqa: E402

import server  # noqa: E402


class WS:
    """작은 동기 래퍼: 시험 코드를 순서대로 쓰려고."""

    def __init__(self, url):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)            # websockets 10.x는 지금 루프에 붙는다
        self.ws = self.loop.run_until_complete(websockets.connect(url))

    def receive_json(self, timeout=20.0):
        return json.loads(self.loop.run_until_complete(asyncio.wait_for(self.ws.recv(), timeout)))

    def send_json(self, obj):
        self.loop.run_until_complete(self.ws.send(json.dumps(obj, ensure_ascii=False)))

    def close(self):
        self.loop.run_until_complete(self.ws.close())
        self.loop.close()


class Running:
    def __init__(self, backend):
        server.gateway.backend, server.gateway.sim_char_sec = backend, 0.01
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=self.port, log_level="warning"))
        self.th = threading.Thread(target=self.srv.run, daemon=True)
        self.th.start()
        for _ in range(100):
            if self.srv.started:
                break
            time.sleep(0.05)

    def websocket_connect(self, path):
        return WS(f"ws://127.0.0.1:{self.port}{path}")

    def stop(self):
        self.srv.should_exit = True
        self.th.join(5)
        server.gateway.backend = "off"
        server.gateway.clients.clear()


def _recv_until(ws, want, timeout=20.0, seen=None):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        m = ws.receive_json()
        if seen is not None:
            seen.append(m)
        if want(m):
            return m
    raise AssertionError(f"기다린 메시지가 안 옴: {seen[-5:] if seen else ''}")


@pytest.fixture
def client():
    r = Running("sim")
    yield r
    r.stop()


def _open(client):
    ws = client.websocket_connect("/ws/robot")
    return ws


def test_snapshot_then_text_job_done(client):
    ws = _open(client)
    if True:
        first = ws.receive_json()
        assert first == {"evt": "status", "arg": "connected"}
        _recv_until(ws, lambda m: m["evt"] == "robot" and m["arg"] == "idle")     # 1초 상태
        ws.send_json({"op": "write_text", "text": "가나"})
        seen = []
        _recv_until(ws, lambda m: m["evt"] == "done", seen=seen)
        assert {"evt": "sent", "arg": {"op": "write_text", "ok": True}} in seen
        assert [m["arg"] for m in seen if m["evt"] == "done"] == [True]
        assert [m["arg"] for m in seen if m["evt"] == "progress"][-1] == 2           # 공백 뺀 글자 수
        assert any(m["evt"] == "robot" and m["arg"] == "writing" for m in seen)


def test_bad_text_is_rejected_not_done(client):
    ws = _open(client)
    if True:
        _recv_until(ws, lambda m: m["evt"] == "robot" and m["arg"] == "idle")
        ws.send_json({"op": "write_text", "text": "abc!"})
        seen = []
        m = _recv_until(ws, lambda m: m["evt"] in ("rejected", "done"), seen=seen)
        assert m["evt"] == "rejected" and "문자" in m["arg"]


def test_bad_portrait_message_is_rejected(client):
    ws = _open(client)
    if True:
        ws.receive_json()
        ws.send_json({"op": "portrait", "msg": {"id": 1, "job": "아님"}})
        seen = []
        m = _recv_until(ws, lambda m: m["evt"] == "rejected", seen=seen)     # 'sent'(ok false)와 순서는 상관없음
        assert m["arg"] == "초상화 작업 형식이 아님"


def test_off_backend_reports_disconnected_and_refuses():
    r = Running("off")
    try:
        ws = r.websocket_connect("/ws/robot")
        assert ws.receive_json() == {"evt": "status", "arg": "disconnected"}
        ws.send_json({"op": "write_text", "text": "가"})
        assert ws.receive_json() == {"evt": "sent", "arg": {"op": "write_text", "ok": False}}
        ws.close()
    finally:
        r.stop()


def test_sim_fault_key_locks_robot_and_home_recovers(client):
    import urllib.request
    ws = _open(client)
    _recv_until(ws, lambda m: m["evt"] == "robot" and m["arg"] == "idle")
    req = urllib.request.Request(f"http://127.0.0.1:{client.port}/api/sim/p", method="POST")
    assert urllib.request.urlopen(req, timeout=2).status == 200
    _recv_until(ws, lambda m: m["evt"] == "pen" and m["arg"] is True)
    _recv_until(ws, lambda m: m["evt"] == "robot" and m["arg"] == "error")


def test_sim_admin_home_key_clears_error(client):
    """12/19: 'o' = 관리자 홈 이동 흉내. 오류(E4) → 홈 → 대기 (끊긴 작업 '다시 하기' 화면 시험에 씀)"""
    import urllib.request

    def key(k):
        req = urllib.request.Request(f"http://127.0.0.1:{client.port}/api/sim/{k}", method="POST")
        assert urllib.request.urlopen(req, timeout=2).status == 200
    ws = _open(client)
    _recv_until(ws, lambda m: m["evt"] == "robot" and m["arg"] == "idle")
    key("e")
    _recv_until(ws, lambda m: m["evt"] == "robot" and m["arg"] == "error")
    key("o")
    _recv_until(ws, lambda m: m["evt"] == "robot" and m["arg"] == "idle")
