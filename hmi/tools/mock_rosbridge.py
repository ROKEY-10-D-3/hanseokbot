#!/usr/bin/env python3
"""
mock_rosbridge.py — ROS2 없이 화면 흐름을 확인하는 '가짜 rosbridge + 가짜 로봇' (한 파일)

언제 쓰나
  - ROS2·rosbridge가 설치되지 않은 PC(맥북 등)에서 화면 전체 흐름을 보고 싶을 때
  - 실제 ROS2 환경이 있으면 이것 대신 fake_robot.py(rclpy) + 진짜 rosbridge를 쓴다.

하는 일
  - ws://localhost:9090 에서 rosbridge v2 프로토콜의 일부(advertise/subscribe/publish)를 흉내 낸다.
  - 화면이 /TEMP_write_text 를 보내면, 글자마다 CHAR_SEC초 간격으로 /TEMP_write_progress(1,2,3…)를 보내고
    마지막에 /TEMP_write_done(true)를 보낸다. /TEMP_robot_status 는 writing → idle.
  - 터미널에 명령을 입력하고 Enter를 누르면 이상 상황을 흉내 낸다 (아래 표).

실행
  pip install websockets
  python tools/mock_rosbridge.py              # 글자당 1.5초
  python tools/mock_rosbridge.py --char-sec 0.5

명령 (입력 후 Enter)
  p  붓펜 낙하   (/pen_dropped = true, 쓰던 작업 중단)
  e  로봇 오류   (/robot_status = error, 쓰던 작업 중단)
  f  쓰기 실패   (/write_done = false)
  s  무응답 모드 켜기/끄기 (켜면 진행률·완료를 안 보냄 → 화면 타임아웃 확인용)
  i  상태 idle로 되돌리기 (/robot_status = idle, /pen_dropped = false)
  h  로봇 노드 멈춤 켜기/끄기 (켜면 /robot_status 1초 주기 발행을 멈춤 → '로봇 응답 없음' 잠금 확인용)
  q  종료         ※ Ctrl+C로 끄면 화면에서는 '통신 끊김' 잠금이 걸린다(정상 동작).
"""
import argparse
import asyncio
import json
import sys

import websockets

# TODO(통합): 토픽명 입력 — static/js/config.js 의 TOPICS와 같아야 한다.
T_WRITE_TEXT = "/TEMP_write_text"
T_PROGRESS = "/TEMP_write_progress"
T_DONE = "/TEMP_write_done"
T_PEN = "/TEMP_pen_dropped"
T_STATUS = "/TEMP_robot_status"

clients = {}          # websocket → 구독 중인 토픽 set
job = None            # 지금 쓰는 작업 (asyncio.Task)
silent = False
heartbeat = True      # /robot_status를 1초마다 다시 보냄 (실제 로봇 노드 권장 동작, INTEGRATION.md §2 약속 6)
args = None
last = {}            # 토픽별 마지막 값 (새 화면이 구독하면 상태를 바로 보내 줌)


async def publish(topic, data, log=True):
    """구독한 모든 화면에 토픽 메시지를 보낸다 (rosbridge 'publish' op)."""
    if topic == T_STATUS:
        last[topic] = data
    msg = json.dumps({"op": "publish", "topic": topic, "msg": {"data": data}})
    for ws, subs in list(clients.items()):
        if topic in subs:
            try:
                await ws.send(msg)
            except Exception:
                pass
    if log:
        print(f"  → {topic} = {data}")


async def heartbeat_loop():
    """/robot_status를 1초마다 다시 보낸다. 'h'로 멈추면 화면이 '로봇 응답 없음'으로 잠가야 한다."""
    while True:
        await asyncio.sleep(1.0)
        if heartbeat:
            await publish(T_STATUS, last.get(T_STATUS, "idle"), log=False)


async def write(text):
    """가짜 로봇: 공백을 뺀 글자마다 진행률을 보내고 마지막에 완료."""
    chars = [c for c in text if not c.isspace()]
    await publish(T_STATUS, "writing")
    for i in range(1, len(chars) + 1):
        await asyncio.sleep(args.char_sec)
        if silent:
            print("  (무응답 모드: 진행률을 보내지 않음)")
            return
        await publish(T_PROGRESS, i)
    await asyncio.sleep(0.3)
    await publish(T_DONE, True)
    await publish(T_STATUS, "idle")


def cancel_job():
    global job
    if job and not job.done():
        job.cancel()
    job = None


async def handler(ws):
    """화면(roslibjs) 하나와의 연결"""
    global job
    clients[ws] = set()
    print(f"[연결] 화면 접속 ({len(clients)}개)")
    try:
        async for raw in ws:
            m = json.loads(raw)
            op = m.get("op")
            if op == "subscribe":
                clients[ws].add(m["topic"])
                if m["topic"] == T_STATUS:      # 실제 로봇도 상태를 주기적으로 보내는 것을 권장 (INTEGRATION.md)
                    await ws.send(json.dumps({"op": "publish", "topic": T_STATUS, "msg": {"data": last.get(T_STATUS, "idle")}}))
            elif op == "unsubscribe":
                clients[ws].discard(m["topic"])
            elif op == "publish" and m.get("topic") == T_WRITE_TEXT:
                text = m["msg"]["data"]
                print(f"[수신] {T_WRITE_TEXT} = '{text}'")
                cancel_job()
                job = asyncio.create_task(write(text))
            elif op == "call_service":
                await ws.send(json.dumps({"op": "service_response", "id": m.get("id"), "service": m.get("service"), "result": False, "values": {}}))
    except websockets.ConnectionClosed:
        pass
    finally:
        clients.pop(ws, None)
        print(f"[끊김] 화면 연결 종료 ({len(clients)}개)")


async def keyboard():
    """터미널 명령 처리 (한 줄씩)"""
    global silent, heartbeat
    loop = asyncio.get_running_loop()
    while True:
        line = await loop.run_in_executor(None, sys.stdin.readline)
        if not line:            # 입력이 닫히면(백그라운드 실행 등) 명령 받기만 멈춘다
            await asyncio.Future()
        cmd = line.strip().lower()
        if cmd == "p":
            cancel_job(); await publish(T_PEN, True); await publish(T_STATUS, "error")
        elif cmd == "e":
            cancel_job(); await publish(T_STATUS, "error")
        elif cmd == "f":
            cancel_job(); await publish(T_DONE, False); await publish(T_STATUS, "idle")
        elif cmd == "s":
            silent = not silent; print(f"  무응답 모드: {'켬' if silent else '끔'}")
        elif cmd == "h":
            heartbeat = not heartbeat; print(f"  로봇 노드 멈춤(상태 발행 중단): {'켬' if not heartbeat else '끔'}")
        elif cmd == "i":
            await publish(T_PEN, False); await publish(T_STATUS, "idle")
        elif cmd == "q":
            raise SystemExit
        elif cmd:
            print("  명령: p(붓펜 낙하) e(오류) f(실패) s(무응답) h(로봇 노드 멈춤) i(정상화) q(종료)")


async def main():
    global args
    ap = argparse.ArgumentParser(description="가짜 rosbridge + 가짜 로봇")
    ap.add_argument("--port", type=int, default=9090)
    ap.add_argument("--char-sec", type=float, default=1.5, help="글자 하나 쓰는 데 걸리는 시간(초)")
    args = ap.parse_args()
    async with websockets.serve(handler, "127.0.0.1", args.port):
        print(f"가짜 rosbridge → ws://localhost:{args.port}  (글자당 {args.char_sec}초)")
        print("명령: p(붓펜 낙하) e(오류) f(실패) s(무응답) h(로봇 노드 멈춤) i(정상화) q(종료) + Enter")
        asyncio.create_task(heartbeat_loop())
        await keyboard()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        print("종료")
