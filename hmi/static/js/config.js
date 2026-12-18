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

  // 토픽 이름: /hanseokbot/ 아래로 확정 (2026-12-14). 로봇 쪽 같은 값 = ros2_ws/tools/hmi_topics.py
  TOPICS: {
    WRITE_TEXT:     { name: '/hanseokbot/write_text',     type: 'std_msgs/String' }, // 웹 → 로봇: 쓸 글자
    WRITE_PROGRESS: { name: '/hanseokbot/write_progress', type: 'std_msgs/Int32'  }, // 로봇 → 웹: 완료한 글자 수
    WRITE_DONE:     { name: '/hanseokbot/write_done',     type: 'std_msgs/Bool'   }, // 로봇 → 웹: 쓰기 끝(성공 여부)
    PEN_DROPPED:    { name: '/hanseokbot/pen_dropped',    type: 'std_msgs/Bool'   }, // 로봇 → 웹: 붓펜 낙하
    ROBOT_STATUS:   { name: '/hanseokbot/robot_status',   type: 'std_msgs/String' }, // 로봇 → 웹: idle / writing / busy / error (1초마다)
    WRITE_REJECTED: { name: '/hanseokbot/write_rejected', type: 'std_msgs/String' }, // 로봇 → 웹: 쓰지 않고 거절(이유). 잠그지 않고 안내 후 첫 화면 (2026-12-14)
    // 붓 초상화 (INTEGRATION.md §2-2). data는 JSON 문자열 {"id", "name", "total", "job"} — 진행률·완료는 위 WRITE_PROGRESS·WRITE_DONE을 같이 씀
    DRAW_PORTRAIT:  { name: '/hanseokbot/draw_portrait',  type: 'std_msgs/String' }, // 웹 → 로봇: 초상화 작업 (로봇 노드가 받음, 12/15)
    // 로봇 → 웹: JSON 상세 상태 (획마다 + 1초마다). 작성 중 화면이 획 단위로 채우는 데 씀 (stroke·strokes·chars·cur_char_*, 12/15)
    ROBOT_DETAIL:   { name: '/hanseokbot/robot_detail',   type: 'std_msgs/String' },
    // 관리자 '로봇 조작'(/hanseokbot/admin_cmd·/hanseokbot/admin_result·정지 서비스)은 PyQt 앱이 쓴다 → hmi/admin_qt/config.py
  },

  /* ───────── 종이·글자 배치 (paper.js) ───────── */
  // TODO(통합): 로봇 설정 ros2_ws/config/robot.yaml의 paper·writing 값과 같아야 한다.
  //   static/layout.json(ros2_ws/tools/export_layout.py가 만듦)이 있으면 그 값을 먼저 쓴다.
  PAPER: {
    SIZE_MM: [210, 148],    // A5 가로 (글씨 방향 기준 가로 × 세로)
    MARGIN_MM: 25,          // 여백 2.5 cm (상하좌우, 2026-12-15 20 → 25. 여백에는 붓펜이 닿지 않음)
    CELL_MM: 25,            // 글자 칸 크기 25 mm (robot.yaml writing.cell_mm)
    LINE_RATIO: 1.15,       // 줄 간격 = 칸 × 이 값 (28.75 mm)
    INK_BOTTOM: 1.02,       // 글자 먹이 칸 아래로 내려오는 정도 (write_text.py INK_BOTTOM, 줄 수 계산용)
    SPACE_RATIO: 0.5,       // 가운데 정렬에서 줄 안 띄어쓰기 폭 = 칸 × 이 값 (paper_layout.py space_ratio)
    ALIGN: 'center',        // 'center'(기본 = 로봇 write_text.py 기본) | 'top_left'(예전 왼쪽 위부터 = write_text.py --align top_left)
  },

  /* ───────── 운영 값 ───────── */

  // 관리자 비밀번호 (요청서: 'admin'). 저장소가 공개라 운영 PC에서는 js/config.local.js로 바꾼다
  // (커밋 안 함, 예시: js/config.local.example.js).
  ADMIN_PASSWORD: 'admin',

  // TODO(통합): 붓펜 교체 기준 횟수 X [각주 2]. null이면 '미정'으로 표시하고 경고를 띄우지 않는다.
  PEN_REPLACE_X: null,
  // X의 몇 %에서 '교체 준비' 주의를 띄울지
  PEN_WARN_RATIO: 0.8,

  // 한 번에 쓸 수 있는 최대 칸 수(띄어쓰기 포함) [각주 4]는 종이·칸 크기로 자동 계산한다(PAPER → 25 mm면 6칸 × 3줄 = 18칸).
  // 여기 값은 그보다 더 줄이고 싶을 때만 (예: 시연 시간). null이면 종이 칸 수만 씀.
  // 원하는 글자 입력창은 최대 칸에서 더 입력되지 않고, 이름·K-스타는 넘으면 확인 버튼이 막힌다.
  MAX_CHARS: null,

  // ⚠ 로봇 노드의 1초 상태 발행(ros2_ws/tools/hmi_topics.py STATUS_PERIOD_S)과 짝. 한쪽만 바꾸면 계속 잠기거나 못 잡음.
  // 로봇 응답 없음 잠금 [ms]. null이면 끔. 로봇 노드(hanseokbot_node)가 /hanseokbot/robot_status를 1초마다 보내므로
  // 12/14 PR #20 QA(노드가 죽어도 60초 넘게 안 잠김) 뒤 5000으로 켬. 화면을 켠 뒤 상태를 한 번이라도 받은 다음부터 잰다
  // (launch에서 드라이버가 답한 뒤에 노드를 켜므로). 끄면 노드가 죽어도 작성 타임아웃(기본 꺼짐)으로도 알 수 없다.
  ROBOT_STATUS_STALE_MS: 5000,

  // 작성 타임아웃: 보낸 뒤 이 시간 안에 완료 신호가 없으면 잠금. 0 = 끔
  // (12/15 사용자 결정으로 끔: 쓸 때마다 붓펜 집기·꽂기·꽂기 복구까지 하면 5분을 넘을 수 있음.
  //  실패·멈춤은 로봇 노드의 write_done(false)·오류 상태, 노드가 죽으면 ROBOT_STATUS_STALE_MS로 잡음)
  WRITE_TIMEOUT_MS: 0,

  /* ───────── 붓 초상화 ───────── */
  PORTRAIT: {
    ENABLED: true,                  // false면 첫 화면에서 '붓 초상화' 카드를 숨김
    TIMEOUT_MS: 0,                  // 초상화 작성 타임아웃, 0 = 끔 (12/15 사용자 결정, 위 WRITE_TIMEOUT_MS와 같음)
    IDLE_MS: 3 * 60 * 1000,         // 초상화 화면 무입력 시 처음으로 (휴대폰으로 사진 고르는 시간 포함)
    POLL_MS: 1000,                  // 휴대폰 업로드 결과를 확인하는 간격
    NAME_MAX: 8,                    // 그림 옆 글(이름·짧은 글) 최대 글자 수 (공백 제외) = hmi/portrait.py NAME_MAX. 칸 20 mm 고정, 세로 4자마다 열 바꿈(최대 2열)
  },

  /* ───────── 화면 동작 ───────── */
  IDLE_HOME_MS: 60 * 1000,        // 입력 화면에서 아무 입력이 없으면 첫 화면으로 (60초)
  DONE_HOME_MS: 10 * 1000,        // 완성 화면에서 첫 화면으로 돌아가기까지 (10초)
  ADMIN_MODAL_CLOSE_MS: 30 * 1000, // 톱니바퀴로 연 관리자 창이 저절로 닫히기까지 (30초)
  SERVER_PING_MS: 10 * 1000,      // DB 서버(server.py)가 살아 있는지 확인하는 간격
  API_BASE: '',                   // 같은 서버에서 화면을 받으므로 비워 둔다
};
