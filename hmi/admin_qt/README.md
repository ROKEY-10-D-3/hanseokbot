# 관리자 로봇 조작 앱 (PyQt5 + rclpy)

관리자 **로봇 조작**만 데스크톱 앱으로 분리했습니다. 관람객 화면은 그대로 웹(HTML + rosbridge)입니다.

| 화면 | 방식 | 이유 |
|---|---|---|
| 관람객 (이름·문구 입력, 작성 중, 완성) | 웹 `hmi/static` + rosbridge | 단순 UI. 터치 화면·전체 화면 브라우저로 충분 |
| 관리자 로봇 조작 (펜 집기·꽂기, 그리퍼, 홈, 정지) | **이 앱** (PyQt5 + rclpy) | ROS 2와 **직접** 통신: rosbridge·브라우저를 거치지 않음, `dsr_msgs2` 서비스를 그대로 부름, 명령을 받을 노드가 있는지(구독 수)·정지 서비스가 보이는지 확인 가능 |

관리 기능(로봇 조작·통계·문구·기록)은 **이 앱에만** 있습니다(웹 관리자 페이지의 같은 기능은 2026-12-15 뺌). 웹 관리자 페이지는 입구입니다: 비밀번호로 들어가면 server.py가 이 앱을 켜고, `사용자 모드 복귀`로 나가면 끕니다. 웹 입구 화면에는 이 창의 상태와 `창 다시 열기`, ROS 연결·로봇 상태, 잠금 안내만 있습니다.

## 설치 (Ubuntu 24.04 + ROS 2 Jazzy, 처음 한 번)

```bash
sudo apt install python3-pyqt5        # Ubuntu 24.04 apt: PyQt5 5.15.10. rqt가 쓰는 것과 같아 ROS desktop이면 이미 깔려 있음
python3 -c "import PyQt5.QtCore as q; print(q.PYQT_VERSION_STR)"   # 확인
```

- PyQt6(`python3-pyqt6`)도 apt에 있지만, ROS 2 Jazzy의 rqt·`python_qt_binding`이 PyQt5를 쓰므로 PyQt5를 골랐습니다. pip로 따로 설치하지 마세요(apt 패키지와 섞이면 Qt 라이브러리 충돌).
- 붓글씨 미리보기 글꼴: `hmi/fonts/ChosunGs.TTF`가 있으면 씁니다(웹과 같은 자리). 없으면 시스템 명조/고딕으로 보입니다.

## 실행

**보통은 직접 켜지 않습니다.** 웹 관리자 페이지에 들어가면 `server.py`가 `python3 -m admin_qt --managed`로 켜고, 나가면(사용자 모드 복귀·탭 닫기·ping 15초 끊김·서버 종료) SIGTERM으로 끕니다. 그래서 server.py를 아래 "터미널 3"처럼 ROS·ws_dsr를 source한 터미널에서 띄우면 됩니다. `server.py --admin-qt sim`이면 가짜 로봇, `off`면 켜지 않음.

혼자 띄워 볼 때:

```bash
# 터미널 1: 두산 드라이버 (이미 켜져 있으면 생략)
# 터미널 2: 로봇 노드 또는 가짜 로봇
source /opt/ros/jazzy/setup.bash && export ROS_DOMAIN_ID=70
cd hmi && python3 tools/fake_robot.py                 # 로봇 없이 시험할 때만

# 터미널 3: 이 앱 — 정지 서비스 타입(dsr_msgs2) 때문에 ws_dsr도 source
source /opt/ros/jazzy/setup.bash && source ~/ws_dsr/install/setup.bash    # 두산 드라이버 워크스페이스 위치에 맞게
export ROS_DOMAIN_ID=70
cd hmi && python3 -m admin_qt            # 창
python3 -m admin_qt --full               # 전체 화면
python3 -m admin_qt --stop-service /dsr01/dsr_controller2/motion/move_stop   # 드라이버 이름공간이 다르면
python3 -m admin_qt --sim                # ROS 없이 화면만 (앱 안의 가짜 로봇)
```

`ws_dsr`를 source하지 않으면 앱은 켜지지만 **정지 서비스 = 안 보임**으로 표시되고, 정지를 누르면 실패 창이 뜹니다.

## 화면과 동작

**관리자 페이지 통합 (2026-12-15):** 통계·로봇·복구·작업면·콘텐츠·기록을 이 창 하나에서 합니다. 웹 관리자 페이지는 들어가는 입구(비밀번호)와 이 창 켜고 끄기, 연결 상태·잠금 안내·`사용자 모드 복귀`만 합니다(웹의 대시보드·작업 기록·문구 관리 메뉴는 뺌).

창 = **머리줄**(한석봇 사진, 연결 신호등 4개: 웹 서버·rosbridge·로봇 노드·두산 드라이버, 관리자/개발자 모드) + **상태 카드 6개** + **정지(Esc)** + **탭** + 아래 명령 기록.

| 탭 | 내용 | 파일 |
|---|---|---|
| 대시보드 | 붓펜 사용(교체 기준 대비), 오늘 주문(고객 수)·쓴 글자·오류·성공률, 시간대별·최근 7일 막대, 모드별 도넛, 붓펜 교체(횟수 0으로) | `dashboard.py`, `charts.py` |
| 로봇 | J1~J6 [°], 손끝 X Y Z [mm] A B C [°] (J5가 0° 근처면 특이점 경고), 조작 버튼 8개 | `robot_view.py` |
| 복구 | 두산 상태·모드·위치, 알람 목록, 보호정지 해제·서보 켜기 → 위로 → 홈, **관람객 화면 잠금 풀기** | `recovery.py` |
| 작업면·설정 | 작업면 보정(높이 확인·가운데 높이, 저장 전 확인) + **옵션·오프셋 편집**(개발자 모드) | `calib.py`, `settings_panel.py` |
| 콘텐츠 | 추천 문구·K-스타·예외 글자 추가·수정·삭제 (서버 API) | `content.py` |
| 기록 | 작성 기록(날짜·모드·결과·검색 거르기), 오류 기록, **로봇 오류(획 단위)**, CSV 내보내기, 기록 폴더 열기 | `logs_tab.py`, `faults.py` |
| 진단 (개발자) | 연결 점검, A5 배치 미리보기, 시뮬레이션 흉내 버튼 | `recovery.py` |

- **개발자 모드:** 머리줄 버튼 → 비밀번호(웹 관리자와 같은 `admin`, 한/영 상태로 쳐도 됨. 바꾸려면 환경변수 `HANSEOKBOT_DEV_PASSWORD`). 옵션·오프셋 편집과 진단 탭이 보입니다.
- **옵션·오프셋 (JSON):** 글씨 옵션은 `ros2_ws/config/options.json`(`ros2_ws/tools/options_lib.py`가 범위 검사·이력), 붓 0점·붓펜 길이는 `workspace.json`. 저장하면 확인 창 없이 버튼 옆에 `저장되었습니다`, 아래 줄에 "이전 → 새 값". 바뀐 칸은 저장 전에 색으로 표시되고, 마우스 휠로는 값이 안 바뀜(12/16), 이전 파일은 `config/history/`. `write_text.py`는 이 값을 기본값으로 씁니다(명령줄 옵션이 우선). 로봇 노드(PR #20, 커밋 7a33c7d)는 글씨마다 두 파일을 다시 읽어 **다음 글씨부터** 적용합니다. 붓펜 길이·예전 수직 잡기는 잡는 높이가 바뀌어 노드를 다시 켜야 적용, 길들이기 선 켜기는 노드도 `options.json` `warmup`을 따름(기본 끔, #39).
- **로봇 오류(획 단위):** 로봇 노드 상세 상태(`ROBOT_DETAIL` 토픽)를 받아 오류가 나면 "'랑' 3/6획 (전체 7/16) — E9 …"로 기록(`<기록 폴더>/robot_faults.jsonl`). 노드가 정확한 자리를 보내면 '정확', 아니면 오류 직전 상태와 글자 데이터 획 수로 '추정'.
- **대시보드·기록 새로 고침:** 그 탭을 보고 있을 때 10초마다(서버 API). 서버 호출은 화면 스레드에서 하므로 서버가 응답하지 않으면 최대 2초 멈출 수 있음(로컬 서버는 약 20 ms).
- 3D 팔 그림은 넣지 않음(관리자가 옆에서 실물을 봄).

- **정지 (Esc)**: `/admin_cmd` `stop`(로봇 노드가 남은 순서 버림) + 두산 `/dsr01/dsr_controller2/motion/move_stop` `stop_mode=1`(DR_QSTOP) 직접 호출. 언제나 누를 수 있음. 3초 안에 응답이 없거나 실패하면 빨간 창 "펜던트·비상정지 버튼을 누르세요". **소프트웨어 정지일 뿐 안전 등급 비상정지가 아닙니다.**
- **조작 버튼**: 홈 이동 · 위로 올리기 · 펜 들기 · 펜 꽂기 · 그리퍼 열기·닫기 · 일시정지 · 재개. 그리퍼 열기만 확인 창(붓펜이 떨어짐, 기본 선택은 취소). 나머지는 바로 움직임(12/16).
- **막는 조건**: 명령을 받을 노드 없음(구독 0) → 정지 외 전부 / 로봇이 `writing`·`busy`이거나 앞 명령 결과 대기 중 → 움직이는 버튼(일시정지·재개는 가능).
- **응답 없음**: 90초 안에 같은 id의 결과가 없으면 `응답 없음`, 그 뒤 도착한 결과는 `늦은 결과`로 기록.
- **상태 줄**: 연결, 로봇 노드 상태(3초 넘게 안 오면 `수신 없음`)·붓펜 낙하, **두산 로봇 상태**(대기·보호정지·서보 꺼짐·비상정지…), 명령 받는 노드 수, 정지 서비스 보임 여부, 관람객 작업 진행.
  - `명령 받는 노드`는 `/hanseokbot/admin_cmd`를 구독하는 **모든** 노드 수입니다. `ros2 topic echo /hanseokbot/admin_cmd`를 켜 두면 로봇 노드가 죽어도 `1개`로 보이고 버튼이 켜지니, 운영 중에는 echo를 끄세요.
  - 로봇 상태가 `수신 없음`이어도 버튼 판단은 마지막으로 받은 상태로 합니다(노드가 죽으면 위 노드 수가 0이 되어 막힘).
- **A5 배치 미리보기**: 210×148, 여백 25(`static/layout.json` = 로봇 설정에서 만든 값을 먼저 읽음), 칸 25 mm, 최대 3줄·18칸(띄어쓰기 포함). 가운데 정렬로, 배치는 저장소의 `ros2_ws/tools/paper_layout.py`를 그대로 불러 씀(웹 `paper.js`와 같은 결과). 완성형 한글·띄어쓰기만 입력됨, 넘치면 빨간 경고. 로봇 `write_text.py` 기본 배치(가운데 정렬)와 같은 자리.
- **복구 탭**: 두산 상태는 `get_robot_state`·`get_robot_mode`·`get_current_posx`(1초마다), 알람은 `/dsr01/error`(앱 켜기 전 마지막 알람은 `get_last_alarm`).
  `보호정지 해제`(`set_robot_control` 2, 상태 5·9일 때만)·`서보 켜기`(3, 상태 3·10일 때만)는 확인 창 뒤 보냄 — 해제해도 로봇은 움직이지 않음. 그다음 `위로 올리기` → `홈 이동`.
  **비상정지(상태 6)·직접 교시·안전 설정은 앱으로 하지 않고 펜던트에서.** 보호정지면 탭 이름이 `복구 ⚠`.
  ※ 에뮬레이터는 알람 3210 뒤에도 '대기'로 남아 보호정지 → 해제는 시뮬레이션으로만 확인(2026-12-15). 실기 확인 필요.
- **작업면 보정 탭**: 보정은 `workspace.json` 임시 복사본(`--file`)에 저장되게 돌리고, 끝나면 이전 → 새 값을 보여 주고 **저장을 누를 때만** 실제 파일에 반영(이전 파일은 `config/history/`). 정지·실패·저장 안 함이면 그대로.
  관람객 작업 중·다른 동작 중·결과 대기 중·`--sim`·작업면 미측정이면 버튼 꺼짐. 보정 중에는 다른 조작 버튼 꺼짐. 정지(Esc)는 보정 프로세스를 바로 끝냄(SIGKILL: 끝날 때 홈으로 가는 정리 동작도 막음).
  기준점 잡기(`anchor`)·붓 0점(`zero`)·붓펜 길이(`pen --touch`)는 사람이 보고 입력하는 단계라 터미널에서.
- **넣지 않은 것**: 조그·시험 쓰기·속도 조절 (펜던트·터미널에서. 위험에 비해 이득이 작음).
- **기록**: 화면 아래 `명령 기록` 칸(최근 500줄, 한 줄씩·긴 메모는 두 번 눌러 전체 보기, 머리줄 `작게/반반/크게/접기`·경계선 끌기로 크기 조절, 작은 화면(1366×768 등)은 `작게`로 시작, `파일 열기`, 줄 수는 `config.LOG_ROWS`) + 파일 `~/.hanseokbot/admin_qt.log`(1 MB × 4개 순환). `HANSEOKBOT_LOG_DIR`로 위치 변경. 붓펜 낙하 신호는 처음 받을 때와 멈출 때만 한 줄씩 남깁니다.
- **로봇 노드 오류·붓펜 낙하:** 상태 카드 `로봇 노드`에 오류 문구(`/robot_detail`의 error)를 붙여 보이고, `복구` 탭(이름이 `복구 ⚠`로 바뀜) 맨 위에 할 일(오류 → 홈 이동, 낙하 → 붓펜을 꽂고 `펜 들기`)을 띄웁니다. 이 상태에서는 `관람객 화면 잠금 풀기`를 하지 않고 이유를 한국어로 알려 줍니다(풀어도 1초 안에 다시 잠기므로). 로봇이 동작 중일 때도 풀지 않습니다. 낙하 뒤 `홈 이동 → 붓펜 꽂기 → 펜 들기` 순서는 가짜 로봇으로만 확인(실기 확인 필요).

## 토픽 (웹 `static/js/config.js`, `tools/fake_robot.py`, `tools/mock_rosbridge.py`와 같아야 함 → 바꾸면 네 곳 모두)

| 용도 | 이름 (`config.py`) | 타입 | 방향 |
|---|---|---|---|
| 명령 | `/hanseokbot/admin_cmd` | `std_msgs/String` JSON `{"id","cmd"}` | 앱 → 로봇 |
| 결과 | `/hanseokbot/admin_result` | `std_msgs/String` JSON `{"id","cmd","ok","msg"}` | 로봇 → 앱 |
| 로봇 상태 | `/hanseokbot/robot_status` | `std_msgs/String` idle/writing/busy/error | 로봇 → 앱 |
| 진행률·완료·붓펜 낙하 | `/hanseokbot/write_progress`·`/hanseokbot/write_done`·`/hanseokbot/pen_dropped` | Int32·Bool·Bool | 로봇 → 앱 (표시만) |
| 정지 | `/dsr01/dsr_controller2/motion/move_stop` | `dsr_msgs2/srv/MoveStop` (`int32 stop_mode` → `bool success`) | 앱 → 두산 드라이버 |
| 두산 상태·모드·위치 | `/dsr01/dsr_controller2/system/get_robot_state`·`get_robot_mode`·`aux_control/get_current_posx` | `dsr_msgs2/srv/*` | 앱 → 두산 드라이버 (복구 탭) |
| 복구 | `/dsr01/dsr_controller2/system/set_robot_control` | `SetRobotControl` (2 보호정지 해제, 3 서보 켜기) | 앱 → 두산 드라이버 |
| 알람 | `/dsr01/error`, `system/get_last_alarm` | `RobotError`, `GetLastAlarm` | 두산 드라이버 → 앱 |

로봇 노드가 지킬 약속은 웹과 같습니다(`INTEGRATION.md` §2-1): 명령은 한 번에 하나, 동작 중 `robot_status = busy`(1초마다), 그동안 `write_text`는 `write_done(false)`, 정지 뒤 스스로 다시 움직이지 않음.

## 구조

```
admin_qt/
├─ __main__.py   실행·인자 (--sim, --full, --stop-service)
├─ app.py        창: 머리줄(신호등·모드), 상태 카드, 정지, 탭, 조작 버튼, 확인 창, 시간 초과, 기록
├─ dashboard.py  대시보드 탭 (charts.py: 막대·도넛·카드, QPainter만)
├─ robot_view.py 로봇 탭 (J1~J6·XYZABC·조작)
├─ recovery.py   복구 탭(두산 상태·알람·보호정지 해제·관람객 잠금 풀기), 진단 탭
├─ settings_panel.py  옵션(options.json)·붓펜 오프셋(workspace.json) 편집
├─ content.py    콘텐츠 탭 (추천 문구·K-스타·예외 글자)
├─ logs_tab.py   기록 탭 (작성·오류·로봇 오류 획 단위, CSV)
├─ faults.py     로봇 오류 → 어느 글자 몇 번째 획
├─ api_client.py 웹 서버 API (urllib)
├─ calib.py      작업면 보정 탭(calibrate.py check / workspace --heights 1, 저장 전 확인)
├─ links.py      RosLink(rclpy) / SimLink(ROS 없음) — 같은 Qt 시그널 (두산 상태·알람·복구 포함)
├─ paper.py      A5 배치 계산(웹 paper.js와 같은 규칙) + 미리보기 위젯
├─ config.py     토픽·서비스·시간·종이 값
└─ tests/        pytest (ROS 없이)
```

rclpy와 Qt 이벤트 루프: rclpy는 `SingleThreadedExecutor`를 **별도 스레드**에서 spin하고, 구독 콜백은 Qt 시그널만 emit합니다. 시그널은 메인 스레드 이벤트 루프로 넘어가 처리되므로 위젯은 메인 스레드에서만 바뀝니다. 정지 서비스는 `call_async` + 완료 콜백이라 화면이 멈추지 않습니다.

## 확인

```bash
cd hmi && QT_QPA_PLATFORM=offscreen python3 -m pytest -q admin_qt/tests    # 60개(12/15), ROS 없이
```

실기·ROS 확인 순서 (fake_robot):
1. 앱 상태 줄: 로봇 상태 `대기 (idle)`, 명령 받는 노드 `1개`.
2. `펜 들기` → 버튼 주황, 로봇 상태 `busy`, 6초 뒤 `완료`. 그동안 다른 이동 버튼 꺼짐.
3. 응답 없음: `python3 -m admin_qt --sim`에서 `결과 안 보냄`을 켜고 명령 → 90초 뒤 `응답 없음`, 끄고 다시 명령하면 정상. (fake_robot의 `s`는 **글쓰기 진행만** 멈추고 관리자 결과는 그대로 보내므로 이 확인에 못 씀)
4. fake_robot을 끄면(Ctrl+C) 몇 초 안에 명령 받는 노드 `없음`, 이동 버튼 꺼짐.
5. 정지: 드라이버가 없으면 누르는 즉시(1초 안) `정지 서비스 … 가 보이지 않음` 빨간 창이 떠야 정상(3초 뒤 창이 또 뜨면 안 됨). ws_dsr 없이 실행했으면 `dsr_msgs2를 못 불러옴` 창. 드라이버 없이 성공까지 보려면 `python3 tools/fake_robot.py --ros-args -p stop_service:=true`(ws_dsr source 필요).
