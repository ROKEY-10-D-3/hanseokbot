# 관리자 로봇 조작 앱 (PyQt5 + rclpy)

관리자 **로봇 조작**만 데스크톱 앱으로 분리했습니다. 관람객 화면은 그대로 웹입니다(12/18부터 rosbridge 대신 `server.py`의 로봇 게이트웨이, `/ws/robot`).

| 화면 | 방식 | 이유 |
|---|---|---|
| 관람객 (이름·문구 입력, 작성 중, 완성) | 웹 `hmi/static` + 서버 게이트웨이(12/18 전 rosbridge) | 단순 UI. 터치 화면·전체 화면 브라우저로 충분 |
| 관리자 로봇 조작 (펜 집기·꽂기, 그리퍼, 홈, 정지) | **이 앱** (PyQt5 + rclpy) | ROS 2와 **직접** 통신: 브라우저·웹 서버를 거치지 않음, 관리자 명령은 서비스 `/hanseokbot/admin`(없으면 `admin_cmd` 토픽, 12/18), `dsr_msgs2` 서비스를 그대로 부름, 명령을 받을 노드가 있는지(구독 수)·정지 서비스가 보이는지 확인 가능 |

관리 기능(로봇 조작·통계·문구·기록)은 **이 앱에만** 있습니다(웹 관리자 페이지의 같은 기능은 2026-12-15 뺌). 웹에는 관리자 페이지가 없습니다(2026-12-17 뺌): 톱니바퀴에서 비밀번호를 넣으면 server.py가 이 앱을 켜고, 창이 켜져 있어도 문제가 없으면 관람객은 그대로 주문할 수 있습니다. 로봇 오류·잠금·작업면 보정 중에는 웹이 안내 카드로 막고, 풀리면 다시 엽니다.

## 설치 (Ubuntu 24.04 + ROS 2 Jazzy, 처음 한 번)

```bash
sudo apt install python3-pyqt5        # Ubuntu 24.04 apt: PyQt5 5.15.10. rqt가 쓰는 것과 같아 ROS desktop이면 이미 깔려 있음
python3 -c "import PyQt5.QtCore as q; print(q.PYQT_VERSION_STR)"   # 확인
```

- PyQt6(`python3-pyqt6`)도 apt에 있지만, ROS 2 Jazzy의 rqt·`python_qt_binding`이 PyQt5를 쓰므로 PyQt5를 골랐습니다. pip로 따로 설치하지 마세요(apt 패키지와 섞이면 Qt 라이브러리 충돌).
- 붓글씨 미리보기 글꼴: `hmi/fonts/ChosunGs.TTF`가 있으면 씁니다(웹과 같은 자리). 없으면 시스템 명조/고딕으로 보입니다.

## 실행

**보통은 직접 켜지 않습니다.** 웹에서 관리자 비밀번호를 넣으면 `server.py`가 `python3 -m admin_qt --managed`로 켜고, 끝내면(관리자 창 닫기·탭 닫기·ping 15초 끊김·서버 종료) SIGTERM으로 끕니다. 그래서 server.py를 아래 "터미널 3"처럼 ROS·ws_dsr를 source한 터미널에서 띄우면 됩니다. `server.py --admin-qt sim`이면 가짜 로봇, `off`면 켜지 않음.

혼자 띄워 볼 때:

```bash
# 터미널 1: 두산 드라이버 (이미 켜져 있으면 생략)
# 터미널 2: 로봇 노드 또는 가짜 로봇
source /opt/ros/jazzy/setup.bash && export ROS_DOMAIN_ID=70
cd hmi && python3 tools/fake_robot.py                 # 로봇 없이 시험할 때만

# 터미널 3: 이 앱 — 정지 서비스 타입(dsr_msgs2) 때문에 ws_dsr도 source
source /opt/ros/jazzy/setup.bash && source ~/ws_cobot_pjt/ws_dsr/install/setup.bash    # 두산 드라이버 워크스페이스 위치에 맞게
export ROS_DOMAIN_ID=70
cd hmi && python3 -m admin_qt            # 창
python3 -m admin_qt --full               # 전체 화면 (웹에서 켜면(--managed) 늘 전체 화면, 닫기는 왼쪽 아래 「나가기」)
                                         #   왼쪽 아래 「관람객 화면 보기」 = 창을 닫지 않고 정지 단추가 있는 작은 막대로 줄임 (peek_bar.py)
python3 -m admin_qt --stop-service /dsr01/dsr_controller2/motion/move_stop   # 드라이버 이름공간이 다르면
python3 -m admin_qt --sim                # ROS 없이 화면만 (앱 안의 가짜 로봇)
```

`ws_dsr`를 source하지 않으면 앱은 켜지지만 **정지 서비스 = 안 보임**으로 표시되고, 정지를 누르면 실패 창이 뜹니다.

## 화면과 동작

관리 기능은 모두 이 창 하나에서 합니다(2026-12-15 통합, 12/17 일 기준으로 화면을 다시 나눔).

**구성 다시 짬 (2026-12-17):** 왼쪽 **메뉴 5개**와 맨 위 줄은 어느 화면에서나 같은 자리입니다. 맨 위 줄 = **정지** + **로봇**(지금 상태, 문제면 무엇이 문제이고 할 일 + `복구 순서 보기`·`연결 점검 보기` 단추) + **관람객 작업**. 왼쪽 아래는 연결 신호등 4개(웹 서버·게이트웨이·로봇 노드·두산 드라이버), 맨 아래 줄 오른쪽은 최근 명령 하나(누르면 명령 기록).

| 메뉴 | 내용 | 파일 |
|---|---|---|
| **운영** (첫 화면) | 조작 버튼 8개(이동·붓펜·그리퍼·작성 중, 못 누르는 이유는 바로 아래 한 줄), 위치 J1~J6 [°]·손끝 X Y Z [mm] A B C [°](J5가 0° 근처면 특이점 경고), **복구**(보호정지 해제·서보 켜기·복구 모드 끝내기·로봇 다시 연결 → 위로 → 홈 → 관람객 화면 잠금 풀기), 두산 상태·알람, 제어권 | `robot_view.py`, `recovery.py` |
| 현황 | 오늘 주문(고객 수)·쓴 글자·오류·성공률·붓펜 사용(교체 기준 대비), 시간대별·최근 7일 막대, 모드별 도넛, 붓펜 교체(횟수 0으로) | `dashboard.py`, `charts.py` |
| 콘텐츠 | 추천 문구·K-스타·예외 글자 추가·수정·삭제 (서버 API) | `content.py` |
| 설정 | 작업면 보정(높이 확인·가운데 높이, 저장 전 확인) + 붓펜 교체 점검 + **옵션·오프셋 편집** | `calib.py`, `settings_panel.py` |
| 기록·진단 | **사건**(무슨 일·원인·할 일), 작성 기록(날짜·모드·결과·검색 거르기), 화면 잠금, 명령 기록, 연결 점검(연결 방식·명령 받는 노드·정지 서비스 등)·A5 배치 미리보기·시뮬레이션 흉내, CSV 내보내기, 기록 폴더 열기 | `logs_tab.py`, `recovery.py`(DiagPanel), `ros2_ws/tools/event_log.py` |

- **모드는 하나입니다 (2026-12-16):** 개발자 모드를 없애고 옵션·오프셋 편집과 진단을 늘 보이게 했습니다.
- **옵션·오프셋 (JSON):** 글씨 옵션은 `ros2_ws/config/options.json`(`ros2_ws/tools/options_lib.py`가 범위 검사·이력), 붓 0점·붓펜 길이는 `workspace.json`. 저장하면 확인 창 없이 버튼 옆에 `저장되었습니다`, 아래 줄에 "이전 → 새 값". 바뀐 칸은 저장 전에 색으로 표시되고, 마우스 휠로는 값이 안 바뀜(12/16), 이전 파일은 `config/history/`. `write_text.py`는 이 값을 기본값으로 씁니다(명령줄 옵션이 우선). 로봇 노드(PR #20, 커밋 7a33c7d)는 글씨마다 두 파일을 다시 읽어 **다음 글씨부터** 적용합니다. 붓펜 길이(기울여 잡기 `pen.tilt.length_mm`)는 잡는 높이가 바뀌어 노드를 다시 켜야 적용, 길들이기 선 켜기는 노드도 `options.json` `warmup`을 따름.
- **사건 기록 (2026-12-16):** 로봇 노드가 `<기록 폴더>/robot_events.jsonl`에 씁니다. 관리자 창이 꺼져 있던 동안의 일도 남습니다. 오류 앞 20초 안에 온 두산 알람은 원인 칸에 붙습니다. 원문(E번호·좌표)은 줄에 마우스를 올리면 보입니다.
- **로봇 다시 연결 (2026-12-16):** 운영 화면 복구 칸. 오류 상태에서만 눌러집니다. 드라이버가 답하지 않으면 드라이버를 다시 켭니다. 로봇은 움직이지 않고, 홈 이동까지 해야 오류가 풀립니다.
- **제어권 (2026-12-16, 실기 확인 전):** 운영 화면 오른쪽 위의 제어권 표시와 `제어권 가져오기`·`펜던트에 넘기기`. PC마다 한 번 `scripts/build_driver_patch.sh`로 드라이버를 빌드해야 켜집니다. 안 하면 "드라이버가 알려 주지 않음"으로 나오고 나머지는 그대로 됩니다.
- **현황·기록 새로 고침:** 그 화면을 보고 있을 때 10초마다(서버 API). 서버 호출은 화면 스레드에서 하므로 서버가 응답하지 않으면 최대 2초 멈출 수 있음(로컬 서버는 약 20 ms).
- 3D 팔 그림은 넣지 않음(관리자가 옆에서 실물을 봄).

- **정지** (단추로만, 키보드 단축키 없음): `/admin_cmd` `stop`(로봇 노드가 남은 순서 버림) + 두산 `/dsr01/dsr_controller2/motion/move_stop` `stop_mode=1`(DR_QSTOP) 직접 호출. 언제나 누를 수 있음. 3초 안에 응답이 없거나 실패하면 빨간 창 "펜던트·비상정지 버튼을 누르세요". **소프트웨어 정지일 뿐 안전 등급 비상정지가 아닙니다.**
- **조작 버튼**: 홈 이동 · 위로 올리기 · 펜 들기 · 펜 꽂기 · 그리퍼 열기·닫기 · 일시정지 · 재개. 그리퍼 열기만 확인 창(붓펜이 떨어짐, 기본 선택은 취소). 나머지는 바로 움직임(12/16).
- **막는 조건**: 명령을 받을 노드 없음(구독 0) → 정지 외 전부 / 로봇이 `writing`·`busy`이거나 앞 명령 결과 대기 중 → 움직이는 버튼(일시정지·재개는 가능).
- **응답 없음**: 정한 시간(기본 `ADMIN_CMD_TIMEOUT_S`, 명령별 `ADMIN_CMD_TIMEOUT_BY_CMD`) 안에 같은 id의 결과가 없으면 `응답 없음`, 그 뒤 도착한 결과는 `늦은 결과`로 기록.
- **맨 위 로봇 칸**: 평소에는 로봇 노드 상태 한 마디. 두산 멈춤(보호정지·서보 꺼짐·비상정지…), 노드 오류, 붓펜 낙하, 정지 서비스 안 보임, 로봇 노드 꺼짐·신호 없음(5초 넘게), 두산 드라이버 안 보임이면 빨갛게 바뀌고 무엇이 문제인지와 할 일이 나옵니다. 여러 개면 모두 이어서(전체는 마우스를 올리면). 안내가 나와도 화면 자리는 밀리지 않습니다.
  - `명령 받는 노드`는 `/hanseokbot/admin_cmd`를 구독하는 **모든** 노드 수입니다. `ros2 topic echo /hanseokbot/admin_cmd`를 켜 두면 로봇 노드가 죽어도 `1개`로 보이고 버튼이 켜지니, 운영 중에는 echo를 끄세요.
  - 로봇 상태가 `신호 없음`이어도 버튼 판단은 마지막으로 받은 상태로 합니다(노드가 죽으면 위 노드 수가 0이 되어 막힘).
- **A5 배치 미리보기**: 210×148, 여백 25(`static/layout.json` = 로봇 설정에서 만든 값을 먼저 읽음), 칸 25 mm, 최대 3줄·18칸(띄어쓰기 포함). 가운데 정렬로, 배치는 저장소의 `ros2_ws/tools/paper_layout.py`를 그대로 불러 씀(웹 `paper.js`와 같은 결과). 완성형 한글·띄어쓰기만 입력됨, 넘치면 빨간 경고. 로봇 `write_text.py` 기본 배치(가운데 정렬)와 같은 자리.
- **복구 (운영 화면 아래)**: 두산 상태는 `get_robot_state`·`get_robot_mode`·`get_current_posx`(1초마다), 알람은 `/dsr01/error`(앱 켜기 전 마지막 알람은 `get_last_alarm`).
  `보호정지 해제`(상태 5·9)·`서보 켜기`(3·10)·`복구 모드 끝내기`(8)는 (상태별 `set_robot_control` 값: `config.py` `CONTROL`, 8·9·10은 실기 전) 확인 창 뒤 보냄 — 해제해도 로봇은 움직이지 않음. 그다음 `위로 올리기` → `홈 이동`.
  **비상정지(상태 6)·직접 교시·안전 설정은 앱으로 하지 않고 펜던트에서.** `위로 올리기`·`홈 이동`은 조작 칸의 버튼 하나씩만 있고, 오류일 때 청록으로 바뀜.
  ※ 에뮬레이터는 알람 3210 뒤에도 '대기'로 남아 보호정지 → 해제는 시뮬레이션으로만 확인(2026-12-15). 실기 확인 필요.
- **작업면 보정 (설정 화면)**: 보정은 `workspace.json` 임시 복사본(`--file`)에 저장되게 돌리고, 끝나면 이전 → 새 값을 보여 주고 **저장을 누를 때만** 실제 파일에 반영(이전 파일은 `config/history/`). 정지·실패·저장 안 함이면 그대로.
  관람객 작업 중·다른 동작 중·결과 대기 중·`--sim`·작업면 미측정이면 버튼 꺼짐. 보정 중에는 다른 조작 버튼 꺼짐. 정지는 보정 프로세스를 바로 끝냄(SIGKILL: 끝날 때 홈으로 가는 정리 동작도 막음).
- **붓펜 교체 점검 (설정 화면, 12/18)**: `붓펜 교체 점검 (0점·굵기)` = `calibrate.py pen_check`. 새 종이 한 장. 붓펜을 안 쥐었으면 거치대에서 집고, 끝나면 다시 꽂습니다(이미 쥐고 있었으면 쥔 채로 끝남).
  ① 1줄: 지금 0점 ±1 mm 사다리(짧은 선) → 먹이 처음 묻은 줄을 단추로 답함: `왼쪽부터 N번째`·`오른쪽부터 N번째` / `하나도 안 묻음`(더 깊게 한 줄 더) / `처음부터 다 묻음`(더 얕게 한 줄 더) / `모르겠음`(0점 안 바꾸고 끝).
  ② 2줄: 측정표상 2 mm 굵기로 예상되는 가로선 하나 → 자로 잰 굵기 입력 → 0점을 ±0.5 mm까지 고침.
  작업면 보정처럼 임시 사본에 쓰고 **저장을 누를 때만** 반영.
  기준점 잡기(`anchor`)·붓펜 길이(`pen --touch`)·전체 붓 0점(`zero`)은 사람이 보고 입력하는 단계라 터미널에서.
- **넣지 않은 것**: 조그·시험 쓰기·속도 조절 (펜던트·터미널에서. 위험에 비해 이득이 작음).
- **기록**: `기록·진단 → 명령 기록`(최근 500줄, 한 줄씩·긴 메모는 두 번 눌러 전체 보기, `파일 열기`, 줄 수는 `config.LOG_ROWS`) + 파일 `hmi/logs/admin_qt.log`(웹에서 켰을 때. 혼자 켜면 `~/.hanseokbot/`, 1 MB × 4개 순환). `HANSEOKBOT_LOG_DIR`로 위치 변경. 붓펜 낙하 신호는 처음 받을 때와 멈출 때만 한 줄씩 남깁니다.
- **로봇 노드 오류·붓펜 낙하:** 맨 위 `로봇` 칸에 오류 문구(`/robot_detail`의 error)와 할 일을 보이고, 운영 화면 `복구` 칸 버튼 아래에도 할 일(오류 → 홈 이동, 낙하 → 붓펜을 꽂고 `펜 들기`)을 띄웁니다. 이 상태에서는 `관람객 화면 잠금 풀기`를 하지 않고 이유를 한국어로 알려 줍니다(풀어도 1초 안에 다시 잠기므로). 로봇이 동작 중일 때도 풀지 않습니다. 낙하 뒤 `홈 이동 → 붓펜 꽂기 → 펜 들기` 순서는 가짜 로봇으로만 확인(실기 확인 필요).

## 토픽 (12/18부터 이름은 `ros2_ws/tools/hmi_topics.py` 한 곳. `config.py`·`fake_robot.py`·웹 게이트웨이가 가져다 씀)

12/18: 상태등 「게이트웨이」(예전 「rosbridge」)는 웹 서버 게이트웨이의 로봇 쪽 연결(`/api/health`의 `robot_link`)을 보입니다.

| 용도 | 이름 (`config.py`) | 타입 | 방향 |
|---|---|---|---|
| 명령 | `/hanseokbot/admin_cmd` | `std_msgs/String` JSON `{"id","cmd"}` | 앱 → 로봇 |
| 결과 | `/hanseokbot/admin_result` | `std_msgs/String` JSON `{"id","cmd","ok","msg"}` | 로봇 → 앱 |
| 로봇 상태 | `/hanseokbot/robot_status` | `std_msgs/String` idle/writing/busy/error | 로봇 → 앱 |
| 진행률·완료·붓펜 낙하 | `/hanseokbot/write_progress`·`/hanseokbot/write_done`·`/hanseokbot/pen_dropped` | Int32·Bool·Bool | 로봇 → 앱 (표시만) |
| 정지 | `/dsr01/dsr_controller2/motion/move_stop` | `dsr_msgs2/srv/MoveStop` (`int32 stop_mode` → `bool success`) | 앱 → 두산 드라이버 |
| 두산 상태·모드·위치 | `/dsr01/dsr_controller2/system/get_robot_state`·`get_robot_mode`·`aux_control/get_current_posx` | `dsr_msgs2/srv/*` | 앱 → 두산 드라이버 (운영 화면) |
| 복구 | `/dsr01/dsr_controller2/system/set_robot_control` | `SetRobotControl` (값은 `config.py` `CONTROL`) | 앱 → 두산 드라이버 |
| 알람 | `/dsr01/error`, `system/get_last_alarm` | `RobotError`, `GetLastAlarm` | 두산 드라이버 → 앱 |

로봇 노드가 지킬 약속은 웹과 같습니다(`INTEGRATION.md` §2-1): 명령은 한 번에 하나, 동작 중 `robot_status = busy`(1초마다), 그동안 `write_text`는 `write_done(false)`, 정지 뒤 스스로 다시 움직이지 않음.

## 구조

```
admin_qt/
├─ __main__.py   실행·인자 (--sim, --full, --stop-service)
├─ app.py        창: 왼쪽 메뉴·신호등, 맨 위 정지·로봇 상태, 조작 버튼, 확인 창, 시간 초과, 기록
├─ dashboard.py  현황 화면 (charts.py: 막대·도넛·카드, QPainter만)
├─ robot_view.py 운영 화면 (조작·위치·복구 배치)
├─ recovery.py   복구 칸(두산 상태·알람·보호정지 해제·관람객 잠금 풀기), 연결 점검
├─ settings_panel.py  옵션(options.json)·붓펜 오프셋(workspace.json) 편집
├─ content.py    콘텐츠 화면 (추천 문구·K-스타·예외 글자)
├─ logs_tab.py   기록·진단 화면 (작성·오류·로봇 오류 획 단위, CSV)
├─ faults.py     로봇 오류 → 어느 글자 몇 번째 획
├─ api_client.py 웹 서버 API (urllib)
├─ calib.py      작업면 보정 칸(calibrate.py check / workspace --heights 1 / pen_check, 저장 전 확인)
├─ links.py      RosLink(rclpy) / SimLink(ROS 없음) — 같은 Qt 시그널 (두산 상태·알람·복구 포함)
├─ paper.py      A5 배치 계산(웹 paper.js와 같은 규칙) + 미리보기 위젯
├─ config.py     토픽·서비스·시간·종이 값
└─ tests/        pytest (ROS 없이)
```

rclpy와 Qt 이벤트 루프: rclpy는 `SingleThreadedExecutor`를 **별도 스레드**에서 spin하고, 구독 콜백은 Qt 시그널만 emit합니다. 시그널은 메인 스레드 이벤트 루프로 넘어가 처리되므로 위젯은 메인 스레드에서만 바뀝니다. 정지 서비스는 `call_async` + 완료 콜백이라 화면이 멈추지 않습니다.

## 확인

```bash
cd hmi && QT_QPA_PLATFORM=offscreen python3 -m pytest -q admin_qt/tests    # ROS 없이
```

실기·ROS 확인 순서 (fake_robot):
1. 맨 위 로봇 칸 `준비됨`, `기록·진단 → 연결 점검`의 로봇 노드 `1개`.
2. `펜 들기` → 버튼 주황, 로봇 칸 `움직이는 중`, 6초 뒤 `완료`. 그동안 다른 이동 버튼 꺼짐.
3. 응답 없음: `python3 -m admin_qt --sim`에서 `결과 안 보냄`을 켜고 명령 → 90초 뒤 `응답 없음`, 끄고 다시 명령하면 정상. (fake_robot의 `s`는 **글쓰기 진행만** 멈추고 관리자 결과는 그대로 보내므로 이 확인에 못 씀)
4. fake_robot을 끄면(Ctrl+C) 몇 초 안에 로봇 칸에 `로봇 노드 꺼짐`, 이동 버튼 꺼짐.
5. 정지: 드라이버가 없으면 누르는 즉시(1초 안) `정지 서비스 … 가 보이지 않음` 빨간 창이 떠야 정상(3초 뒤 창이 또 뜨면 안 됨). ws_dsr 없이 실행했으면 `dsr_msgs2를 못 불러옴` 창. 드라이버 없이 성공까지 보려면 `python3 tools/fake_robot.py --ros-args -p stop_service:=true`(ws_dsr source 필요).
