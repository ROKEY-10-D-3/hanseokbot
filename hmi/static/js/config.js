/*
 * config.js — 한석봇 HMI 설정값 모음 (이 파일 하나만 고치면 되도록 모아 둠)
 *
 * ▶ 통합할 때 바꿀 값은 모두 `TODO(통합)` 주석이 붙어 있다. (grep -n "TODO(통합)" -r hmi)
 * ▶ 추천 문구·K-스타 이름·예외 글자는 여기가 아니라 DB(관리자 '문구 관리')에서 관리한다.
 * ▶ 토픽명은 fake_robot.py / mock_rosbridge.py에도 같은 값이 있다. 바꾸면 같이 바꾼다.
 */
window.HS = window.HS || {};

HS.CONFIG = {
  /* ───────── ROS2 (rosbridge) ───────── */

  // TODO(통합): rosbridge 주소. 로봇 PC와 화면 노트북이 다르면 로봇 PC의 IP로 바꾼다. 예: 'ws://192.168.0.10:9090'
  ROSBRIDGE_URL: 'ws://localhost:9090',

  // 끊겼을 때 다시 연결을 시도하는 간격 (요청서: 5초)
  RECONNECT_MS: 5000,

  // 처음 켰을 때 이 시간 안에 rosbridge에 연결되지 않으면 '네트워크 끊김'으로 잠금
  CONNECT_GRACE_MS: 10000,

  // true: rosbridge 연결이 없으면 잠금(실제 운영). false: ROS 없이 화면만 둘러볼 때(전송은 안 됨)
  REQUIRE_ROS: true,

  // TODO(통합): 토픽명 입력 — 전부 임시 이름(TEMP_)이다. 로봇 노드와 맞춘 실제 이름으로 바꿀 것.
  TOPICS: {
    WRITE_TEXT:     { name: '/TEMP_write_text',     type: 'std_msgs/String' }, // TODO(통합): 토픽명 입력 — 웹 → 로봇: 쓸 글자
    WRITE_PROGRESS: { name: '/TEMP_write_progress', type: 'std_msgs/Int32'  }, // TODO(통합): 토픽명 입력 — 로봇 → 웹: 완료한 글자 수
    WRITE_DONE:     { name: '/TEMP_write_done',     type: 'std_msgs/Bool'   }, // TODO(통합): 토픽명 입력 — 로봇 → 웹: 쓰기 끝(성공 여부)
    PEN_DROPPED:    { name: '/TEMP_pen_dropped',    type: 'std_msgs/Bool'   }, // TODO(통합): 토픽명 입력 — 로봇 → 웹: 붓펜 낙하
    ROBOT_STATUS:   { name: '/TEMP_robot_status',   type: 'std_msgs/String' }, // TODO(통합): 토픽명 입력 — 로봇 → 웹: idle / writing / error
    // 붓 초상화 (INTEGRATION.md §2-2). data는 JSON 문자열 {"id", "name", "total", "job"} — 진행률·완료는 위 WRITE_PROGRESS·WRITE_DONE을 같이 씀
    DRAW_PORTRAIT:  { name: '/TEMP_draw_portrait',  type: 'std_msgs/String' }, // TODO(통합): 토픽명 입력 — 웹 → 로봇: 초상화 작업
    // 관리자 '로봇 조작' (INTEGRATION.md §2-1). data는 JSON 문자열
    ADMIN_CMD:      { name: '/TEMP_admin_cmd',      type: 'std_msgs/String' }, // TODO(통합): 토픽명 입력 — 웹 → 로봇: {"id":1,"cmd":"home"}
    ADMIN_RESULT:   { name: '/TEMP_admin_result',   type: 'std_msgs/String' }, // TODO(통합): 토픽명 입력 — 로봇 → 웹: {"id":1,"cmd":"home","ok":true,"msg":"..."}
  },

  // 정지 버튼: 우리 로봇 노드를 거치지 않고 두산 드라이버 서비스를 바로 부른다 (노드가 멈춰 있어도 정지가 가도록).
  // ※ 소프트웨어 정지일 뿐, 안전 등급 비상정지가 아니다. 사람이 위험하면 펜던트·비상정지 버튼을 누른다.
  // 필드 `int32 stop_mode`, 1 = DR_QSTOP (급정지, 서보 유지) — ws_dsr에서 확인, 실제 호출 성공 (2026-12-14 QA)
  // ⚠️ rosbridge를 ws_dsr를 source한 터미널에서 띄워야 한다 (안 하면 No module named 'dsr_msgs2' → 정지 안 됨)
  // 두산 드라이버는 서비스를 <이름공간>/dsr_controller2/… 아래에 만든다 (가상 드라이버에서 확인, 2026-12-14 QA).
  // 실기에서 `ros2 service list | grep move_stop`으로 한 번 확인할 것.
  STOP_SERVICE: { name: '/dsr01/dsr_controller2/motion/move_stop', type: 'dsr_msgs2/srv/MoveStop', request: { stop_mode: 1 } },

  // 관리자 명령을 보낸 뒤 이 시간 안에 결과(ADMIN_RESULT)가 없으면 '응답 없음'으로 표시 (펜 집기·꽂기가 가장 오래 걸림)
  ADMIN_CMD_TIMEOUT_MS: 90 * 1000,

  /* ───────── 종이·글자 배치 (paper.js) ───────── */
  // TODO(통합): 로봇 설정 ros2_ws/config/robot.yaml의 paper·writing 값과 같아야 한다.
  //   static/layout.json(ros2_ws/tools/export_layout.py가 만듦)이 있으면 그 값을 먼저 쓴다.
  PAPER: {
    SIZE_MM: [210, 148],    // A5 가로 (글씨 방향 기준 가로 × 세로)
    MARGIN_MM: 25,          // 여백 25 mm (상하좌우, 2026-12-15 20→25 = robot.yaml paper.margin_mm)
    CELL_MM: 25,            // 글자 칸 크기 25 mm (robot.yaml writing.cell_mm)
    LINE_RATIO: 1.15,       // 줄 간격 = 칸 × 이 값 (28.75 mm)
    INK_BOTTOM: 1.02,       // 글자 먹이 칸 아래로 내려오는 정도 (write_text.py INK_BOTTOM, 줄 수 계산용)
    SPACE_RATIO: 0.5,       // 가운데 정렬에서 줄 안 띄어쓰기 폭 = 칸 × 이 값 (paper_layout.py space_ratio)
    ALIGN: 'center',        // 'center'(기본 = 로봇 write_text.py 기본) | 'top_left'(예전 왼쪽 위부터 = write_text.py --align top_left)
  },

  /* ───────── 운영 값 ───────── */

  // 관리자 비밀번호 (요청서: 'admin'). 운영 전에 바꾸는 것을 권장.
  ADMIN_PASSWORD: 'admin',

  // TODO(통합): 붓펜 교체 기준 횟수 X [각주 2]. null이면 '미정'으로 표시하고 경고를 띄우지 않는다.
  PEN_REPLACE_X: null,
  // X의 몇 %에서 '교체 준비' 주의를 띄울지
  PEN_WARN_RATIO: 0.8,

  // 한 번에 쓸 수 있는 최대 칸 수(띄어쓰기 포함) [각주 4]는 종이·칸 크기로 자동 계산한다(PAPER → 25 mm면 6칸 × 3줄 = 18칸).
  // 여기 값은 그보다 더 줄이고 싶을 때만 (예: 시연 시간). null이면 종이 칸 수만 씀.
  // 원하는 글자 입력창은 최대 칸에서 더 입력되지 않고, 이름·K-스타는 넘으면 확인 버튼이 막힌다.
  MAX_CHARS: null,

  // TODO(통합): 로봇 응답 없음 잠금 (기본: 끔 = null). 켜려면 밀리초를 넣는다(예: 5000).
  // 켜면 rosbridge는 살아 있는데 /robot_status가 이 시간 동안 안 올 때 '로봇 응답 없음'으로 잠근다.
  // 로봇 노드가 /robot_status를 1초마다 보내야 쓸 수 있다(INTEGRATION.md §2 약속 6). 끄면 노드가 죽어도 작성 타임아웃(5분)으로만 알 수 있다.
  ROBOT_STATUS_STALE_MS: null,

  // 작성 타임아웃: 보낸 뒤 이 시간 안에 완료 신호가 없으면 잠금 (요청서: 5분)
  WRITE_TIMEOUT_MS: 5 * 60 * 1000,

  /* ───────── 붓 초상화 ───────── */
  PORTRAIT: {
    ENABLED: true,                  // false면 첫 화면에서 '붓 초상화' 카드를 숨김
    TIMEOUT_MS: 20 * 60 * 1000,     // 초상화 작성 타임아웃 (획 40개 안팎 + 이름: 화면 추정 5분 안팎, 실측 전이라 넉넉히)
    IDLE_MS: 3 * 60 * 1000,         // 초상화 화면 무입력 시 처음으로 (휴대폰으로 사진 고르는 시간 포함)
    COUNTDOWN_S: 3,                 // 웹캠 촬영 카운트다운
    POLL_MS: 1000,                  // 휴대폰 업로드 결과를 확인하는 간격
    NAME_MAX: 12,                   // 그림 옆 글(이름·짧은 글) 최대 글자 수 (공백 제외) = hmi/portrait.py NAME_MAX. 칸 15 mm 고정, 세로 6자마다 열 바꿈(최대 3열)
  },

  /* ───────── 화면 동작 ───────── */
  IDLE_HOME_MS: 60 * 1000,        // 입력 화면에서 아무 입력이 없으면 첫 화면으로 (60초)
  DONE_HOME_MS: 10 * 1000,        // 완성 화면에서 첫 화면으로 돌아가기까지 (10초)
  ADMIN_MODAL_CLOSE_MS: 30 * 1000, // 톱니바퀴로 연 관리자 창이 저절로 닫히기까지 (30초)
  SERVER_PING_MS: 10 * 1000,      // DB 서버(server.py)가 살아 있는지 확인하는 간격
  API_BASE: '',                   // 같은 서버에서 화면을 받으므로 비워 둔다
};
