"""hmi_topics.py — 한석봇 통신 이름표 (토픽·서비스·Action, 두산 드라이버 이름까지 여기 한 곳에서만 정한다).

가져다 쓰는 곳: hanseokbot_node.py · ros_api.py · robot_watch.py · hmi/admin_qt/config.py · hmi/tools/fake_robot.py · hmi/tools/mock_rosbridge.py
웹 화면 hmi/static/js/config.js는 파이썬을 못 읽어서 값을 따로 적는다 → 시험(hmi/tests/test_comm_names.py)이 여기와 같은지 본다.

결정 2026-12-14: 토픽은 /hanseokbot/ 아래 (두산 드라이버 /dsr01과 분리).
규약 설명: hmi/INTEGRATION.md §2, §2-1. 관리자 서비스·Action·RobotStatus(12/18)는 ros_api.py.
"""
NS = '/hanseokbot'

TOPICS = {
    'write_text': (f'{NS}/write_text', 'std_msgs/String'),        # 화면 → 로봇
    'write_progress': (f'{NS}/write_progress', 'std_msgs/Int32'),  # 로봇 → 화면, 공백 뺀 글자 수
    'write_done': (f'{NS}/write_done', 'std_msgs/Bool'),           # 로봇 → 화면
    'pen_dropped': (f'{NS}/pen_dropped', 'std_msgs/Bool'),         # 로봇 → 화면, 1초마다 true
    'robot_status': (f'{NS}/robot_status', 'std_msgs/String'),     # 로봇 → 화면, idle/writing/busy/error, 1초마다
    'admin_cmd': (f'{NS}/admin_cmd', 'std_msgs/String'),           # 화면 → 로봇, JSON {"id","cmd"}
    'admin_result': (f'{NS}/admin_result', 'std_msgs/String'),     # 로봇 → 화면, JSON {"id","cmd","ok","msg"}
    'write_rejected': (f'{NS}/write_rejected', 'std_msgs/String'), # 로봇 → 화면, 움직이기 전 거절 이유 (화면은 잠그지 않음)
    'robot_detail': (f'{NS}/robot_detail', 'std_msgs/String'),     # 로봇 → 관리자·관람객 화면, JSON 상세 상태 (관람객 작성 중 화면이 획 단위 진행에 씀: stroke·strokes·cur_char_*)
    'draw_portrait': (f'{NS}/draw_portrait', 'std_msgs/String'),   # 화면 → 로봇, JSON {"id","name","total","job"} (12/15 #27). 노드가 받음 (Bridge.on_draw_portrait)
}

# 서비스·Action·형식 있는 상태 (12/18, ros_api.py, hanseokbot_interfaces 패키지를 빌드했을 때만)
SERVICES = {
    'admin': (f'{NS}/admin', 'hanseokbot_interfaces/srv/AdminCommand'),       # 관리자 창 → 로봇: 짧은 명령 → ok·message
}
ACTIONS = {
    'write_job': (f'{NS}/write_job', 'hanseokbot_interfaces/action/WriteJob'),  # 글씨·초상화 한 작업 (진행·취소)
}
STATUS_TOPIC = (f'{NS}/status', 'hanseokbot_interfaces/msg/RobotStatus')        # 바뀔 때만 + 마지막 값 유지

# 관리자 명령·결과는 웹이 아니라 PyQt 앱(hmi/admin_qt/config.py)이 쓴다 (12/15 #27, 웹 로봇 조작 제거)
ADMIN_KEYS = ('admin_cmd', 'admin_result')

# ⚠ 1초 상태 발행 (robot_status). 화면은 이 상태가 ROBOT_STATUS_STALE_MS(hmi/static/js/config.js, 5000 ms,
#   2026-12-14 사용자 결정) 동안 안 오면 '로봇 응답 없음'으로 잠근다. 이 주기를 늘리거나 발행을 없애면 화면이
#   계속 잠긴다 → 그때는 config.js 값도 같이 바꿀 것. 시험: tests/test_hanseokbot_node.py test_status_period_*
STATUS_PERIOD_S = 1.0
GRIP_WATCH_CHECK_S = 10.0         # real 시작 뒤 이 시간에 그리퍼 폭(/onrobot_joint_states)이 안 오면 경고 (8차 실기: pymodbus 없음)
INIT_WARN_S = 20.0               # 노드가 INIT(드라이버 연결)에 이보다 오래 있으면 로그 경고 (12/15 실기: 첫 시작 멈춤)
STATUS_GAP_WARN_S = 2.5          # 실제 발행 간격이 이보다 길면 노드 로그에 경고 (잠금 5초의 절반)

# 두산 드라이버 서비스는 <이름공간>/dsr_controller2/… 아래 (가상 드라이버에서 확인, 2026-12-14 QA, PR #18).
DSR_NS = '/dsr01'
DSR_SRV = f'{DSR_NS}/dsr_controller2'
SRV_STOP = f'{DSR_SRV}/motion/move_stop'        # 화면 정지 버튼과 같은 서비스, stop_mode 1 = DR_QSTOP
SRV_PAUSE = f'{DSR_SRV}/motion/move_pause'      # [확인 필요] 실기에서 ros2 service list로
SRV_RESUME = f'{DSR_SRV}/motion/move_resume'    # [확인 필요]
DSR_ERROR_TOPIC = f'{DSR_NS}/error'                  # dsr_msgs2/msg/RobotError
DSR_JOINT_TOPIC = f'{DSR_NS}/joint_states'          # sensor_msgs/JointState (rad)
DSR_DISCONNECT_TOPIC = f'{DSR_NS}/robot_disconnection'   # dsr_msgs2/msg/RobotDisconnection (끊기면 한 번)
# 제어권: ros2_ws/driver_patch/control_authority.patch를 넣은 드라이버에만 있다 (scripts/build_driver_patch.sh). 없으면 기능이 꺼진다
AUTHORITY_TOPIC = f'{DSR_NS}/control_authority'          # String(마지막 값 유지): pc·pendant·requesting·denied·handover
SRV_AUTH_TAKE = f'{DSR_SRV}/system/take_control_authority'
SRV_AUTH_GIVE = f'{DSR_SRV}/system/give_control_authority'


def name(key):
    return TOPICS[key][0]


def srv(key):
    return SERVICES[key][0]


def action(key):
    return ACTIONS[key][0]
