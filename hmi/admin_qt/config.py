"""config.py — 관리자 로봇 조작 앱(PyQt5) 설정값

웹 화면(hmi/static/js/config.js)과 같은 약속을 쓴다. 토픽명을 바꾸면 세 곳을 같이 바꾼다:
  hmi/static/js/config.js TOPICS · hmi/tools/fake_robot.py · 이 파일 TOPICS
명령줄로도 덮어쓸 수 있다: python3 -m admin_qt --stop-service /dsr01/dsr_controller2/motion/move_stop
"""

# 토픽 이름: /hanseokbot/ 아래로 확정 (2026-12-14). 로봇 쪽 같은 값 = ros2_ws/tools/hmi_topics.py
TOPICS = {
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

# 두산 드라이버 상태·복구 (복구 탭). 펜던트에 가지 않고 흔한 보호정지를 풀기 위함.
#   서비스 이름 = DSR_PREFIX + 아래 이름 (2026-12-15 에뮬레이터에서 이름·응답 확인)
DSR_PREFIX = "/dsr01/dsr_controller2/"
DSR_ERROR_TOPIC = "/dsr01/error"
DSR_JOINT_TOPIC = "/dsr01/joint_states"   # sensor_msgs/JointState (rad) — 로봇 탭 J1~J6          # dsr_msgs2/msg/RobotError (level, group, code, msg1~3)
DSR_POLL_S = 1.0                          # 로봇 상태·자세를 읽는 간격
# GetRobotState.robot_state → (화면 글자, 색). 5·9 보호정지는 앱에서 해제 가능, 3·10 안전 꺼짐은 서보 켜기, 6 비상정지는 펜던트
DSR_STATE = {0: ("초기화 중", "#757575"), 1: ("대기", "#2e7d32"), 2: ("움직이는 중", "#1565c0"),
             3: ("안전 꺼짐 (서보 꺼짐)", "#c62828"), 4: ("직접 교시", "#ef6c00"), 5: ("보호정지", "#c62828"),
             6: ("비상정지", "#8e0000"), 7: ("홈 이동 중", "#1565c0"), 8: ("복구 모드", "#ef6c00"),
             9: ("보호정지 2", "#c62828"), 10: ("안전 꺼짐 2", "#c62828"), 15: ("준비 안 됨", "#757575")}
DSR_MODE = {0: "수동", 1: "자동", 2: "측정"}
# SetRobotControl: 2 = 보호정지 해제(SAFE_STOP → STANDBY), 3 = 안전 꺼짐 해제 = 서보 켜기(SAFE_OFF → STANDBY)
CONTROL = {"reset_safe_stop": (2, "보호정지 해제", (5, 9)), "servo_on": (3, "서보 켜기", (3, 10))}

ADMIN_CMD_TIMEOUT_S = 90.0    # 명령을 보낸 뒤 결과가 이 시간 안에 없으면 '응답 없음' (웹과 같음)
# 명령별 예외: 펜 꽂기는 걸리면 스스로 찾아 들어가기(4번 × 2판, 판 사이 홈)까지 해서 90초를 넘을 수 있음 (12/15)
ADMIN_CMD_TIMEOUT_BY_CMD = {"pen_place": 300.0, "pen_pick": 120.0}


def cmd_timeout_s(cmd):
    return ADMIN_CMD_TIMEOUT_BY_CMD.get(cmd, ADMIN_CMD_TIMEOUT_S)
STATUS_STALE_S = 3.0          # robot_status가 이 시간 동안 안 오면 '수신 없음' 표시 (노드는 1초마다 보냄)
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
    "calib": "작업면 보정",
}
ALWAYS = ("pause", "resume")  # 쓰는 중에도 보낼 수 있는 명령 (결과를 기다리지 않음)

# 한 번 더 묻는 명령: (제목, 설명, 확인 버튼)
CONFIRM = {
    "grip_open": ("그리퍼를 열까요?",
                  "붓펜을 쥐고 있으면 떨어집니다. 붓펜을 손으로 잡았거나 거치대 위일 때만 여세요.", "열기"),
    "pen_place": ("붓펜을 거치대에 꽂을까요?",
                  "꽂기는 힘 제어로 밀어 넣습니다. 거치대·뚜껑 위치를 확인하고, 끝나면 꽂힌 상태를 눈으로 확인하세요.", "꽂기"),
    "home": ("홈 자세로 이동할까요?",
             "붓이 종이에 닿아 있으면 먼저 \"위로 올리기\"를 하세요. 주변에 사람이 없는지 확인하세요.", "이동"),
}

# 관리자 / 개발자 모드 (2026-12-15): 개발자 모드에서만 옵션 편집·진단 탭이 보임
# 개발자 모드 비밀번호: 웹 관리자 입구(static/js/config.js ADMIN_PASSWORD)와 같은 'admin'. 운영 PC에서는 환경변수로 바꿈
DEV_PASSWORD = __import__("os").environ.get("HANSEOKBOT_DEV_PASSWORD", "admin")

# 한/영 상태로 'admin'을 치면 'ㅁ으ㅑㅜ'처럼 들어오므로 두벌식 자판 위치대로 영문으로 되돌려 비교 (웹 lock.js와 같음)
_JAMO_KEY = dict(zip("ㅂㅈㄷㄱㅅㅛㅕㅑㅐㅔㅁㄴㅇㄹㅎㅗㅓㅏㅣㅋㅌㅊㅍㅠㅜㅡㅃㅉㄸㄲㅆㅒㅖ",
                     "qwertyuiopasdfghjklzxcvbnmQWERTOP"))
_JAMO_KEY.update({"ㅘ": "hk", "ㅙ": "ho", "ㅚ": "hl", "ㅝ": "nj", "ㅞ": "np", "ㅟ": "nl", "ㅢ": "ml",
                  "ㄳ": "rt", "ㄵ": "sw", "ㄶ": "sg", "ㄺ": "fr", "ㄻ": "fa", "ㄼ": "fq", "ㄽ": "ft",
                  "ㄾ": "fx", "ㄿ": "fv", "ㅀ": "fg", "ㅄ": "qt"})
_CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_JUNG = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
_JONG = ["", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ", "ㄻ", "ㄼ", "ㄽ", "ㄾ", "ㄿ", "ㅀ",
         "ㅁ", "ㅂ", "ㅄ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"]


def hangul_to_keys(s: str) -> str:
    """'ㅁ으ㅑㅜ' → 'admin' (완성형 글자는 초·중·종성으로 풀어서)"""
    out = []
    for ch in s:
        c = ord(ch) - 0xAC00
        if 0 <= c < 11172:
            jamo = [_CHO[c // 588], _JUNG[(c % 588) // 28], _JONG[c % 28]]
        else:
            jamo = [ch]
        out.extend(_JAMO_KEY.get(j, j) for j in jamo if j)
    return "".join(out)


def dev_password_ok(pw: str) -> bool:
    return bool(pw) and (pw == DEV_PASSWORD or hangul_to_keys(pw) == DEV_PASSWORD)
PEN_REPLACE_AT = None         # 붓펜 교체 기준 횟수 (웹 config.js PEN_REPLACE_X와 같게, None = 아직 안 정함)
