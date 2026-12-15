#!/usr/bin/env python3
"""
mock_rosbridge.py — ROS2 없이 화면 흐름을 확인하는 '가짜 rosbridge + 가짜 로봇' (한 파일)

언제 쓰나
  - ROS2·rosbridge가 설치되지 않은 PC(맥북 등)에서 화면 전체 흐름을 보고 싶을 때
  - 실제 ROS2 환경이 있으면 이것 대신 fake_robot.py(rclpy) + 진짜 rosbridge를 쓴다.

하는 일
  - ws://localhost:9090 에서 rosbridge v2 프로토콜의 일부(advertise/subscribe/publish)를 흉내 낸다.
  - 화면이 /hanseokbot/write_text 를 보내면, 글자마다 CHAR_SEC초 간격으로 /hanseokbot/write_progress(1,2,3…)를 보내고
    마지막에 /hanseokbot/write_done(true)를 보낸다. /hanseokbot/robot_status 는 writing → idle.
  - 붓 초상화 /hanseokbot/draw_portrait {"id","name","total","job"}: 획마다 STROKE_SEC초 간격으로 진행률 1…total, 마지막에 완료.
  - 관리자 '로봇 조작': /hanseokbot/admin_cmd {"id","cmd"}를 받으면 ADMIN_SEC초 뒤 /hanseokbot/admin_result {"id","cmd","ok","msg"}.
    쓰는 중이면 움직이는 명령은 ok=false(거절). 정지 서비스(/dsr01/dsr_controller2/motion/move_stop) 호출은 success=true로 응답.
  - rosapi 흉내: /rosapi/subscribers(/hanseokbot/admin_cmd 구독 노드 = 가짜 로봇 1개), /rosapi/services(정지 서비스 포함)
    (2026-12-15 웹 '로봇 조작'을 뺀 뒤로 웹은 이 부분을 쓰지 않는다. 로봇 조작은 PyQt 앱이 rclpy로 한다.)
  - 터미널에 명령을 입력하고 Enter를 누르면 이상 상황을 흉내 낸다 (아래 표).

실행
  pip install websockets
  python tools/mock_rosbridge.py              # 글자당 1.5초
  python tools/mock_rosbridge.py --char-sec 0.5
  python tools/mock_rosbridge.py --fsm        # 가짜 로봇 대신 진짜 로봇 노드의 두뇌(ros2_ws/tools/fsm_core.py)를
                                              # 가짜 로봇 동작(sim_io.py)으로 돌림. ROS 없이 노드 규칙(거절·busy·정지 등)을 화면으로 확인
                                              # --fsm에서 p·e는 감시 깃발(E6·E4), c 통신 끊김, g 파지 실패, k 펜 없음,
                                              # r 다음 주문 거절(/write_rejected → 화면은 잠그지 않고 안내)

명령 (입력 후 Enter)
  p  붓펜 낙하   (/pen_dropped = true, 쓰던 작업 중단)
  e  로봇 오류   (/robot_status = error, 쓰던 작업 중단)
  f  쓰기 실패   (/write_done = false)
  s  무응답 모드 켜기/끄기 (켜면 진행률·완료를 안 보냄 → 화면 타임아웃 확인용)
  i  상태 idle로 되돌리기 (/robot_status = idle, /pen_dropped = false)
  h  로봇 노드 멈춤 켜기/끄기 (켜면 /robot_status 1초 주기 발행을 멈춤 → '로봇 응답 없음' 잠금 확인용)
  a  관리자 명령 실패 모드 켜기/끄기 (켜면 /admin_result ok=false)
  n  로봇 노드 없음 켜기/끄기 (켜면 /admin_cmd 구독 0개 → 화면 버튼이 막혀야 함)   시작부터: --no-node
  x  정지 서비스 없음 켜기/끄기 (켜면 서비스 목록에서 빠지고 호출이 실패 → 빨간 경고)   시작부터: --no-stop
  q  종료         ※ Ctrl+C로 끄면 화면에서는 '통신 끊김' 잠금이 걸린다(정상 동작).
"""
import argparse
import asyncio
import json
import sys

import websockets

# 토픽 이름 (/hanseokbot/ 아래, 2026-12-14 확정) — static/js/config.js TOPICS, ros2_ws/tools/hmi_topics.py와 같아야 한다.
T_WRITE_TEXT = "/hanseokbot/write_text"
T_PORTRAIT = "/hanseokbot/draw_portrait"   # 붓 초상화 작업 (JSON: id, name, total, job)
T_PROGRESS = "/hanseokbot/write_progress"
T_DONE = "/hanseokbot/write_done"
T_PEN = "/hanseokbot/pen_dropped"
T_STATUS = "/hanseokbot/robot_status"
T_ADMIN_CMD = "/hanseokbot/admin_cmd"
T_ADMIN_RESULT = "/hanseokbot/admin_result"
T_REJECTED = "/hanseokbot/write_rejected"   # 움직이기 전 거절 (화면은 잠그지 않음)
T_DETAIL = "/hanseokbot/robot_detail"       # 상세 상태 JSON (--fsm에서만)
SRV_STOP = "/dsr01/dsr_controller2/motion/move_stop"      # 두산 드라이버 정지 서비스 (config.js STOP_SERVICE)
ADMIN_SEC = {"home": 3, "lift": 1.5, "pen_pick": 6, "pen_place": 6, "grip_open": 1, "grip_close": 1}
MOVING = set(ADMIN_SEC)

clients = {}          # websocket → 구독 중인 토픽 set
job = None            # 지금 쓰는 작업 (asyncio.Task)
silent = False
heartbeat = True      # /robot_status를 1초마다 다시 보냄 (실제 로봇 노드 권장 동작, INTEGRATION.md §2 약속 6)
args = None
admin_fail = False
admin_job = None      # 지금 하는 관리자 동작 (asyncio.Task)
no_node = False       # 로봇 노드 없음 흉내 (/rosapi/subscribers가 빈 목록)
no_stop = False       # 정지 서비스 없음 흉내 (서비스 목록에서 빠지고 호출 실패)
last = {}            # 토픽별 마지막 값 (새 화면이 구독하면 상태를 바로 보내 줌)
fsm = None           # --fsm: 진짜 노드의 FSM 코어 (fsm_core.HanseokFSM)
sim = None           # --fsm: 가짜 로봇 동작 (sim_io.SimIO)


def start_fsm(loop):
    """--fsm: hanseokbot_node와 같은 연결(Bridge)로 FSM 코어를 스레드에서 돌린다. 발행은 이 이벤트 루프로 넘긴다."""
    global fsm, sim
    import threading
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ros2_ws" / "tools"))
    import fsm_core as F
    import hanseokbot_node as N
    import sim_io
    topic = {"robot_status": T_STATUS, "write_progress": T_PROGRESS, "write_done": T_DONE,
             "pen_dropped": T_PEN, "admin_result": T_ADMIN_RESULT, "write_rejected": T_REJECTED,
             "robot_detail": T_DETAIL}

    def pub(key, value):
        asyncio.run_coroutine_threadsafe(publish(topic[key], value, log=key not in ("robot_status", "robot_detail")), loop)
    sim = sim_io.SimIO(char_sec=args.char_sec, log=lambda m: print(f"  {m}"))
    fsm = F.HanseokFSM(sim, N.Bridge(pub, log=lambda m: print(f"  [FSM] {m}")).outputs(reject_topic=True), F.Config())
    threading.Thread(target=fsm.run_forever, args=(threading.Event(),), daemon=True).start()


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
        if heartbeat and fsm is not None:
            fsm.heartbeat()
        elif heartbeat:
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


async def draw_portrait(data):
    """가짜 로봇: 붓 초상화. 획(+이름 글자)마다 진행률 1…total, 마지막에 완료 (실제: ros2_ws/tools/draw_portrait.py run())."""
    try:
        m = json.loads(data)
        total = int(m["total"])
    except (ValueError, KeyError, TypeError):
        print("  초상화 JSON이 아님 → write_done(false)")
        await publish(T_DONE, False)
        return
    await publish(T_STATUS, "writing")
    for i in range(1, total + 1):
        await asyncio.sleep(args.stroke_sec)
        if silent:
            print("  (무응답 모드: 진행률을 보내지 않음)")
            return
        await publish(T_PROGRESS, i, log=(i == total or i % 10 == 0))
    await asyncio.sleep(0.3)
    await publish(T_DONE, True)
    await publish(T_STATUS, "idle")


async def admin(data):
    """가짜 로봇: 관리자 명령 처리 (실제 노드가 해야 할 동작의 예시)"""
    global admin_job
    try:
        m = json.loads(data)
    except ValueError:
        m = {"cmd": data}
    cid, cmd = m.get("id"), m.get("cmd")
    res = lambda ok, msg: publish(T_ADMIN_RESULT, json.dumps({"id": cid, "cmd": cmd, "ok": ok, "msg": msg}, ensure_ascii=False))
    if cmd == "stop":
        cancel_job()
        if admin_job and not admin_job.done():
            admin_job.cancel()
        await publish(T_STATUS, "idle")
        return await res(True, "남은 동작 취소")
    if cmd in ("pause", "resume"):
        return await res(True, "일시정지" if cmd == "pause" else "재개")
    if cmd not in MOVING:
        return await res(False, f"모르는 명령 {cmd}")
    if last.get(T_STATUS) in ("writing", "busy") or (admin_job and not admin_job.done()):
        return await res(False, "작업 중이라 거절")

    async def run():
        await publish(T_STATUS, "busy")           # 관리자 동작 중: 화면은 복귀·관람객 전송을 막는다
        try:
            await asyncio.sleep(ADMIN_SEC[cmd])
            await res(not admin_fail, "가짜 실패 (a 모드)" if admin_fail else "완료")
        finally:
            if last.get(T_STATUS) == "busy":
                await publish(T_STATUS, "idle")
    admin_job = asyncio.create_task(run())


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
                if fsm is not None:
                    fsm.submit_text(text)
                    continue
                if admin_job and not admin_job.done():   # 관리자 동작 중에는 쓰기 거절 (실제 노드도 이렇게)
                    print("  관리자 동작 중이라 쓰기 거절 → write_rejected")
                    await publish(T_REJECTED, "관리자 동작 중")
                    continue
                cancel_job()
                job = asyncio.create_task(write(text))
            elif op == "publish" and m.get("topic") == T_PORTRAIT:
                data = m["msg"]["data"]
                try:
                    info = json.loads(data)
                    print(f"[수신] {T_PORTRAIT} 이름 '{info.get('name')}', 진행률 끝 {info.get('total')} ({len(data)} B)")
                except ValueError:
                    print(f"[수신] {T_PORTRAIT} (JSON 아님)")
                if fsm is not None:                  # 로봇 노드와 같은 길 (12/15)
                    import hanseokbot_node as N
                    N.Bridge.on_draw_portrait(fsm, data)
                    continue
                if admin_job and not admin_job.done():
                    await publish(T_DONE, False)
                    continue
                cancel_job()
                job = asyncio.create_task(draw_portrait(data))
            elif op == "publish" and m.get("topic") == T_ADMIN_CMD:
                print(f"[수신] {T_ADMIN_CMD} = {m['msg']['data']}")
                if fsm is not None:
                    import hanseokbot_node as N
                    N.Bridge.on_admin_cmd(fsm, m["msg"]["data"])
                    continue
                await admin(m["msg"]["data"])
            elif op == "call_service" and m.get("service") == "/rosapi/subscribers":
                subs = [] if no_node or m.get("args", {}).get("topic") != T_ADMIN_CMD else ["/fake_robot"]
                await ws.send(json.dumps({"op": "service_response", "id": m.get("id"), "service": m["service"],
                                          "result": True, "values": {"subscribers": subs}}))
            elif op == "call_service" and m.get("service") == "/rosapi/services":
                srvs = ["/rosapi/subscribers", "/rosapi/services"] + ([] if no_stop else [SRV_STOP])
                await ws.send(json.dumps({"op": "service_response", "id": m.get("id"), "service": m["service"],
                                          "result": True, "values": {"services": srvs}}))
            elif op == "call_service" and m.get("service") == SRV_STOP and no_stop:
                print(f"[수신] {SRV_STOP} → 서비스 없음 흉내로 실패")
                await ws.send(json.dumps({"op": "service_response", "id": m.get("id"), "service": SRV_STOP,
                                          "result": False, "values": f"Service {SRV_STOP} does not exist"}))
            elif op == "call_service" and m.get("service") == SRV_STOP:
                print(f"[수신] {SRV_STOP} {m.get('args')}")
                if sim is not None:
                    sim.stop_motion()             # 드라이버 정지 흉내. 노드는 같이 오는 admin_cmd stop으로 정리한다
                cancel_job()
                if admin_job and not admin_job.done():
                    admin_job.cancel()
                await ws.send(json.dumps({"op": "service_response", "id": m.get("id"), "service": SRV_STOP, "result": True, "values": {"success": True}}))
            elif op == "call_service":
                await ws.send(json.dumps({"op": "service_response", "id": m.get("id"), "service": m.get("service"), "result": False, "values": {}}))
    except websockets.ConnectionClosed:
        pass
    finally:
        clients.pop(ws, None)
        print(f"[끊김] 화면 연결 종료 ({len(clients)}개)")


async def keyboard():
    """터미널 명령 처리 (한 줄씩)"""
    global silent, heartbeat, admin_fail, no_node, no_stop
    loop = asyncio.get_running_loop()
    while True:
        line = await loop.run_in_executor(None, sys.stdin.readline)
        if not line:            # 입력이 닫히면(백그라운드 실행 등) 명령 받기만 멈춘다
            await asyncio.Future()
        cmd = line.strip().lower()
        if fsm is not None and cmd in ("p", "e", "c", "g", "k", "r"):
            import hanseokbot_node as N
            N.sim_command(fsm, sim, {"k": "n"}.get(cmd, cmd))
            continue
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
        elif cmd == "a":
            admin_fail = not admin_fail; print(f"  관리자 명령 실패 모드: {'켬' if admin_fail else '끔'}")
        elif cmd == "n":
            no_node = not no_node; print(f"  로봇 노드 없음: {'켬' if no_node else '끔'}")
        elif cmd == "x":
            no_stop = not no_stop; print(f"  정지 서비스 없음: {'켬' if no_stop else '끔'}")
        elif cmd == "q":
            raise SystemExit
        elif cmd:
            print("  명령: p(붓펜 낙하) e(오류) f(실패) s(무응답) h(로봇 노드 멈춤) i(정상화) a(관리자 명령 실패) n(노드 없음) x(정지 서비스 없음) q(종료)")


async def main():
    global args, no_node, no_stop
    ap = argparse.ArgumentParser(description="가짜 rosbridge + 가짜 로봇")
    ap.add_argument("--port", type=int, default=9090)
    ap.add_argument("--char-sec", type=float, default=1.5, help="글자 하나 쓰는 데 걸리는 시간(초)")
    ap.add_argument("--stroke-sec", type=float, default=0.3, help="붓 초상화 획 하나 그리는 데 걸리는 시간(초)")
    ap.add_argument("--no-node", action="store_true", help="처음부터 '로봇 노드 없음' (n 명령과 같음)")
    ap.add_argument("--no-stop", action="store_true", help="처음부터 '정지 서비스 없음' (x 명령과 같음)")
    ap.add_argument("--fsm", action="store_true", help="가짜 로봇 대신 로봇 노드의 FSM 코어 + 가짜 로봇 동작(sim_io)으로")
    args = ap.parse_args()
    no_node, no_stop = args.no_node, args.no_stop
    if args.fsm:
        start_fsm(asyncio.get_running_loop())
    async with websockets.serve(handler, "127.0.0.1", args.port):
        print(f"가짜 rosbridge → ws://localhost:{args.port}  (글자당 {args.char_sec}초)")
        print("명령: p(붓펜 낙하) e(오류) f(실패) s(무응답) h(로봇 노드 멈춤) i(정상화) a(관리자 명령 실패) n(노드 없음) x(정지 서비스 없음) q(종료) + Enter")
        asyncio.create_task(heartbeat_loop())
        await keyboard()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        print("종료")
