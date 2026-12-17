"""bringup_all.launch.py 구조 시험. ROS launch 패키지가 없는 곳에서도 돌도록 launch 모듈을 흉내 낸다.
실제 실행(프로세스·재시작·Ctrl+C)은 ROS PC에서 확인 필요."""
import importlib.util
import sys
import types
from pathlib import Path

import pytest

LAUNCH = Path(__file__).resolve().parents[2] / 'launch' / 'bringup_all.launch.py'


class Rec:
    def __init__(self, *a, **kw):
        self.a, self.kw = a, kw


class Conf:
    values = {}

    def __init__(self, name):
        self.name = name

    def perform(self, ctx):
        return self.values[self.name]


def load(monkeypatch):
    launch = types.ModuleType('launch')
    actions = types.ModuleType('launch.actions')
    events = types.ModuleType('launch.events')
    subs = types.ModuleType('launch.substitutions')
    launch.LaunchDescription = Rec
    for n in ('DeclareLaunchArgument', 'EmitEvent', 'ExecuteProcess', 'LogInfo', 'OpaqueFunction',
              'SetEnvironmentVariable', 'RegisterEventHandler'):
        setattr(actions, n, type(n, (Rec,), {}))
    events.Shutdown = type('Shutdown', (Rec,), {})
    subs.LaunchConfiguration = Conf
    handlers = types.ModuleType('launch.event_handlers')
    handlers.OnProcessExit = type('OnProcessExit', (Rec,), {})
    lros = types.ModuleType('launch_ros')
    lros_actions = types.ModuleType('launch_ros.actions')
    lros_actions.Node = type('Node', (Rec,), {})
    for k, m in {'launch': launch, 'launch.actions': actions, 'launch.events': events, 'launch.event_handlers': handlers,
                 'launch.substitutions': subs, 'launch_ros': lros, 'launch_ros.actions': lros_actions}.items():
        monkeypatch.setitem(sys.modules, k, m)
    spec = importlib.util.spec_from_file_location('bringup_all', LAUNCH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod.shutil, 'which', lambda b: f'/usr/bin/{b}')   # 키오스크 브라우저가 있다고 침
    return mod


def run(mod, **over):
    ld = mod.generate_launch_description()
    defaults = {a.a[0]: a.kw['default_value'] for a in ld.a[0] if type(a).__name__ == 'DeclareLaunchArgument'}
    Conf.values = {**defaults, **over}
    out = mod._setup(None)
    procs = []
    for x in out:
        if type(x).__name__ == 'RegisterEventHandler':          # 드라이버 응답 확인(driver_ready)이 성공해야 노드를 켬
            h = x.a[0].kw
            ok = h['on_exit'](types.SimpleNamespace(returncode=0), None)
            bad = h['on_exit'](types.SimpleNamespace(returncode=1), None)
            assert not any(type(b).__name__ == 'ExecuteProcess' for b in bad)
            assert any(type(b).__name__ == 'EmitEvent' for b in bad)       # 준비 실패 → 전체 종료
            procs += [(p, h['target_action'].kw['name']) for p in ok]
        elif type(x).__name__ in ('ExecuteProcess', 'Node'):
            procs.append((x, 0))
    return {p.kw['name']: (p, d) for p, d in procs}


def test_default_mode_is_real(monkeypatch):
    p = run(load(monkeypatch))
    assert 'mode:=real' in p['dsr_driver'][0].kw['cmd']
    assert p['hmi_server'][0].kw['additional_env'] == {'HANSEOKBOT_MODE': 'real'}
    sh = (LAUNCH.parents[2] / 'scripts' / 'run_hanseokbot.sh').read_text()
    assert '\nMODE=real' in sh                                         # 스크립트 기본값도 같아야 함


def test_fake_mode(monkeypatch):
    p = run(load(monkeypatch), mode='fake')
    assert p['hmi_server'][0].kw['additional_env'] == {'HANSEOKBOT_MODE': 'fake'}
    assert set(p) == {'rosbridge_websocket', 'rosapi', 'hmi_server', 'hanseokbot_node'}
    node = p['hanseokbot_node'][0]
    assert 'robot:=sim' in node.kw['cmd'] and node.kw['respawn'] is False
    rb = p['rosbridge_websocket'][0]
    assert rb.kw['executable'] == 'rosbridge_websocket' and rb.kw['parameters'] == [{'port': 9090}]
    assert rb.kw['respawn'] and p['rosapi'][0].kw['respawn'] and p['hmi_server'][0].kw['respawn']
    assert Path(node.kw['cmd'][1]).exists()                            # 노드 경로가 맞는지
    assert (Path(p['hmi_server'][0].kw['cwd']) / 'server.py').exists()


def test_real_mode_driver_shutdown_and_delay(monkeypatch):
    p = run(load(monkeypatch), mode='real', kiosk='true')
    assert set(p) == {'dsr_driver', 'rosbridge_websocket', 'rosapi', 'hmi_server', 'driver_ready', 'hanseokbot_node', 'kiosk'}
    drv = p['dsr_driver'][0]
    assert 'host:=192.168.1.100' in drv.kw['cmd'] and 'mode:=real' in drv.kw['cmd']
    assert any(type(e).__name__ == 'EmitEvent' for e in drv.kw['on_exit'])
    assert drv.kw['cmd'][1].endswith('driver_guard.py') and Path(drv.kw['cmd'][1]).exists()
    assert Path(p['driver_ready'][0].kw['cmd'][1]).exists()
    node, after = p['hanseokbot_node']
    assert 'robot:=real' in node.kw['cmd'] and after == 'driver_ready' and node.kw['respawn'] is False


def test_virtual_host_and_fake_robot(monkeypatch):
    p = run(load(monkeypatch), mode='virtual')
    assert 'host:=127.0.0.1' in p['dsr_driver'][0].kw['cmd']
    p = run(load(monkeypatch), mode='fake', fake_robot='true')
    assert 'fake_robot' in p and Path(p['fake_robot'][0].kw['cmd'][1]).as_posix().endswith('hmi/tools/fake_robot.py')


def test_bad_mode(monkeypatch):
    with pytest.raises(RuntimeError):
        run(load(monkeypatch), mode='nope')


def test_kiosk_default_on_for_real_only(monkeypatch):        # 12/15 사용자: real은 기본 전체 화면
    assert 'kiosk' in run(load(monkeypatch), mode='real')
    assert 'kiosk' not in run(load(monkeypatch), mode='real', kiosk='false')
    assert 'kiosk' not in run(load(monkeypatch), mode='fake')            # fake 기본 끔
    assert 'kiosk' not in run(load(monkeypatch), mode='virtual')
    assert 'kiosk' in run(load(monkeypatch), mode='fake', kiosk='true')


def test_kiosk_skipped_when_browser_missing(monkeypatch):
    mod = load(monkeypatch)
    monkeypatch.setattr(mod.shutil, 'which', lambda b: None)
    assert 'kiosk' not in run(mod, mode='real')                         # 경고만, 나머지는 계속


def test_smooth_air_opt_in(monkeypatch):
    mod = load(monkeypatch)
    assert 'smooth_air:=false' in run(mod, mode='real')['hanseokbot_node'][0].kw['cmd']
    p = run(mod, mode='virtual', smooth_air='true')
    assert 'smooth_air:=true' in p['hanseokbot_node'][0].kw['cmd']
