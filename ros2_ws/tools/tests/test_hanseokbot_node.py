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
    qt = (ROOT / 'hmi/admin_qt/config.py').read_text()
    for key, (name, typ) in T.TOPICS.items():
        if key == 'robot_detail':                          # 화면 표시는 나중 (노드만 발행)
            continue
        if key in T.ADMIN_KEYS:                            # 관리자 명령·결과는 PyQt 앱 (12/15)
            assert f'"{name}"' in qt, key
            continue
        assert f"name: '{name}'" in js and f"type: '{typ}'" in js.split(f"name: '{name}'")[1][:60], key
    for key in ('robot_status', 'write_progress', 'write_done', 'pen_dropped'):
        assert f'"{T.name(key)}"' in qt, key                # PyQt 앱도 상태·진행률을 봄
    assert f'"{T.SRV_STOP}"' in qt
    for tool in ('hmi/tools/fake_robot.py', 'hmi/tools/mock_rosbridge.py'):
        src = (ROOT / tool).read_text()
        for key, (name, _) in T.TOPICS.items():
            if key == 'robot_detail' and tool.endswith('fake_robot.py'):
                continue
            assert f'"{name}"' in src, (tool, name)
        assert f'"{T.SRV_STOP}"' in src
    for f in (js, qt):
        assert 'TEMP_' not in f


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
    assert d[-1]['state'] == 'IDLE' and d[-1]['pen'] == 'holder'   # 12/15: 쓰고 나면 꽂음


# ---- 1초 상태 발행 지키기 (화면 잠금 ROBOT_STATUS_STALE_MS 5000, 사용자 결정 2026-12-14)

def _stale_ms():
    import re
    js = (ROOT / 'hmi/static/js/config.js').read_text()
    m = re.search(r'ROBOT_STATUS_STALE_MS:\s*([^,\n]+)', js)
    v = m.group(1).strip()
    return None if v == 'null' else float(eval(v))   # noqa: S307 - 숫자식만 (예: 5000, 5 * 1000)


def test_status_period_fits_hmi_lock():
    stale = _stale_ms()
    assert stale is not None, '화면 잠금이 꺼짐: 켜기로 정했음 (12/14)'
    assert T.STATUS_PERIOD_S * 1000 * 3 <= stale        # 두 번 놓쳐도 안 잠김
    assert T.STATUS_GAP_WARN_S * 1000 < stale


def test_status_period_timer_in_node_source():
    src = (Path(N.__file__)).read_text()
    assert 'create_timer(T.STATUS_PERIOD_S, StatusBeat(' in src


def test_status_period_heartbeat_in_mock_fsm():
    src = (ROOT / 'hmi/tools/mock_rosbridge.py').read_text()
    assert 'fsm.heartbeat' in src


def test_heartbeat_not_blocked_by_busy_fsm():
    # FSM 스레드가 잠금을 쥔 채 오래 막혀 있어도 상태는 바로 나가야 함
    fsm, io, sent = make()
    stop, t = run(fsm, lambda: fsm.state == F.State.IDLE)
    held = threading.Event()
    release = threading.Event()

    def hog():
        with fsm._lock:
            held.set()
            release.wait(5)
    threading.Thread(target=hog, daemon=True).start()
    held.wait(1)
    t0 = time.monotonic()
    done = threading.Event()
    threading.Thread(target=lambda: (fsm.heartbeat(), done.set()), daemon=True).start()
    assert done.wait(0.5) and time.monotonic() - t0 < 0.5
    assert of(sent, 'robot_status')[-1] == 'idle'
    release.set()
    stop.set()
    t.join(2)


def test_heartbeat_during_long_write_keeps_writing_status():
    fsm, io, sent = make(char_sec=0.3)
    stop, t = run(fsm, lambda: fsm.state == F.State.IDLE)
    N.Bridge.on_write_text(fsm, '사랑해')
    end = time.monotonic() + 3
    while time.monotonic() < end and fsm.state != F.State.WRITE:
        time.sleep(0.01)
    n0 = len(of(sent, 'robot_status'))
    for _ in range(3):
        fsm.heartbeat()
    assert of(sent, 'robot_status')[n0:] == ['writing'] * 3
    stop.set()
    fsm.submit_admin(None, 'stop')
    t.join(3)


def test_heartbeat_sends_status_even_if_detail_fails():
    st, logs = [], []
    out = F.Outputs(status=st.append, progress=lambda n: None, done=lambda ok: None, pen_dropped=lambda b: None,
                    admin_result=lambda *a: None, log=logs.append,
                    detail=lambda d: (_ for _ in ()).throw(RuntimeError('boom')))
    fsm = F.HanseokFSM(sim_io.SimIO(log=lambda m: None), out, F.Config())
    fsm._state = F.State.IDLE
    fsm.heartbeat()
    assert st == ['idle'] and any('heartbeat 일부 실패' in m for m in logs)


def test_status_beat_warns_on_gap_and_swallows_errors():
    now = [0.0]
    warns = []

    class Bad:
        def heartbeat(self):
            raise RuntimeError('x')
    b = N.StatusBeat(Bad(), warn=warns.append, clock=lambda: now[0])
    b()
    now[0] = 1.0
    b()
    assert len(warns) == 2 and all('상태 발행 실패' in w for w in warns)
    now[0] = 4.0                                            # 3초 간격 → 경고
    b()
    assert any('간격 3.0초' in w for w in warns)



def test_bridge_draw_portrait_with_sim():                   # 12/15 /hanseokbot/draw_portrait
    import json
    fsm, io, sent = make()
    stop, t = run(fsm, lambda: fsm.state == F.State.IDLE)
    job = {'portrait': {'strokes': [[[30, 30, 1.0]], [[40, 40, 1.0]], [[50, 50, 1.0]]]},
           'name': {'text': '봇', 'cells': [{'ch': '봇', 'x': 150, 'y': 110, 'size': 15}]}}
    N.Bridge.on_draw_portrait(fsm, json.dumps({'id': 1, 'name': '봇', 'total': 4, 'job': job}))
    end = time.monotonic() + 10
    while not of(sent, 'write_done') and time.monotonic() < end:
        time.sleep(0.02)
    stop.set(); t.join(2)
    assert of(sent, 'write_progress') == [1, 2, 3, 4] and of(sent, 'write_done') == [True]
    assert 'writing' in of(sent, 'robot_status')


def test_bridge_draw_portrait_bad_message():
    fsm, io, sent = make()
    fsm.init()
    for bad in ('not json', '{"id": 1}', '{"job": 3}'):
        N.Bridge.on_draw_portrait(fsm, bad)
    assert of(sent, 'write_done') == [False] * 3 and fsm.state == F.State.IDLE


def test_status_beat_warns_once_when_stuck_in_init():       # 12/15 실기: 첫 시작에서 INIT에 멈춤 → 로그로 알림
    now = [0.0]
    warns = []

    class Stuck:
        state = F.State.INIT
        def heartbeat(self): pass
    b = N.StatusBeat(Stuck(), warn=warns.append, clock=lambda: now[0])
    for t in range(0, 40):
        now[0] = float(t)
        b()
    hits = [w for w in warns if 'INIT' in w]
    assert len(hits) == 1 and '노드만 다시 켜세요' in hits[0]


# ------------------------------------------------ 그리퍼 폭 감시 경고 (8차 실기 12/15: pymodbus 없음 → 폭 토픽 없음, 노드는 조용했음)
class _W:
    def __init__(self, w):
        self.w = w

    def width(self, max_age=2.0):
        return self.w


def test_grip_watch_warns_without_pymodbus():
    import hanseokbot_node as N
    assert any('pymodbus 없음' in m for m in N.gripper_watch_warnings(None, find_spec=lambda name: None))
    assert N.gripper_watch_warnings(None, find_spec=lambda name: object()) == []


def test_grip_watch_warns_when_no_width_topic():
    import hanseokbot_node as N
    assert any('/onrobot_joint_states 안 옴' in m for m in N.gripper_watch_warnings(_W(None)))
    assert N.gripper_watch_warnings(_W(30.0)) == []


def test_sim_uses_real_stroke_counts():                      # 12/16: 가짜 로봇도 화면 미리보기와 획 수가 같게
    io = sim_io.SimIO(stroke_counts=lambda t: [5, 2])
    assert [len(st) for _, st in io.plan('마 이').chars] == [5, 2]

    def broken(t):
        raise RuntimeError('글자 데이터 없음')
    io = sim_io.SimIO(stroke_counts=broken, log=lambda m: None)
    assert [len(st) for _, st in io.plan('마이').chars] == [sim_io.STROKES_PER_CHAR] * 2
