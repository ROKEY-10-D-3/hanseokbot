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
  },

  /* ───────── 운영 값 ───────── */

  // 관리자 비밀번호 (요청서: 'admin'). 운영 전에 바꾸는 것을 권장.
  ADMIN_PASSWORD: 'admin',

  // TODO(통합): 붓펜 교체 기준 횟수 X [각주 2]. null이면 '미정'으로 표시하고 경고를 띄우지 않는다.
  PEN_REPLACE_X: null,
  // X의 몇 %에서 '교체 준비' 주의를 띄울지
  PEN_WARN_RATIO: 0.8,

  // 한 번에 쓸 수 있는 최대 글자 수 [각주 4]. 로봇이 쓸 수 있는 최대가 20글자라서 20 (공백은 세지 않음).
  // 원하는 글자 입력창은 20글자에서 더 입력되지 않고, 이름·K-스타는 넘으면 확인 버튼이 막힌다. null이면 제한 없음.
  MAX_CHARS: 20,

  // TODO(통합): 로봇 응답 없음 잠금 (기본: 끔 = null). 켜려면 밀리초를 넣는다(예: 5000).
  // 켜면 rosbridge는 살아 있는데 /robot_status가 이 시간 동안 안 올 때 '로봇 응답 없음'으로 잠근다.
  // 로봇 노드가 /robot_status를 1초마다 보내야 쓸 수 있다(INTEGRATION.md §2 약속 6). 끄면 노드가 죽어도 작성 타임아웃(5분)으로만 알 수 있다.
  ROBOT_STATUS_STALE_MS: null,

  // 작성 타임아웃: 보낸 뒤 이 시간 안에 완료 신호가 없으면 잠금 (요청서: 5분)
  WRITE_TIMEOUT_MS: 5 * 60 * 1000,

  /* ───────── 화면 동작 ───────── */
  IDLE_HOME_MS: 60 * 1000,        // 입력 화면에서 아무 입력이 없으면 첫 화면으로 (60초)
  DONE_HOME_MS: 10 * 1000,        // 완성 화면에서 첫 화면으로 돌아가기까지 (10초)
  ADMIN_MODAL_CLOSE_MS: 30 * 1000, // 톱니바퀴로 연 관리자 창이 저절로 닫히기까지 (30초)
  SERVER_PING_MS: 10 * 1000,      // DB 서버(server.py)가 살아 있는지 확인하는 간격
  API_BASE: '',                   // 같은 서버에서 화면을 받으므로 비워 둔다
};
