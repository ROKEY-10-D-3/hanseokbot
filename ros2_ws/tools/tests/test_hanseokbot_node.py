"""hanseokbot_node 연결부(Bridge)와 sim_io 시험. rclpy 없이 돈다 (노드의 rclpy 부분은 ROS PC 확인 필요)."""
import json
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fsm_core as F  # noqa: E402
import hanseokbot_node as N  # noqa: E402
import hmi_topics as T  # noqa: E402
import sim_io  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]


def test_topic_names_match_hmi_config():
    js = (ROOT / 'hmi/static/js/config.js').read_text()
    for key, (name, typ) in T.TOPICS.items():
        if key == 'robot_detail':                          # 화면 표시는 나중 (노드만 발행)
            continue
        assert f"name: '{name}'" in js and f"type: '{typ}'" in js.split(f"name: '{name}'")[1][:60], key
    assert f"name: '{T.SRV_STOP}'" in js
    for tool in ('hmi/tools/fake_robot.py', 'hmi/tools/mock_rosbridge.py'):
        src = (ROOT / tool).read_text()
        for key, (name, _) in T.TOPICS.items():
            if key == 'robot_detail' and tool.endswith('fake_robot.py'):
                continue
            assert f'"{name}"' in src, (tool, name)
        assert f'"{T.SRV_STOP}"' in src
    assert 'TEMP_' not in js


def run(fsm, until, timeout=10):
    stop = threading.Event()
    t = threading.Thread(target=fsm.run_forever, args=(stop,), daemon=True)
    t.start()
    end = time.monotonic() + timeout
    while time.monotonic() < end and not until():
        time.sleep(0.02)
    return stop, t


def make(char_sec=0.03, **kw):
    sent = []
    br = N.Bridge(lambda k, v: sent.append((k, v)), log=lambda m: None)
    io = sim_io.SimIO(char_sec=char_sec, admin_sec={k: 0.03 for k in sim_io.ADMIN_SEC}, warmup_sec=0.01,
                      tick=0.005, reconnect_after=0.05, log=lambda m: None, **kw)
    fsm = F.HanseokFSM(io, br.outputs(), F.Config(dry_after_s=999))
    return fsm, io, sent


def of(sent, key):
    return [v for k, v in sent if k == key]


def test_bridge_write_flow_with_sim():
    fsm, io, sent = make()
    stop, t = run(fsm, lambda: fsm.state == F.State.IDLE)
    N.Bridge.on_write_text(fsm, '사랑해 대한민국')
    end = time.monotonic() + 10
    while not of(sent, 'write_done') and time.monotonic() < end:
        time.sleep(0.02)
    stop.set(); t.join(2)
    assert of(sent, 'write_progress') == [1, 2, 3, 4, 5, 6, 7]
    assert of(sent, 'write_done') == [True]
    st = of(sent, 'robot_status')
    assert st[0] == 'idle' and 'writing' in st and st[-1] == 'idle'
    assert io.calls.count('pick') == 1 and io.calls.count('stroke') == 7 * sim_io.STROKES_PER_CHAR


def test_bridge_admin_json_and_reject_while_busy():
    fsm, io, sent = make()
    stop, t = run(fsm, lambda: fsm.state == F.State.IDLE)
    N.Bridge.on_admin_cmd(fsm, json.dumps({'id': 17, 'cmd': 'pen_pick'}))
    N.Bridge.on_write_text(fsm, '봇')                       # 관리자 동작 중 → write_done(false)
    N.Bridge.on_admin_cmd(fsm, json.dumps({'id': 18, 'cmd': 'home'}))   # 한 번에 하나
    end = time.monotonic() + 5
    while len(of(sent, 'admin_result')) < 2 and time.monotonic() < end:
        time.sleep(0.02)
    stop.set(); t.join(2)
    res = [json.loads(r) for r in of(sent, 'admin_result')]
    assert {'id': 18, 'cmd': 'home', 'ok': False, 'msg': '작업 중'} in res
    assert {'id': 17, 'cmd': 'pen_pick', 'ok': True, 'msg': '펜 집음'} in res
    assert of(sent, 'write_done') == [False]
    assert 'busy' in of(sent, 'robot_status')


def test_bridge_admin_plain_string_and_unknown():
    fsm, io, sent = make()
    N.Bridge.on_admin_cmd(fsm, 'nope')
    assert json.loads(of(sent, 'admin_result')[0]) == {'id': None, 'cmd': 'nope', 'ok': False, 'msg': '모르는 명령 nope'}


def test_reject_topic_output():
    sent = []
    out = N.Bridge(lambda k, v: sent.append((k, v))).outputs(reject_topic=True)
    out.reject('글자 데이터 없음 닳')
    assert sent == [('write_rejected', '글자 데이터 없음 닳')]


def test_sim_commands_pen_drop_during_write():
    fsm, io, sent = make(char_sec=0.3)
    stop, t = run(fsm, lambda: fsm.state == F.State.IDLE)
    N.Bridge.on_write_text(fsm, '사랑해')
    end = time.monotonic() + 5
    while not of(sent, 'write_progress') and time.monotonic() < end:
        time.sleep(0.01)
    assert N.sim_command(fsm, io, 'p')
    while fsm.state != F.State.ERROR and time.monotonic() < end:
        time.sleep(0.01)
    time.sleep(0.1)
    stop.set(); t.join(2)
    assert fsm.state == F.State.ERROR and of(sent, 'write_done') == [False]
    assert of(sent, 'pen_dropped') == [True] and of(sent, 'robot_status')[-1] == 'error'
    assert 'lift_if_touching' in io.calls


def test_sim_comm_lost_resumes():
    fsm, io, sent = make()
    stop, t = run(fsm, lambda: fsm.state == F.State.IDLE)
    N.sim_command(fsm, io, 'c')
    N.Bridge.on_write_text(fsm, '봇')
    end = time.monotonic() + 5
    while not of(sent, 'write_done') and time.monotonic() < end:
        time.sleep(0.02)
    stop.set(); t.join(2)
    assert of(sent, 'write_done') == [True] and 'wait_reconnect' in io.calls


def test_detail_and_reject_published():
    sent = []
    br = N.Bridge(lambda k, v: sent.append((k, v)), log=lambda m: None)
    io = sim_io.SimIO(char_sec=0.01, admin_sec={k: 0.01 for k in sim_io.ADMIN_SEC}, warmup_sec=0.0, tick=0.002,
                      pen_in_hand=True, log=lambda m: None)
    fsm = F.HanseokFSM(io, br.outputs(reject_topic=True), F.Config(glyphs=set('봇')))
    fsm.init()
    fsm.submit_text('없음'); fsm.run_once(0)
    assert of(sent, 'write_rejected') and not of(sent, 'write_done')
    fsm.submit_text('봇'); fsm.run_once(0)
    d = [json.loads(x) for x in of(sent, 'robot_detail')]
    assert any(x['state'] == 'WRITE' and x['strokes'] == 3 for x in d)
    assert d[-1]['state'] == 'IDLE' and d[-1]['pen'] == 'hand'
