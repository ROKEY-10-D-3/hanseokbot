"""config.py — 관리자 로봇 조작 앱(PyQt5) 설정값

웹 화면(hmi/static/js/config.js)과 같은 약속을 쓴다. 토픽명을 바꾸면 세 곳을 같이 바꾼다:
  hmi/static/js/config.js TOPICS · hmi/tools/fake_robot.py · 이 파일 TOPICS
명령줄로도 덮어쓸 수 있다: python3 -m admin_qt --stop-service /dsr01/dsr_controller2/motion/move_stop
"""

# 토픽 이름: /hanseokbot/ 아래로 확정 (2026-12-14). 로봇 쪽 같은 값 = ros2_ws/tools/hmi_topics.py
TOPICS = {
    "ADMIN_SRV": "/hanseokbot/admin",              # 앱 → 로봇: 서비스 hanseokbot_interfaces/srv/AdminCommand (12/18). 없으면 아래 토픽
    "ADMIN_CMD": "/hanseokbot/admin_cmd",          # 앱 → 로봇: std_msgs/String JSON {"id":1,"cmd":"home"}
    "ADMIN_RESULT": "/hanseokbot/admin_result",    # 로봇 → 앱: std_msgs/String JSON {"id":1,"cmd":"home","ok":true,"msg":"..."}
    "ROBOT_STATUS": "/hanseokbot/robot_status",    # 로봇 → 앱: std_msgs/String idle / writing / busy / error
    "WRITE_PROGRESS": "/hanseokbot/write_progress",  # 로봇 → 앱: std_msgs/Int32 (표시만)
    "WRITE_DONE": "/hanseokbot/write_done",        # 로봇 → 앱: std_msgs/Bool (표시만)
    "PEN_DROPPED": "/hanseokbot/pen_dropped",      # 로봇 → 앱: std_msgs/Bool (표시만)
    "ROBOT_DETAIL": "/hanseokbot/robot_detail",    # 로봇 → 앱: std_msgs/String JSON 상세 상태(글자·획 k/N·오류) — 노드가 보냄. 획 단위 오류 기록용
}

# 정지 버튼: 로봇 노드를 거치지 않고 두산 드라이버 서비스를 바로 부른다.
# dsr_msgs2/srv/MoveStop: int32 stop_mode (1 = DR_QSTOP) → bool success. 2026-12-14 사용자 PC에서 호출 성공 확인.
# ※ 소프트웨어 정지일 뿐, 안전 등급 비상정지가 아니다. 사람이 위험하면 펜던트·비상정지 버튼.
STOP_SERVICE = "/dsr01/dsr_controller2/motion/move_stop"
STOP_MODE = 1                 # DR_QSTOP
STOP_TIMEOUT_S = 3.0          # 정지 서비스 응답을 기다리는 시간

# 두산 드라이버 상태·복구 (운영 화면 '복구'). 펜던트에 가지 않고 흔한 보호정지를 풀기 위함.
#   서비스 이름 = DSR_PREFIX + 아래 이름 (2026-12-15 에뮬레이터에서 이름·응답 확인)
DSR_PREFIX = "/dsr01/dsr_controller2/"
DSR_ERROR_TOPIC = "/dsr01/error"          # dsr_msgs2/msg/RobotError (level, group, code, msg1~3)
DSR_JOINT_TOPIC = "/dsr01/joint_states"   # sensor_msgs/JointState (rad) — 운영 화면 J1~J6
DSR_POLL_S = 1.0                          # 로봇 상태·자세를 읽는 간격
# GetRobotState.robot_state → (화면 글자, 색). 앱에서 풀 수 있는 상태는 아래 CONTROL, 6 비상정지는 버튼을 직접 풀어야 함
DSR_STATE = {0: ("초기화 중", "#757575"), 1: ("대기", "#2e7d32"), 2: ("움직이는 중", "#1565c0"),
             3: ("안전 꺼짐 (서보 꺼짐)", "#c62828"), 4: ("직접 교시", "#ef6c00"), 5: ("보호정지", "#c62828"),
             6: ("비상정지", "#8e0000"), 7: ("홈 이동 중", "#1565c0"), 8: ("복구 모드", "#ef6c00"),
             9: ("보호정지 2", "#c62828"), 10: ("안전 꺼짐 2", "#c62828"), 15: ("준비 안 됨", "#757575")}
DSR_MODE = {0: "수동", 1: "자동", 2: "측정"}
# 버튼 → (글자, {로봇 상태: SetRobotControl 값}). 값의 뜻은 설치된 dsr_msgs2/srv/SetRobotControl.srv (12/17 확인, 9·10·8은 실기 전)
#   5 SAFE_STOP → 2 → 대기 / 3 SAFE_OFF → 3 → 대기 / 9 SAFE_STOP2 → 4 → 복구 모드 / 10 SAFE_OFF2 → 5 → 복구 모드 / 8 복구 모드 → 7 → 대기
CONTROL = {"reset_safe_stop": ("보호정지 해제", {5: 2, 9: 4}), "servo_on": ("서보 켜기", {3: 3, 10: 5}),
           "end_recovery": ("복구 모드 끝내기", {8: 7})}
DSR_ALERT = (3, 5, 6, 8, 9, 10)           # 위 '로봇' 칸에 멈춤으로 크게 띄우는 상태

ADMIN_CMD_TIMEOUT_S = 90.0    # 명령을 보낸 뒤 결과가 이 시간 안에 없으면 '응답 없음' (웹과 같음)
# 명령별 예외: 펜 꽂기는 걸리면 스스로 찾아 들어가기(4번 × 2판, 판 사이 홈)까지 해서 90초를 넘을 수 있음 (12/15)
ADMIN_CMD_TIMEOUT_BY_CMD = {"pen_place": 300.0, "pen_pick": 120.0, "reconnect": 180.0, "authority_take": 200.0}   # 제어권은 받은 뒤 다시 연결까지
DSR_AUTHORITY_TOPIC = "/dsr01/control_authority"          # 패치한 드라이버에만 있음 (ros2_ws/driver_patch)
AUTHORITY = {None: ("드라이버가 알려 주지 않음", "#757575"), "pc": ("PC (한석봇)", "#2e7d32"), "pendant": ("펜던트", "#b5772b"),
             "handover": ("펜던트에 넘기는 중 — 펜던트에서 제어권을 요청하세요", "#b5772b"),
             "requesting": ("요청 중 — 펜던트에서 허용하세요", "#b5772b"), "denied": ("펜던트 (요청을 거절함)", "#b7302c")}


def cmd_timeout_s(cmd):
    return ADMIN_CMD_TIMEOUT_BY_CMD.get(cmd, ADMIN_CMD_TIMEOUT_S)
STATUS_STALE_S = 5.0          # 웹 config.js ROBOT_STATUS_STALE_MS와 같게. robot_status가 이 시간 동안 안 오면 '수신 없음' 표시 (노드는 1초마다 보냄)
LOG_ROWS = 500                # 화면 기록 줄 수 (전체는 기록 파일)

# 종이·글자 칸 (웹 config.js PAPER, 로봇 robot.yaml writing.cell_mm·paper와 같아야 함)
PAPER = {
    "SIZE_MM": (210, 148),    # A5 가로
    "MARGIN_MM": 25,          # 2026-12-15 20 → 25 (robot.yaml paper.margin_mm)
    "CELL_MM": 25,
    "LINE_RATIO": 1.15,       # 줄 간격 = 칸 × 1.15
    "INK_BOTTOM": 1.02,       # write_text.py INK_BOTTOM (줄 수 계산용)
    "SPACE_RATIO": 0.5,       # 가운데 정렬 줄 안 띄어쓰기 폭 = 칸 × 0.5 (paper_layout.py space_ratio)
}


def _load_layout():
    """웹 화면과 같은 static/layout.json(ros2_ws/tools/export_layout.py가 로봇 설정에서 만듦)이 있으면 그 값을 먼저 쓴다.
    여백을 바꿨을 때 PyQt 미리보기만 예전 값으로 남지 않게 (12/15 통합: 여백 25인데 PyQt만 20이던 문제)."""
    import json
    from pathlib import Path
    f = Path(__file__).resolve().parents[1] / "static" / "layout.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if d.get("paper_mm"):
        PAPER["SIZE_MM"] = tuple(d["paper_mm"])
    for key, name in (("margin_mm", "MARGIN_MM"), ("cell_mm", "CELL_MM")):
        if d.get(key) is not None:
            PAPER[name] = d[key]


_load_layout()

# 버튼 이름
LABEL = {
    "home": "홈 이동", "lift": "위로 올리기", "pen_pick": "펜 들기", "pen_place": "펜 꽂기",
    "grip_open": "그리퍼 열기", "grip_close": "그리퍼 닫기",
    "pause": "일시정지", "resume": "재개", "stop": "정지",
    "calib": "작업면 보정", "reconnect": "로봇 다시 연결",
    "authority_take": "제어권 가져오기", "authority_give": "펜던트에 넘기기",
}
ALWAYS = ("pause", "resume")  # 쓰는 중에도 보낼 수 있는 명령 (결과를 기다리지 않음)

# 한 번 더 묻는 명령: (제목, 설명, 확인 버튼)
CONFIRM = {
    "grip_open": ("그리퍼를 열까요?",
                  "붓펜을 쥐고 있으면 떨어집니다. 붓펜을 손으로 잡았거나 거치대 위일 때만 여세요.", "열기"),
    "authority_take": ("제어권을 PC로 가져올까요?",
                       "펜던트로 로봇을 움직이는 사람이 없는지 먼저 확인하세요. 로봇은 움직이지 않습니다.", "가져오기"),
    # 펜 꽂기도 펜 들기처럼 확인 창 없이 바로 (12/16 사용자 요청). 붓펜이 떨어지는 그리퍼 열기만 묻는다
    # 홈 이동은 확인 창 없이 바로 (12/15 사용자 요청). 붓이 종이 가까이면 노드가 먼저 위로 든다(robot_io.RealIO.home → lift_if_touching)
}

PEN_REPLACE_AT = None         # 붓펜 교체 기준 횟수 (웹 config.js PEN_REPLACE_X와 같게, None = 아직 안 정함)
