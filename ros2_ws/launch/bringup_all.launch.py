"""bringup_all.launch.py — 한석봇 전체를 한 번에 띄운다 (인계 문서 7절). 패키지 빌드 없이 파일 경로로 실행.

  scripts/run_hanseokbot.sh mode:=fake domain:=99          # 드라이버 없이 (가짜 로봇 동작), 실제 로봇과 분리
  scripts/run_hanseokbot.sh mode:=virtual                   # 가상 드라이버(에뮬레이터) + 실제 로봇 동작 코드
  scripts/run_hanseokbot.sh                                 # 기본 mode:=real 실제 로봇 (+ 전체 화면 브라우저 기본, kiosk:=false로 끔). 사람이 비상정지 버튼 옆에 있을 때만
  (스크립트 없이: source 다 한 셸에서 ros2 launch ros2_ws/launch/bringup_all.launch.py mode:=fake)

띄우는 것과 순서 (7-1)
  1 두산 드라이버 + RG2   mode real·virtual만. driver_guard.py가 맡음: 남은 드라이버 검사 → 켜기 → 로봇 노드 뒤에 끄기.
                          죽으면 전체 종료 (로봇과 끊긴 채 나머지만 돌면 위험)
  2 rosbridge + rosapi    각각 죽으면 2초 뒤 다시 (화면이 알아서 다시 연결). rosapi는 화면의 노드·정지 서비스 표시
  3 HMI 서버 server.py    죽으면 2초 뒤 다시 (DB는 그대로)
  4 로봇 노드             real·virtual: hanseokbot_node robot:=real (driver_probe.py가 드라이버 응답을 확인한 뒤)
                          fake: hanseokbot_node robot:=sim (fake_robot:=true면 예전 fake_robot.py)
                          죽어도 다시 띄우지 않음: 스스로 다시 움직이지 않는다는 규칙 (FSM_DESIGN 4절 2)
  5 브라우저 키오스크     mode real 기본 켬, fake·virtual은 kiosk:=true일 때만. 서버가 응답한 뒤 띄움, 죽으면 다시

Ctrl+C 한 번이면 전부 끈다: 노드가 하던 동작을 정지하고 끝냄 → 그다음 드라이버 → 남은 것이 없는지 확인.
창을 닫아 버렸거나 남은 것이 있으면 scripts/stop_hanseokbot.sh.
[확인 필요: ROS PC] 이 파일 전체 (이 저장소 작업 환경에는 ROS가 없어 문법·구조만 확인함).
"""
import shutil
import os
from pathlib import Path

from launch import LaunchDescription
from launch.actions import (DeclareLaunchArgument, EmitEvent, ExecuteProcess, LogInfo, OpaqueFunction,
                            RegisterEventHandler, SetEnvironmentVariable)
from launch.event_handlers import OnProcessExit
from launch.events import Shutdown
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

ROOT = Path(__file__).resolve().parents[2]           # 저장소 루트 (ros2_ws/launch/ → ../..)
HMI = ROOT / 'hmi'
TOOLS = ROOT / 'ros2_ws' / 'tools'

HOSTS = {'real': '192.168.1.100', 'virtual': '127.0.0.1'}   # 인계 문서 5-1


def _setup(context):
    a = {k: LaunchConfiguration(k).perform(context) for k in
         ('mode', 'host', 'port', 'model', 'rosbridge_port', 'kiosk', 'browser', 'fake_robot', 'char_sec', 'smooth_air',
          'driver_timeout')}
    mode = a['mode']
    if mode not in ('real', 'virtual', 'fake'):
        raise RuntimeError(f"mode는 real / virtual / fake (받은 값 {mode!r})")
    out = [LogInfo(msg=f"한석봇 bringup: mode={mode}, ROS_DOMAIN_ID={LaunchConfiguration('domain').perform(context)}")]

    # 1 두산 드라이버 (real·virtual)
    if mode in ('real', 'virtual'):
        host = a['host'] or HOSTS[mode]
        # 제어권 기능을 넣은 드라이버(scripts/build_driver_patch.sh)가 있으면 드라이버에만 겹쳐 쓴다. 없으면 원래 드라이버
        patched = Path(os.environ.get('DRIVER_WS') or Path.home() / 'ws_cobot_pjt' / 'hanseok_driver_ws') / 'install' / 'local_setup.bash'
        overlay = ['bash', '-c', f'source "{patched}" && exec "$@"', 'driver'] if patched.exists() else []
        out.append(ExecuteProcess(
            cmd=['python3', str(TOOLS / 'driver_guard.py'), '--', *overlay, 'ros2', 'launch', 'm0609_rg2_bringup', 'bringup.launch.py', f'mode:={mode}', f'host:={host}',
                 f"port:={a['port']}", f"model:={a['model']}"],
            name='dsr_driver', output='screen',
            sigterm_timeout='30', sigkill_timeout='10',    # 로봇 노드가 끝난 뒤 드라이버를 끄고 확인할 시간 (driver_guard)
            on_exit=[LogInfo(msg='두산 드라이버가 꺼짐 → 전체 종료'), EmitEvent(event=Shutdown(reason='driver exited'))]))

    # 2 rosbridge + rosapi: 실행 파일을 직접 띄운다. 예전처럼 rosbridge_websocket_launch.xml을 ExecuteProcess로
    #   감싸면 respawn이 바깥 ros2 launch만 지켜서, 안쪽 rosbridge_websocket이 죽어도 다시 안 뜨고(rosapi가 살아
    #   있어 바깥이 안 끝남) 바깥을 죽이면 안쪽이 고아로 9090을 잡았음 (PR #20 ROS PC QA 1-7)
    out.append(Node(package='rosbridge_server', executable='rosbridge_websocket', name='rosbridge_websocket',
                    parameters=[{'port': int(a['rosbridge_port'])}], output='screen',
                    respawn=True, respawn_delay=2.0))
    out.append(Node(package='rosapi', executable='rosapi_node', name='rosapi', output='screen',
                    respawn=True, respawn_delay=2.0))
    if a['rosbridge_port'] != '9090':
        out.append(LogInfo(msg=f"rosbridge 포트 {a['rosbridge_port']}: hmi/static/js/config.js ROSBRIDGE_URL도 바꿔야 함"))

    # 3 HMI 서버
    out.append(ExecuteProcess(cmd=['python3', 'server.py'], cwd=str(HMI), name='hmi_server', output='screen',
                              additional_env={'HANSEOKBOT_MODE': mode},      # real이 아니면 화면 맨 위에 모드 표시
                              respawn=True, respawn_delay=2.0))

    # 4 로봇 노드 (자동 재시작 안 함)
    if mode == 'fake' and a['fake_robot'] == 'true':
        node = ExecuteProcess(cmd=['python3', str(HMI / 'tools' / 'fake_robot.py')], name='fake_robot',
                              output='screen', respawn=False)
    else:
        robot = 'sim' if mode == 'fake' else 'real'
        node = ExecuteProcess(
            cmd=['python3', str(TOOLS / 'hanseokbot_node.py'), '--ros-args', '-p', f'robot:={robot}',
                 '-p', f"char_sec:={a['char_sec']}", '-p', f"smooth_air:={a['smooth_air']}"],
            name='hanseokbot_node', output='screen', respawn=False, sigterm_timeout='15')
    if mode == 'fake':
        out.append(node)
    else:
        # 시간이 아니라 확인으로 순서를 정한다 (12/16): 드라이버가 실제로 대답하고 '대기'일 때 로봇 노드를 켠다
        ready = ExecuteProcess(cmd=['python3', str(TOOLS / 'driver_probe.py'), '--timeout', a['driver_timeout']],
                               name='driver_ready', output='screen')

        def after_ready(event, context):
            if event.returncode == 0:
                return [node]
            return [LogInfo(msg='두산 드라이버가 준비되지 않아 로봇 노드를 켜지 않음 → 전체 종료. 로봇 전원·비상정지·펜던트 상태를 확인하세요'),
                    EmitEvent(event=Shutdown(reason='driver not ready'))]
        out += [RegisterEventHandler(OnProcessExit(target_action=ready, on_exit=after_ready)), ready]

    # 5 키오스크: 기본은 mode real이면 켬, fake·virtual이면 끔 (12/15 사용자 결정). kiosk:=false / true로 바꿈
    kiosk = a['kiosk'] or ('true' if mode == 'real' else 'false')
    if kiosk == 'true' and not shutil.which(a['browser']):
        out.append(LogInfo(msg=f"경고: 키오스크 브라우저 '{a['browser']}'를 찾을 수 없음 → 전체 화면은 건너뜀 "
                               '(나머지는 계속). sudo snap install chromium 또는 browser:=google-chrome, '
                               '직접 열기: http://localhost:8000'))
        kiosk = 'false'
    if kiosk == 'true':
        wait = 'until curl -s -o /dev/null http://localhost:8000; do sleep 1; done; '
        out.append(ExecuteProcess(
            cmd=['bash', '-c', wait + f"exec {a['browser']} --kiosk --noerrdialogs --disable-session-crashed-bubble "
                                      '--app=http://localhost:8000'],
            name='kiosk', output='log', respawn=True, respawn_delay=2.0, sigterm_timeout='3'))
    return out


def generate_launch_description():
    args = [
        DeclareLaunchArgument('mode', default_value='real', description='real / virtual / fake'),
        DeclareLaunchArgument('host', default_value='', description='로봇 IP (비우면 mode 기본값)'),
        DeclareLaunchArgument('port', default_value='12345'),
        DeclareLaunchArgument('model', default_value='m0609'),
        DeclareLaunchArgument('domain', default_value='70', description='ROS_DOMAIN_ID (99 = 실제 로봇과 분리 시험)'),
        DeclareLaunchArgument('rosbridge_port', default_value='9090'),
        DeclareLaunchArgument('kiosk', default_value='',
                              description='true면 브라우저 키오스크(전체 화면). 비우면 mode real은 켬, fake·virtual은 끔'),
        DeclareLaunchArgument('browser', default_value='chromium', description='키오스크 브라우저 실행 파일'),
        DeclareLaunchArgument('fake_robot', default_value='false', description='mode fake에서 예전 fake_robot.py'),
        DeclareLaunchArgument('smooth_air', default_value='false', choices=['true', 'false']),
        DeclareLaunchArgument('char_sec', default_value='1.5', description='mode fake: 글자당 초'),
        DeclareLaunchArgument('driver_timeout', default_value='90', description='드라이버가 대답할 때까지 기다리는 최대 초'),
    ]
    return LaunchDescription(args + [
        SetEnvironmentVariable('ROS_DOMAIN_ID', LaunchConfiguration('domain')),
        OpaqueFunction(function=_setup),
    ])
