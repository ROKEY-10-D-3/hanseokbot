"""hmi_topics.py — 로봇 노드 ↔ HMI 화면 토픽 이름 (한 곳에서만 정한다).

결정 2026-12-14: 토픽은 /hanseokbot/ 아래 (두산 드라이버 /dsr01과 분리).
화면 쪽 같은 값: hmi/static/js/config.js TOPICS, hmi/tools/fake_robot.py, hmi/tools/mock_rosbridge.py.
규약 설명: hmi/INTEGRATION.md §2, §2-1.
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
    'robot_detail': (f'{NS}/robot_detail', 'std_msgs/String'),     # 로봇 → (관리자), JSON 상세 상태. 화면 표시는 나중
}

# 두산 드라이버 서비스는 <이름공간>/dsr_controller2/… 아래 (가상 드라이버에서 확인, 2026-12-14 QA, PR #18).
DSR_NS = '/dsr01'
DSR_SRV = f'{DSR_NS}/dsr_controller2'
SRV_STOP = f'{DSR_SRV}/motion/move_stop'        # 화면 정지 버튼과 같은 서비스, stop_mode 1 = DR_QSTOP
SRV_PAUSE = f'{DSR_SRV}/motion/move_pause'      # [확인 필요] 실기에서 ros2 service list로
SRV_RESUME = f'{DSR_SRV}/motion/move_resume'    # [확인 필요]


def name(key):
    return TOPICS[key][0]
