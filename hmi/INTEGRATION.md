# HMI ↔ ROS2 통합 가이드

ROS2 쪽(`ros2_ws/`)을 HMI 화면에 연결할 때 이 문서만 보면 됩니다.
위에서부터 순서대로 하면 됩니다. 더 깊이 볼 것만 아래쪽에 있습니다.
로봇 없이 화면을 확인하는 방법(`server.py --robot sim`, 가짜 로봇, 자동 테스트, 체크리스트)은 [TESTING.md](TESTING.md)에 있습니다.

```
[관람객 화면] ── WebSocket /ws/robot ──▶ server.py 게이트웨이 (rclpy 노드 hmi_gateway) ── Action write_job (없으면 토픽) ──▶ 로봇 노드 (M0609)
         │                                        ◀── 토픽 robot_status·robot_detail·write_progress·pen_dropped ──┘
         └── HTTP (REST) ──▶  server.py (FastAPI) ──▶  hanseokbot.db (SQLite)  + PyQt 로봇 조작 앱 켜기·끄기
[PyQt 관리자 앱] ── rclpy ──▶ 서비스 /hanseokbot/admin (없으면 admin_cmd 토픽) · 정지 서비스 ──▶ 두산 드라이버
```
**12/18 게이트웨이:** 웹 서버는 화면 때문에 어차피 늘 켜져 있어야 하므로, 그 서버(`ros_gateway.py`)가 ROS 통로를 맡습니다. rosbridge·rosapi 프로세스가 빠지고, 브라우저 라이브러리(roslib 1.4.1)가 못 하던 Action을 서버가 rclpy로 씁니다. 브라우저는 ROS를 모르고 `{"op": "write_text"}` 같은 JSON만 주고받습니다(약속은 `ros_gateway.py` 머리말). 아래 §2의 토픽 약속은 로봇 노드 쪽에서 그대로입니다.
- **로봇 노드와의 통신은 ROS 2(Action `write_job` + 토픽)**입니다. 12/18부터 화면이 아니라 `server.py`의 게이트웨이가 주고받습니다(전에는 화면이 rosbridge로 토픽을 직접).
- `server.py`는 화면 파일 제공 + DB(문구, 기록, 붓펜 횟수, 잠금 상태) + PyQt 관리자 앱 켜기·끄기(`/api/admin-qt/start|ping|stop`) + 붓 초상화 사진 변환(`/api/portrait/*`, 휴대폰 업로드 8001)만 합니다. 12/18부터 로봇 게이트웨이(`/ws/robot`, `--robot ros|sim|off`)도 맡습니다(PyQt 앱은 따로 rclpy).
- 로봇 노드는 **토픽 5개**(§2) + **관리자 명령 토픽 2개와 `busy` 상태**(§2-1) + **거절 토픽**(§2 약속 5) + **붓 초상화 토픽 1개**(§2-2)만 맞추면 됩니다. 웹 쪽 코드를 고칠 필요는 없습니다(Action `/hanseokbot/write_job`이 있으면 게이트웨이가 그것을 씀).
- 관리자 로봇 조작은 **PyQt 앱(`admin_qt/`, rclpy로 ROS 직접 통신) 하나**입니다(웹에 있던 같은 기능은 2026-12-15 뺌). PyQt 앱은 웹에서 관리자 비밀번호를 넣으면 `server.py`가 켜고 첫 화면으로 돌아가면 끕니다(`--admin-qt ros|sim|off`, 기본 ros). ros 모드에서는 **server.py를 ROS·ws_dsr를 source한 터미널에서** 띄우세요. 통신 이름(토픽·서비스·Action·두산 이름)은 12/18부터 `ros2_ws/tools/hmi_topics.py` 한 곳에만 있고, 게이트웨이·`admin_qt/config.py`·`tools/fake_robot.py`가 가져다 씁니다.
- **진짜 로봇 노드는 `ros2_ws/tools/hanseokbot_node.py`입니다** (2026-12-14, PR #20). 실행·확인 방법은 `ros2_ws/README.md` "로봇 노드". `tools/fake_robot.py`는 시험용으로 남겨 둡니다. 붓 초상화(§2-2)도 노드가 받습니다(`Bridge.on_draw_portrait`). 가상 모드 확인 완료, 실기 시험 중(12/15).

---

## 1. 통합할 때 바꿀 값 (5분 체크리스트)

웹 값은 **`static/js/config.js`**, 통신 이름은 `ros2_ws/tools/hmi_topics.py`(12/18), 관리자 앱 값은 `admin_qt/config.py`에 있습니다. 표시: `grep -rn "TODO(통합)" hmi`

| # | 바꿀 것 | 위치 | 지금 값 | 정하는 사람 |
|---|---|---|---|---|
| 1 | 토픽명 7개 (관리자 명령 2개 포함 §2-1) — **확정**: `/hanseokbot/` 아래 (2026-12-14) | `ros2_ws/tools/hmi_topics.py` (12/18부터 여기만, config.js에는 없음) | `/hanseokbot/write_text` 등 | 로봇·게이트웨이·PyQt가 같이 씀 |
| 2 | 토픽명 (테스트 도구) | `tools/fake_robot.py`도 `hmi_topics.py`를 가져다 씀 (`mock_rosbridge.py`는 12/18 삭제, 대신 `server.py --robot sim`) (12/18) | 위와 같음 | 고칠 것 없음 |
| 3 | 게이트웨이 주소 (12/18, 전 `ROSBRIDGE_URL`) | `static/js/config.js` `GATEWAY_URL` | `null` = 화면을 준 서버의 `/ws/robot` | 보통 그대로. 로봇 PC는 `server.py`를 띄운 PC와 같은 `ROS_DOMAIN_ID`면 됨 |
| 4 | 붓펜 교체 기준 횟수 X [각주 2] | `static/js/config.js` `PEN_REPLACE_X` | `null` (미정) | 붓펜 실험 후 |
| 5 | 종이·글자 칸 [각주 4] | `static/js/config.js` `PAPER` | **A5 210×148, 여백 25(12/15 20 → 25), 칸 25 mm → 최대 18칸(띄어쓰기 포함)**. `static/layout.json`(`ros2_ws/tools/export_layout.py`가 robot.yaml로 만듦)이 있으면 그 값 우선. `MAX_CHARS`는 더 줄일 때만 | 로봇 `robot.yaml` `writing.cell_mm`·`paper`와 같게 |
| 5-1 | 정지 서비스 | `admin_qt/config.py` `STOP_SERVICE` | `/dsr01/dsr_controller2/motion/move_stop`, `stop_mode: 1` | 로봇 PC에서 `ros2 interface show`로 확인 |
| 6 | 쓸 수 없는 글자 [각주 1] | `static/available_chars.json`·`static/blocked_chars.json`(생성 파일, `glyph_data/scripts/export_available_chars.py`·`export_blocked_chars.py`) + PyQt `콘텐츠 > 예외 글자`(DB) | 쓸 수 있는 글자·채택안·막은 글자는 두 파일의 `adopted`·`count`·`chars` 참고 (12/18 smooth_v18) | 채택안이 바뀌면 두 스크립트 다시 실행 (README '쓸 수 없는 글자 막기') |
| 7 | 보내는 글자 형식 확인 | `static/js/screens/writing.js` | String에 한글 그대로 | 로봇 노드 담당 |
| 8 | 관리자 비밀번호 | `static/js/config.local.js` (커밋 안 함, `config.local.example.js`를 복사) | 없으면 `config.js`의 `admin` | 운영 전. 저장소가 공개라 config.js에 적지 않는다 |
| 9 | (선택) 작성 타임아웃 | `static/js/config.js` `WRITE_TIMEOUT_MS` | 0 = 끔 (12/15 사용자 결정) | 켜려면 ms로 (예전 5분). 쓸 때마다 집기·꽂기·꽂기 복구 시간까지 넉넉히 |
| 10 | 로봇 응답 없음 잠금 | `static/js/config.js` `ROBOT_STATUS_STALE_MS` | `5000` (12/14 켬) | 로봇 노드가 `robot_status`를 1초마다 보냄(hanseokbot_node). 화면을 켠 뒤 상태를 한 번 받은 다음부터 잼. 끄려면 `null` |

> 토픽명을 바꾸면 **1번과 2번을 같이** 바꿔야 가짜 로봇 도구도 계속 쓸 수 있습니다.

---

## 2. 토픽 표 (로봇 노드가 맞춰야 할 것)

| 용도 | 토픽명 | 메시지 타입 | 방향 | 언제 보내나 | 예시 | 웹이 하는 일 |
|---|---|---|---|---|---|---|
| 쓸 글자 | `/hanseokbot/write_text` | `std_msgs/String` | 웹 → 로봇 | 관람객이 확인을 누를 때 1번 | `data: "사랑해요 여러분"` | 보낸 뒤 '작성 중' 화면, 새 입력 막음 |
| 진행률 | `/hanseokbot/write_progress` | `std_msgs/Int32` | 로봇 → 웹 | **글자 하나를 다 쓸 때마다** | `data: 1`, `2`, `3` … | n번째 글자까지 먹색. `robot_detail`이 오면 그걸로 획 단위 표시(아래 상세 상태) |
| 쓰기 완료 | `/hanseokbot/write_done` | `std_msgs/Bool` | 로봇 → 웹 | 작업이 끝날 때 1번 | `data: true` (성공) / `false` (실패) | 붓펜 횟수 +1, 기록 저장 → true: 완성 화면 / false: 잠금 |
| 붓펜 낙하 | `/hanseokbot/pen_dropped` | `std_msgs/Bool` | 로봇 → 웹 | 낙하 감지 순간 + **다시 꽂을 때까지 1초마다 `true`** | `data: true` | 즉시 잠금 (`false`는 무시, 여러 번 와도 잠금 1번) |
| 거절 | `/hanseokbot/write_rejected` | `std_msgs/String` | 로봇 → 웹 | 움직이기 전에 거절할 때 1번 (`write_done` 대신) | `data: "글자 데이터 없음 닳"` | **잠그지 않고** 안내 후 첫 화면. 기록은 `실패`(이유), 붓펜 횟수 그대로 |
| 상세 상태 | `/hanseokbot/robot_detail` | `std_msgs/String` (JSON) | 로봇 → 관리자·관람객 화면 | 상태가 바뀔 때·획마다·1초마다 | `{"state":"WRITE","stroke":5,"strokes":21,"error":"","pen":"hand",…}`. 쓰다가 오류면 ERROR 동안 오류 난 획 자리 `char`·`char_index`(0부터)·`char_stroke`(1부터)·`char_strokes`·`stroke`·`strokes`도 붙음 | PyQt 운영 화면·기록의 획 단위 오류 (`admin_qt/faults.py`, 노드가 보내면 정확, 아니면 추정). 관람객 작성 중 화면: `text`가 보낸 문구와 같으면 `stroke`/`strokes`·`cur_char`·`cur_char_stroke`로 획 단위 진행, `state`로 안내 문구(붓 집는 중 등) (#48) |
| 로봇 상태 | `/hanseokbot/robot_status` | `std_msgs/String` | 로봇 → 웹 | 상태가 바뀔 때 + **1초마다 권장** | `"idle"` / `"writing"` / `"busy"`(관리자 동작 중, §2-1) / `"error"` | `error`면 즉시 잠금, 관리자 창에 표시. `ROBOT_STATUS_STALE_MS` 동안 안 오면 `로봇 응답 없음` 잠금 |

### 로봇 노드와의 약속 (꼭 지켜 주세요)
1. **진행률은 공백을 뺀 글자 수**입니다. `"사랑해요 여러분"`은 7글자 → `1, 2, … 7`을 보낸 뒤 `write_done(true)`.
   (웹은 받은 숫자 n만큼 앞에서부터 채웁니다. 숫자를 건너뛰어도 괜찮지만 줄어들면 안 됩니다. 12/15 #48부터 글씨 작성 중 화면은 `robot_detail`의 획 정보로 획 단위로 채우고, 상세가 안 오면(가짜 로봇 등) 이 숫자로 글자 단위로 채웁니다.)
2. 받은 문자열은 **완성형 한글(가~힣)과 공백(' ')만**, **띄어쓰기 포함 18칸 이하**(A5·여백 25 mm·칸 25 mm → 6칸 × 3줄)로 들어옵니다. 웹은 앞뒤 공백 제거·연속 공백은 하나로 줄여서 보냅니다. 웹 미리보기는 `ros2_ws/tools/paper_layout.py arrange(mode='center')`와 같은 **가운데 정렬**(어절 단위 줄 나눔, 줄마다 가로 가운데, 덩어리 세로 가운데)로 그립니다. 로봇 `write_text.py`도 기본이 가운데 정렬이라 옵션 없이 쓰면 같은 자리입니다(예전 방식 `--align top_left`로 돌리면 `config.js` `PAPER.ALIGN`도 `'top_left'`로). 배치 규칙을 바꾸면 `static/js/paper.js`도 같이 바꾸고 `hmi/tests/test_paper_js_matches_python.py`를 돌려 주세요.
3. 한 번에 **작업 하나**입니다. 웹은 `write_done`을 받기 전에는 다음 글자를 보내지 않습니다.
4. 쓰다가 멈추게 되면 `write_done(false)`나 `robot_status("error")`를 보내 주세요. (작성 타임아웃은 12/15부터 기본 꺼짐: 아무것도 안 보내면 화면은 계속 '작성 중'. 노드가 죽은 경우는 `ROBOT_STATUS_STALE_MS` 잠금이 잡음)
5. glyph_db에 없는 글자를 받으면 `write_rejected`(이유)를 보내 주세요(2026-12-14 결정. 예전에는 `write_done(false)`라 화면이 잠겼음. 웹이 `available_chars.json`으로 미리 막지만 목록과 glyph_db가 어긋날 수 있으니 로봇 쪽 검사도 유지). 목록에 있는데 못 쓰는 글자는 그 글자를 관리자 화면 **예외 글자**에 추가하면 다음부터 웹이 미리 막습니다.
6. ⚠ **`robot_status`는 반드시 1초마다 다시 보냅니다** (12/14부터 필수). 화면은 `config.js`의 `ROBOT_STATUS_STALE_MS`(`5000`, 사용자 결정) 동안 상태가 안 오면 `로봇 응답 없음`으로 잠급니다(화면을 켠 뒤 첫 상태를 받은 다음부터 잼). **노드를 고치다가 1초 발행을 지우거나 주기를 늘리면 화면이 계속 잠깁니다.** 그럴 때는 `ROBOT_STATUS_STALE_MS`도 같이 바꾸세요. hanseokbot_node는 FSM과 따로 도는 타이머(`StatusBeat`, 주기 `hmi_topics.STATUS_PERIOD_S`)로 보내고, 간격이 2.5초를 넘으면 노드 로그에 경고를 남깁니다. `ros2_ws/tools/tests/test_hanseokbot_node.py`의 `test_status_period_*`·`test_heartbeat_*`가 이 약속을 지키는지 봅니다. `tools/fake_robot.py`와 `server.py --robot sim`도 1초마다 보냅니다.
7. **붓펜 낙하는 한 번만 보내면 놓칠 수 있습니다**(그 순간 화면·게이트웨이 연결이 재연결 중이면 사라짐). 붓펜을 다시 꽂을 때까지 `pen_dropped(true)`를 1초마다 보내고, 같이 `robot_status("error")`도 보내 주세요. 웹은 둘 중 하나만 받아도 잠급니다.
8. 웹은 새로고침되어도 **보낸 작업을 다시 보내지 않고** 이어서 `write_done`을 기다립니다. 새로고침 뒤 처음 받은 `robot_status`가 `idle`이면 그사이 끝난 것으로 보고 `완료`로 정리합니다. 또 `robot_status`가 `writing`·`busy`인 동안은 새 글자를 보내지 않으니, 쓰는 동안 `writing`을 꼭 유지해 주세요(`busy`는 §2-1 관리자 동작 중).
9. 타임아웃·낙하로 잠긴 뒤에 `write_done`이 늦게 오면 웹은 붓펜 횟수만 +1 하고 기록에 메모를 남깁니다.

### 2-1. 관리자 `로봇 조작` (펜던트 대신 쓰는 수동 조작, PyQt 앱 `admin_qt/`)

이 표의 토픽·서비스는 **PyQt 앱이 rclpy로 직접** 씁니다(웹은 쓰지 않음). 값은 `admin_qt/config.py`.

| 용도 | 이름 | 타입 | 방향 | 내용 |
|---|---|---|---|---|
| 명령 | `/hanseokbot/admin_cmd` | `std_msgs/String` (JSON) | 앱 → 로봇 | `{"id": 17340000001, "cmd": "home"}` |
| 결과 | `/hanseokbot/admin_result` | `std_msgs/String` (JSON) | 로봇 → 앱 | `{"id": 17340000001, "cmd": "home", "ok": true, "msg": "홈 도착"}` — **같은 id**로 끝날 때 1번 |
| 정지 | `/dsr01/dsr_controller2/motion/move_stop` | `dsr_msgs2/srv/MoveStop` (서비스) | 앱 → 두산 드라이버 | `{"stop_mode": 1}` (DR_QSTOP). 필드 `int32 stop_mode`, 1 = DR_QSTOP **확인함**(ws_dsr, 실제 호출 0.2초 성공, 2026-12-14). server.py(→ PyQt 앱)는 **ws_dsr를 source한 터미널**에서 실행 |

`cmd` 목록과 로봇 쪽에서 부를 기존 코드 (`ros2_ws/tools/`):

| cmd | 버튼 | 기존 코드 | 로봇 노드가 지킬 것 |
|---|---|---|---|
| `home` | 홈 이동 | `dsr_robot.Robot.home()` (movej `home_posj`) | 붓이 종이에 닿아 있으면 먼저 들기 |
| `lift` | 위로 올리기 | `pen_station.py up --mm 100` (`move_up`) | |
| `pen_pick` | 펜 들기 (거치대에서 집기) | `pen_station.py pick` (늘 기울여 깊게 잡기, robot.yaml tilt_grip) | 집기·글씨·꽂기 모두 같은 잡기 (12/18 수직 잡기 옵션 없앰) |
| `pen_place` | 펜 꽂기 (거치대에 넣기) | `pen_station.py place` (기본 = 기울여 깊게 잡기) | 기울여 잡기 실기 성공 1회(12/14) → 결과 msg에 바닥 판정값 |
| `grip_open` / `grip_close` | 그리퍼 열기·닫기 | `gripper.py open/close` (DO1·DO2) | 열면 쥔 펜이 떨어짐 (화면이 확인 창을 띄움) |
| `pause` / `resume` | 일시정지·재개 | `motion/move_pause`·`move_resume` 서비스 | 쓰는 중에도 받음 |
| `reconnect` | 로봇 다시 연결 | `real_io.RealIO.reconnect` | 오류 상태에서만. 로봇은 움직이지 않음. 드라이버가 답하지 않으면 드라이버만 다시 켬 |
| `authority_take` / `authority_give` | 제어권 가져오기·펜던트에 넘기기 | `real_io.RealIO.authority_take`·`authority_give` | 패치한 드라이버(`scripts/build_driver_patch.sh`)에서만. 넘기기는 대기 중일 때만 |
| `stop` | 정지 버튼 (서비스와 함께 옴) | — | 남은 동작 순서를 버리고 ERROR. **스스로 다시 움직이지 않음** |

약속
1. 명령은 **한 번에 하나**. 쓰는 중(`writing`)이거나 다른 명령을 하는 중이면 바로 `ok: false, msg: "작업 중"`으로 거절. (화면도 막지만 노드가 최종 검사)
1-1. **관리자 동작을 하는 동안 `robot_status = "busy"`**를 보내고(1초 주기 포함), 끝나면 `idle`. 그동안 `/write_text`가 오면 **쓰지 않고** `write_rejected("관리자 동작 중")`. 화면은 `busy`이거나 결과를 기다리는 동안 첫 화면 복귀와 관람객 전송을 막습니다. (QA P1: 펜 집기 직후 복귀 → 관람객 전송 → 집기와 쓰기가 겹침)
2. DSR 호출은 노드의 한 스레드에서만 (`docs/FSM_DESIGN.md` 5절). 스크립트를 따로 실행하면 노드가 두 개가 되어 충돌함.
3. 결과는 앱이 `ADMIN_CMD_TIMEOUT_S`(명령별 값은 `ADMIN_CMD_TIMEOUT_BY_CMD`, `admin_qt/config.py`) 안에 받아야 함. 넘으면 화면에 `응답 없음`.
4. 정지 버튼은 **소프트웨어 정지**입니다. 안전 등급 비상정지는 펜던트·비상정지 버튼이고, 그 해제·전원은 로봇에서 직접 합니다.
5. 노드 경로(`ros2_ws/tools/real_io.py` `_watched`)는 `amovesx` 폴링 중 정지·일시정지·감시 깃발을 보고, 획이 끝나면 `get_robot_state`로 보호정지·비상정지를 확인합니다(FSM_DESIGN E4/E16). 노드 없이 `write_text.py`·`dsr_robot.py`로 직접 쓸 때는 여전히 정지와 "끝남"을 구분하지 못합니다. `get_robot_state` 값(5·6 외)은 확인 필요.
6. **점검 잠금 중에도 로봇 조작 버튼은 켜져 있습니다**(의도한 동작: 붓펜 낙하·오류 뒤 펜던트 대신 복구하려고). 잠금은 관리자 창을 닫거나 운영 화면의 `관람객 화면 잠금 풀기`를 누르면 풀립니다.
6-1. 앱은 rclpy로 `/admin_cmd` 구독 노드 수와 정지 서비스가 보이는지를 확인해 표시합니다. **구독 노드가 0개면 정지 말고 버튼을 막습니다**(로봇 노드가 꺼진 것).
6-2. 정지는 단추로만(키보드 단축키 없음, 12/17). 정지 서비스가 실패하면 경고 창을 띄웁니다. 명령·결과는 `hmi/logs/admin_qt.log`에 남습니다.
7. 정지 서비스 이름은 드라이버가 `<이름공간>/dsr_controller2/motion/move_stop`으로 만듭니다(두산 서비스 약 230개가 모두 `/dsr01/dsr_controller2/…` 아래. 가상 드라이버 `m0609_rg2_bringup mode:=virtual`에서 확인, 2026-12-14 QA). 예전 문서의 `/dsr01/motion/move_stop`은 틀린 이름이라 정지가 항상 실패했습니다. 실제 로봇(`mode:=real`)도 같을 것으로 보지만 **실기에서 `ros2 service list | grep move_stop`으로 한 번 확인**하세요.

### 2-1-1. 서비스·Action (12/18, 빌드한 경우만)

관리자 창은 `/hanseokbot/admin` 서비스(`hanseokbot_interfaces/srv/AdminCommand`)가 보이면 그것으로 명령을 보내고, 없으면 위 `admin_cmd` 토픽으로 보낸다. 결과는 같은 꼴(`{"id","cmd","ok","msg"}`)로 화면에 들어온다. 서비스로 온 명령의 결과는 `admin_result` 토픽에 다시 나가지 않는다. 글씨 한 작업을 Action `/hanseokbot/write_job`로도 보낼 수 있다(웹은 토픽 그대로). 자세히: `ros2_ws/README.md` 「통신」.

### 2-2. 붓 초상화 (`/hanseokbot/draw_portrait`)

| 용도 | 토픽명 | 타입 | 방향 | 내용 |
|---|---|---|---|---|
| 초상화 작업 | `/hanseokbot/draw_portrait` | `std_msgs/String` (JSON) | 웹 → 로봇 | `{"id": 기록 id, "name": "사랑해 대한민국", "total": 46, "job": {...}}` (약 10 KB) |
| 진행률 | `/hanseokbot/write_progress` (글씨와 같음) | `std_msgs/Int32` | 로봇 → 웹 | 초상화 획을 하나 끝낼 때마다 1, 2 … 획 수, 이어서 글 글자마다 … `total` |
| 완료 | `/hanseokbot/write_done` (글씨와 같음) | `std_msgs/Bool` | 로봇 → 웹 | 끝날 때 1번 |

- `job`은 `hmi/portrait.py convert()` 결과입니다. 종이 mm(왼쪽 위 원점, y 아래) 좌표의 초상화 획 `portrait.strokes = [[[x, y, 굵기mm], …], …]`(그리는 순서, 점들이 모두 같은 자리면 얼굴 점 = 긋지 않고 눌렀다 듦)과 글 칸 `name.cells = [{ch, x, y, size}]`(세로쓰기 20 mm, 한 열 4자·어절마다 왼쪽으로 열 바꿈, 최대 2열, 오른쪽 끝·아래쪽 맞춤). '이대로 그리기'를 누르면 같은 내용이 `hmi/portraits/<시각>_<토큰>.json`에도 남습니다(다시 찍은 사진·원본 사진은 저장 안 함).
- 로봇 노드(`ros2_ws/tools/hanseokbot_node.py`)가 이 토픽을 받습니다(12/15, `Bridge.on_draw_portrait` → FSM `submit_portrait`, 글씨와 같은 펜 집기·길들이기·홈 순서, 기울여 잡은 붓펜 길이). 12/16 실기에서 92획을 끝까지 그렸고, 멈춤 없이 잇기는 실기 확인 전입니다. 「이름 없이 그림만」이면 `name`이 빈 문자열이고 글 칸이 없으며 그림은 종이 가운데에 놓입니다. 노드 밖에서 손으로 돌릴 때는 `ros2_ws/tools/draw_portrait.py`의 `plan(job, ws, cfg)` → `run(robot, steps, ws, on_progress=…, should_stop=…)`를 부르면 됩니다. `on_progress(n)`이 위 진행률 숫자를 그대로 줍니다. 손으로 돌리기: `python3 ros2_ws/tools/draw_portrait.py hmi/portraits/<파일>.json --plan`(계획만) / `--hover-mm 30`(허공).
- 글씨와 같은 약속(§2 약속 3·4·8: 한 번에 하나, 쓰는 동안 `writing` 유지, 실패면 `write_done(false)`)을 지킵니다. 초상화 타임아웃은 `config.js PORTRAIT.TIMEOUT_MS`(12/15부터 0 = 끔)입니다.
- 글자 데이터에 없는 글자가 오면 `plan()`이 `ValueError`(글자 데이터에 없음)를 내니 `write_done(false)`를 보내 주세요.

### 로봇 노드 최소 예시 (rclpy, 구조 설명용. 실제 노드는 `ros2_ws/tools/hanseokbot_node.py`)
궤적 실행은 수십 초 걸리므로 **구독 콜백 안에서 직접 쓰면 안 됩니다.** 콜백이 막히면 상태·진행률 발행과 다른 콜백이 멈춥니다.
아래처럼 콜백은 작업만 넘기고, 실제 쓰기는 별도 스레드에서 합니다.
```python
import threading, queue
from std_msgs.msg import String, Int32, Bool

class Writer(Node):
    def __init__(self):
        super().__init__('hanseokbot_writer')
        # 토픽명 — ros2_ws/tools/hmi_topics.py와 같게 (12/18부터 이름은 여기 한 곳)
        self.pub_progress = self.create_publisher(Int32,  '/hanseokbot/write_progress', 10)
        self.pub_done     = self.create_publisher(Bool,   '/hanseokbot/write_done', 10)
        self.pub_pen      = self.create_publisher(Bool,   '/hanseokbot/pen_dropped', 10)
        self.pub_status   = self.create_publisher(String, '/hanseokbot/robot_status', 10)
        self.create_subscription(String, '/hanseokbot/write_text', self.on_text, 10)
        self.state, self.pen_dropped = 'idle', False
        self.jobs = queue.Queue()
        threading.Thread(target=self.worker, daemon=True).start()
        self.create_timer(1.0, self.heartbeat)           # 상태(+낙하) 1초마다

    def on_text(self, msg):                              # 콜백은 바로 끝낸다
        if self.state == 'writing':
            self.get_logger().warn('작성 중에 새 글자 수신 → 무시'); return
        self.set_state('writing')
        self.jobs.put(msg.data)

    def worker(self):                                    # 실제 쓰기는 여기서 (막혀도 됨)
        while True:
            text = self.jobs.get()
            chars = [c for c in text if not c.isspace()]
            ok = True
            for i, ch in enumerate(chars, start=1):
                if not self.write_one_char(ch):          # ← 팀 코드: 궤적 실행, 실패·낙하면 False
                    ok = False; break
                self.pub_progress.publish(Int32(data=i))
            self.pub_done.publish(Bool(data=ok))
            self.set_state('idle' if ok else 'error')

    def set_state(self, s):
        self.state = s
        self.pub_status.publish(String(data=s))

    def heartbeat(self):
        self.pub_status.publish(String(data=self.state))
        if self.pen_dropped:                             # 낙하 감지 코드에서 True로, 다시 꽂으면 False
            self.pub_pen.publish(Bool(data=True))
```
> **로봇 동작(DSR) 호출은 이 HMI 노드와 분리하는 것을 권장합니다.** 두산 예제처럼 DSR 명령(`movel`, `set_tool` 등)을 쓰는 전용 노드를 따로 두고, 이 노드는 토픽만 중계하게 하면 DSR 호출이 막혀도 상태·진행률 발행이 멈추지 않습니다. 같은 노드 안에서 DSR 서비스를 동기 호출해야 한다면 서비스 응답을 받을 executor 스레드가 필요합니다(`MultiThreadedExecutor` 등).
> 환경(DART 2.12.1, doosan-robot2 Jazzy 브랜치)에서의 정확한 호출 방식은 **확인 필요**입니다 — 팀의 `ros2_ws/` 예제에 맞추세요.
> 동작 전체 예시(터미널로 낙하·오류 흉내)는 `tools/fake_robot.py`입니다.

---

## 3. 실행 방법

### A. 실제 운영 / 실제 ROS2 연동 (한 PC, 터미널 2개)
보통은 `scripts/run_hanseokbot.sh`(launch)가 한 번에 띄웁니다. 아래는 따로 띄울 때입니다.
팀 환경: **ROS 2 Jazzy, `ROS_DOMAIN_ID=70`, 한 PC에서 서버(게이트웨이)·브라우저·로봇 노드를 모두 실행**. 12/18부터 rosbridge는 띄우지 않습니다.
ROS 명령을 쓰는 터미널마다 먼저 아래 두 줄을 실행하세요(또는 `~/.bashrc`에 추가). **도메인이 다르면 토픽이 서로 안 보입니다.**
```bash
source /opt/ros/jazzy/setup.bash
export ROS_DOMAIN_ID=70
```
```bash
# 1) HMI 서버 + 로봇 게이트웨이 (처음 한 번: 아래 "파이썬 패키지 설치", fonts/에 ChosunGs.TTF 넣기)
#    ⚠️ ROS와 두산 워크스페이스(ws_dsr)를 source한 터미널에서 띄울 것. 게이트웨이·PyQt 관리자 앱이 rclpy·dsr_msgs2를 씀
source ~/ws_cobot_pjt/ws_dsr/install/setup.bash
cd hmi && python3 server.py --robot ros                           # http://localhost:8000 (ros가 기본)

# 2) 로봇 노드 (팀 코드)  — 로봇이 없으면 대신: python3 tools/fake_robot.py
```
브라우저(Chrome)에서 `http://localhost:8000` → F11(전체 화면).

**실행 환경: ROS 2 Jazzy (Ubuntu 24.04, Python 3.12)**

**파이썬 패키지 설치 (처음 한 번)** — Ubuntu 24.04는 시스템 파이썬에 `pip install`을 막아 둡니다(`externally-managed-environment` 오류). 둘 중 하나로 설치하세요.
```bash
# 방법 1) apt로 (가장 간단, rclpy와 같은 파이썬을 씀)
sudo apt install python3-fastapi python3-uvicorn python3-websockets
# 방법 2) 가상환경 (ROS 패키지도 보이게 --system-site-packages)
cd hmi && python3 -m venv .venv --system-site-packages && source .venv/bin/activate && pip install -r requirements.txt
```
- 두 방법 모두 **pydantic 1.10**(apt `python3-pydantic`)이 쓰일 수 있습니다. `server.py`는 pydantic 1과 2 둘 다에서 동작합니다(`_dump()`, pydantic 1.10.14 + fastapi 0.101과 pydantic 2에서 확인).
- `websockets`는 apt 버전(10.4)으로 동작합니다(`requirements.txt`는 `>=10`).

- 서버는 `127.0.0.1`(이 PC)에서만 열립니다. **API에 인증이 없으므로 `--host 0.0.0.0`으로 외부에 열지 마세요**(같은 와이파이의 누구나 기록 삭제·잠금 해제 가능).
- (나중에 PC를 나누게 되면) 브라우저는 `server.py`만 보면 되므로 화면 설정은 그대로이고, `server.py`를 띄운 PC와 로봇 PC의 `ROS_DOMAIN_ID`를 같게 맞추세요(12/18 게이트웨이).

### B. 로봇 없이 ROS2까지 확인 — `tools/fake_robot.py` (자세한 건 [TESTING.md](TESTING.md))
A의 2번 대신 실행합니다(`source /opt/ros/jazzy/setup.bash`, `export ROS_DOMAIN_ID=70` 먼저). 글자를 받으면 1.5초마다 진행률, 마지막에 완료를 보냅니다.
```bash
python3 tools/fake_robot.py                                 # 글자당 1.5초
python3 tools/fake_robot.py --ros-args -p char_sec:=0.5      # 빠르게
```
터미널에 입력 후 Enter: `p` 붓펜 낙하 · `e` 로봇 오류 · `f` 쓰기 실패 · `s` 무응답(타임아웃을 켰을 때 확인) · `i` 정상화 · `q` 종료
로봇 노드가 죽은 상황은 서버는 켜 둔 채 `fake_robot.py`만 Ctrl+C로 끄면 됩니다(`ROBOT_STATUS_STALE_MS` 동안 상태가 안 오면 `로봇 응답 없음` 잠금. 이 값을 `null`로 끄고 작성 타임아웃도 0이면 잠기지 않음).
토픽을 직접 보고 싶으면: `ros2 topic echo /hanseokbot/write_text`, 직접 보내려면 `ros2 topic pub --once /hanseokbot/pen_dropped std_msgs/msg/Bool "{data: true}"`.

### C. ROS2가 없는 PC(맥북 등)에서 화면만 확인 — `server.py --robot sim` (12/18)
서버 안에서 진짜 FSM 코어 + 가짜 로봇(`sim_io`)을 돌립니다(예전 `mock_rosbridge.py --fsm` 자리). 터미널 하나면 됩니다. 고장 흉내(붓펜 낙하·무응답 등)는 `curl -X POST localhost:8000/api/sim/<키>`(키는 [TESTING.md](TESTING.md) A절), 실제 ROS 토픽으로 넣으려면 B(`fake_robot.py`). `tools/mock_rosbridge.py`는 12/18 지웠습니다.
```bash
cd hmi && pip install -r requirements.txt   # 맥북 등 일반 파이썬 (Ubuntu 24.04면 위 "파이썬 패키지 설치")
python3 server.py --robot sim --char-sec 0.5
```
> ROS 없이 화면만 둘러보려면 `config.js`의 `REQUIRE_ROS: false` (연결이 없어도 잠그지 않음, 대신 전송도 안 됨). **운영 때는 반드시 `true`**.

---

## 4. 한 번 쓰기의 흐름

```
관람객 확인 ─▶ 입력 검사(완성형 한글·예외 글자·최대 18칸) ─▶ 밀린 기록 먼저 보내기 ─▶ DB 작성 기록 생성(result=writing)
  ─▶ /write_text 발행 ─▶ '작성 중' 화면 (+ 타이머, `WRITE_TIMEOUT_MS`를 켠 경우만)
  ◀─ /robot_detail 획마다    (끝낸 획까지 먹색, 상세가 없으면 /write_progress 1,2,…n 으로 글자마다)
  ◀─ /write_done true  ─▶ 붓펜 횟수 +1, 기록 result=done ─▶ '완성' 화면 ─(10초)─▶ 첫 화면
  ◀─ /write_done false ─▶ 붓펜 횟수 +1, 기록 result=failed ─▶ 잠금(작성 실패)
     (타임아웃을 켠 경우) 그 시간 동안 완료 없음 ─▶ 기록 result=timeout ─▶ 잠금(작성 시간 초과)
```
- **DB 서버가 꺼진 사이 작업이 끝나면** 기록 마무리(`result=done` 등)와 붓펜 +1을 버리지 않고 브라우저 `localStorage`의 `hanseokbot.pending` 대기열에 쌓습니다. 서버가 다시 살아나면(10초마다 확인), 화면을 새로 켤 때, 다음 작업을 시작하기 전에 순서대로 보냅니다. 한 항목이 성공하면 바로 지우므로 두 번 반영되지 않습니다. 다음 작업 전에 먼저 보내기 때문에, 끝난 작업이 '완료 신호 없이 다음 작업 시작'(실패)으로 잘못 바뀌지 않습니다.
- 화선지(미리보기·작성 중·완성)는 **A5 종이(210×148 mm)를 mm 단위 SVG로** 그립니다(`static/js/paper.js`). 여백 25 mm 안쪽(160×98 mm)에 25 mm 칸 6 × 3줄 안내선을 그리고, 글자는 로봇이 쓸 칸에 25 mm 크기로 놓습니다(글꼴 기준선 = 칸 위 + 0.88 × 칸, 로봇 획 데이터 em −880 = 칸 위). 화면 글꼴과 로봇 획은 굵기가 달라 위치는 근사치입니다.
코드 위치: `static/js/screens/writing.js` (`start` → `onProgress` → `onDone`)

---

## 5. 잠금(점검 중)과 복구

| 사유 | 무엇으로 감지 | 사유 코드 | 화면 문구 |
|---|---|---|---|
| 붓펜 낙하 | `/pen_dropped = true` | `pen_drop` | 붓펜 낙하 · Brush pen dropped |
| 통신 끊김 | 게이트웨이(`/ws/robot`) 연결 끊김 또는 게이트웨이의 로봇 쪽 연결 끊김 / 켜고 10초 안에 연결 못 함 (12/18 전: rosbridge) | `network` | 로봇 통신 끊김 |
| 작성 타임아웃 (**기본 꺼짐**, 12/15) | `WRITE_TIMEOUT_MS`(초상화 `PORTRAIT.TIMEOUT_MS`)를 켠 경우만: 그 시간 안에 `write_done` 없음 | `timeout` | 작성 시간 초과 |
| 로봇 오류 | `/robot_status = "error"` | `robot_error` | 로봇 오류. 오류 번호가 E16이면 `estop`(비상정지 버튼이 눌림), E17 `admin_stop`(관리자가 정지함), E19 `pendant_control`(펜던트로 조작 중) |
| 로봇 응답 없음 | 게이트웨이는 연결됐는데 `/robot_status`가 `ROBOT_STATUS_STALE_MS` 동안 안 옴 (첫 상태를 받은 뒤부터, `null`이면 끔) | `robot_silent` | 로봇 응답 없음 |
| 작성 실패 | `/write_done = false`인데 오류 이유를 모를 때. 로봇 노드는 오류 상태를 먼저, `write_done(false)`를 나중에 보냄 (12/17) | `write_failed` | 작성 실패 |
| 결과 미확인 | 로봇은 쉬고 있는데 끝났다는 신호를 못 받음 | `result_unknown` | 결과 미확인 |
| DB 서버 꺼짐 | `server.py` 응답 없음 (10초마다 확인) | `server` | 서버 연결 끊김 |

- 잠금은 **localStorage + DB 두 곳**에 저장 → 새로고침·브라우저 재시작에도 유지. DB가 꺼진 동안 생긴 잠금은 서버가 살아나면 DB에 올라갑니다.
- 잠금 창은 상황별 사유(오류 번호 E1~E19 구분), 직원이 할 일, 원래 기록 문구와 시각을 보여 줍니다(`lock.js` `FAULTS`·`SITUATIONS`). 잠긴 뒤 새 문제가 생기면 사유에 이어서 보입니다. 로봇이 움직이기 전에 거절하면 잠그지 않고 이유만 아래 알림으로 보입니다(`REJECTS`).
- 잠금 창에는 뒤로가기가 없습니다. **관리자 비밀번호** → 관리자 창 → 원인 해결 → **창을 닫거나 `관람객 화면 잠금 풀기`를 누르면** 해제되고 오류 기록에 해제 시각이 남습니다.
- 로봇이 쉬는 동안 **통신이 끊기거나 로봇 노드가 꺼진 잠금**(`network`, `robot_silent`)은 다시 연결되고 `robot_status = idle`이 3초 이어지면 **자동으로 풀립니다**(12/16). 쓰는 중·보내는 순간·관리자 동작 중에 끊긴 것(기록에 `동작 중 …`), 끊긴 사이 로봇 오류·낙하가 생긴 것, 나머지 사유는 직접 풀어야 합니다.
- 직접 풀 때: 게이트웨이가 연결되지 않았거나, DB 서버가 꺼져 있거나, `robot_status`가 끊겨 있으면(`ROBOT_STATUS_STALE_MS`, `null`이면 이 검사 안 함) 첫 화면으로 돌아가지 않습니다(기록이 안 남는 상태로 로봇이 쓰는 것을 막기 위해). 로봇 노드가 아직 `error`·`busy`이거나 붓펜 낙하 신호가 3초 안에 왔어도 거부하고, 웹 가림에 처음 잠긴 사유와 지금 막는 이유·할 일을 2초마다 갱신해 보여 줍니다(12/15: 전에는 풀렸다가 1초 만에 다른 사유로 다시 잠겼음).
- 관리자 창이 켜진 동안 작성이 끝났다면, 돌아갈 때 (10초 안이면) 첫 화면 대신 완성 화면을 보여 줍니다. 잠긴 사이에 끝난 것(잠금 뒤 `write_done(true)`)은 10초가 지났어도 완성 화면입니다.
- 12/19: 잠금으로 끊긴 작업은 돌아갈 때(`app.js land`) ① 로봇이 아직 그 작업을 쓰는 중(`robot_status = writing`, 끝 신호 없음)이면 작성 중 화면에 다시 붙고(이때 '쓰는 중'은 첫 화면 복귀를 막는 이유가 아님), 끝 신호가 오면 기록을 그 결과로 고칩니다. ② 아니면 첫 화면 위에 `다시 하기 / 처음으로`. `다시 하기`는 같은 주문을 새 기록으로 처음부터 다시 보냅니다(로봇은 보통 주문과 같이 CHECK → PICK부터). 창이 뜨는 것만으로는 로봇이 움직이지 않습니다.
- DB 서버가 꺼져 있으면 글자를 보내지 않습니다(작성 기록·붓펜 횟수 누락 방지) → `서버 연결 끊김` 잠금.
- 작성 중에 새로고침해도 같은 글자를 다시 보내지 않습니다. 진행 중 작업을 localStorage에 저장해 두고 이어서 완료 신호를 기다립니다. 끝나지 않은 채 남은 기록은 다음 작업을 시작할 때 `실패`로 정리됩니다.
- 게이트웨이(`/ws/robot`)가 끊기면 5초마다 자동 재연결합니다(12/18 전: rosbridge). 관리자 대시보드에는 `연결됨`, 한 번 연결됐다가 끊긴 뒤에는 다시 연결될 때까지 `끊김 · 재시도 중`, 처음부터 연결된 적이 없으면 `끊김`으로 보입니다.

---

## 6. 끝에서 끝까지 확인 체크리스트

실제 로봇(또는 fake_robot)으로 아래를 차례로 해 보세요. 결과는 PyQt `기록` 탭과 CSV에서 확인합니다.

- [ ] `server.py` 첫 실행 시 `hanseokbot.db`가 생기고 추천 문구 8개·K-스타 20명이 보인다
- [ ] 서버(`--robot ros`)를 켠 뒤 관리자 대시보드 `ROS 연결: 연결됨`, 로봇 상태 `idle`
- [ ] `내 이름`: `Michael` → `마이클`, 발음 `ma · i · keul` / 한글 `홍길동`은 발음 없이 그대로
- [ ] 확인 → `ros2 topic echo`에 글자가 1번만 찍힘 (두 번 눌러도 1번)
- [ ] 진행에 맞춰 획(노드) 또는 글자(fake_robot)가 먹색으로 채워짐 → 완성 화면 → 10초 뒤 첫 화면
- [ ] 관리자 대시보드: 붓펜 사용 +1, 오늘 작성 +1, 작성 기록 `완료`
- [ ] `원하는 글자`에서 추천 문구(예: 행복) → 작성 중·완성 화면에 속담+영어와 출처 줄(`— 한국 속담`, 가족은 `— 사자성어`) / 직접 입력은 속담 없음
- [ ] `K-스타` 탭 3개와 그룹별 버튼, 미리보기 아래 `Jung Kook · BTS`
- [ ] 쓰는 중 붓펜 낙하(`p`) → 즉시 잠금, 작성 기록 `실패`, 오류 기록 `붓펜 낙하`
- [ ] 잠금 상태에서 새로고침 → 그대로 잠금 / 틀린 비밀번호 → 잠금 유지
- [ ] 쓰는 중 새로고침 → 같은 글자가 두 번 가지 않고, 작성 중 화면에서 이어서 완성됨
- [ ] `server.py`를 끈 채 관리자 창을 닫음 → 첫 화면으로 돌아가지 않고 '서버가 응답하지 않아요'
- [ ] 관리자 창 닫기 → 해제, `화면 잠금` 기록에 해제 시각
- [ ] 서버(게이트웨이) 끄기 → 잠금(통신 끊김, 12/18 뒤 문구 다시 확인 필요). 쉬던 중이면 다시 켜고 `대기` 3초 뒤 자동 해제
- [ ] 로봇 `error`(`e`) / 쓰기 실패(`f`) / 무응답(`s`, `WRITE_TIMEOUT_MS`를 잠깐 켜서) 각각 잠금
- [ ] 서버는 켠 채 로봇 노드(fake_robot)만 끄기 → `ROBOT_STATUS_STALE_MS` 안에 `로봇 응답 없음` 잠금 / 켜져 있는 동안(쓰는 중 포함)은 잠기지 않음
- [ ] `server.py` 끄기 → 10초 안에 잠금(서버 연결 끊김) → 켜면 오류 기록에 남음
- [ ] 쓰는 중 `server.py` 끄기 → 로봇이 다 쓴 뒤 서버 켜기 → 작성 기록 `완료`, 붓펜 +1 (다음 작성 뒤에도 `실패`로 안 바뀜)
- [ ] PyQt `콘텐츠`에서 문구·K-스타 추가·수정·삭제 → 사용자 화면에 반영 (apt 설치 = pydantic 1에서도)
- [ ] `원하는 글자`에 `가`를 18자 넘게 입력 → 18칸(띄어쓰기 포함)에서 더 안 들어감 / 18칸 작성 → 작성 중·완성 화면에 3줄 가운데 정렬로 다 보임 / 이름 19칸 → '띄어쓰기 포함 최대 18칸' 안내
- [ ] 예외 글자에 `복` 추가 → `행복` 입력 시 '아직 쓸 수 없는 글자예요: 복', 확인 버튼 비활성
- [ ] 목록에 없는 글자: `원하는 글자`에 `꿀`, `내 이름`에 `펭수`·`Felix`(→ 펠릭스) → 그 글자만 빨간색, '아직 쓸 수 없는 글자예요 · Not available yet', 확인 버튼 비활성
- [ ] 붓펜 X를 정한 뒤: 80%에서 `교체 준비`, X에서 `붓펜을 교체하세요`, 톱니바퀴 옆 점 색 변화, `리셋` 두 번 클릭 → 0
- [ ] CSV 다운로드에 작성·오류 기록 둘 다 있음 (엑셀에서 한글 정상)
- [ ] 1366×768, 1920×1080, F11 전체 화면에서 스크롤 없이 비율 유지 (띄어쓰기 없는 긴 글자도 화선지가 화면 밖으로 안 나감)
- [ ] 화선지가 A5 가로 비율(210:148)

### 이번 PR에서 실제로 확인한 것 / 못 한 것
- ✅ `server.py` + `tools/mock_rosbridge.py`로 위 목록 중 ROS 실물 없이 가능한 항목 전부(정상 흐름, 붓펜 낙하, 타임아웃, 로봇 오류, 통신 끊김·재연결, DB 서버 꺼짐·복구 후 기록, 새로고침 후 잠금 유지, 쓰는 중 새로고침 시 재전송 없음, DB 꺼진 채 복귀·전송 차단, 타임아웃 뒤 늦은 완료의 붓펜 횟수, 예외 글자, 문구 관리, CSV, 1366/1920 화면) — 헤드리스 Chrome 자동 테스트 (12/18 전, 지금은 `server.py --robot sim`)
- ✅ (QA, 2026-12-11) 진짜 rosbridge + `fake_robot.py` (Ubuntu 24.04, Jazzy, `ROS_DOMAIN_ID=70`)로 위 체크리스트를 돌렸고, 나온 문제(pydantic 1에서 문구 관리 500, DB 꺼진 사이 끝난 작업 기록 누락, 긴 글자 레이아웃, 로봇 노드 죽음 감지, 서버 입력 검증)는 이후 커밋에서 고쳤습니다.
- ✅ 위 수정은 `server.py`(pydantic 1.10.14 + fastapi 0.101 / pydantic 2) + `tools/mock_rosbridge.py` 헤드리스 Chrome 테스트로 다시 확인했습니다 (12/18 전, 지금은 `server.py --robot sim`).
- ⏳ **실제 로봇(M0609) + hanseokbot_node**: 가상 모드 통합 완료, 실기 시험 중(12/15). 글씨는 잘 쓰고, 관리자 페이지 쪽 문제가 남음(세부 정리 전). 작성 타임아웃은 12/15부터 꺼서 긴 문구의 작성 시간 제한은 없음.

---

## 7. 문제 해결

| 증상 | 원인 / 해결 |
|---|---|
| 켜자마자 `로봇 통신 끊김` 잠금 | 서버가 `--robot off`이거나, ROS를 source하지 않은 터미널에서 띄워 게이트웨이가 rclpy를 못 씀(12/18). `curl localhost:8000/api/health`의 `robot_link`, 서버 로그, 브라우저 F12 콘솔의 `[ros]` 로그 확인 |
| 화면은 연결됨인데 글자가 안 감 | ① `ROS_DOMAIN_ID`가 서버 터미널과 로봇 노드 터미널에서 다름(둘 다 `70`인지 `echo $ROS_DOMAIN_ID`) ② 토픽명 불일치. `ros2 topic list`에 `/hanseokbot/write_text`가 있는지, 이름이 `ros2_ws/tools/hmi_topics.py`와 같은지 |
| 진행률이 안 채워짐 | `/write_progress`를 Int32로, **공백 제외 1부터** 보내는지. `ros2 topic echo /hanseokbot/write_progress` |
| 다 썼는데 완성 화면이 안 나옴 | `/write_done`에 `true`를 보냈는지 (진행률만으로는 넘어가지 않음) |
| 관리자 `정지`가 바로 `실패` + `No module named 'dsr_msgs2'` | 서버(관리자 앱)를 **ws_dsr를 source하지 않은 터미널**에서 띄움. `source ~/ws_cobot_pjt/ws_dsr/install/setup.bash` 후 다시 실행 (12/14 QA 때는 rosbridge 터미널에서 같은 문제) |
| 관리자 `정지`가 `Service /dsr01/dsr_controller2/motion/move_stop does not exist` | 두산 드라이버(bringup)가 안 떠 있거나 이름공간이 다름. `ros2 service list \| grep move_stop`으로 실제 이름 확인 후 `admin_qt/config.py` `STOP_SERVICE` 수정 |
| `작성 시간 초과` 잠김 | `WRITE_TIMEOUT_MS`를 켠 경우만. `write_done`이 안 옴. 긴 문구라 부족하면 값을 늘리거나 0(끔) |
| (응답 없음 잠금을 켠 뒤) 몇 초 만에 `로봇 응답 없음` 잠금 | 로봇 노드가 `robot_status`를 1초마다 보내지 않음. 노드에 1초 타이머를 넣거나(§2 예시의 `heartbeat`), `ROBOT_STATUS_STALE_MS`를 다시 `null`로. `ros2 topic hz /hanseokbot/robot_status`로 주기 확인 |
| 문구 관리 저장 시 `저장 실패: 500` + 서버 로그 `has no attribute 'model_dump'` | 이 수정 전 코드. 최신 `server.py`는 pydantic 1/2 둘 다 지원 |
| 문구 관리 저장 시 `… 완성된 한글과 띄어쓰기만` (400) | 서버도 한글 검사를 함. 문구·K-스타 한글 이름·예외 글자는 완성형 한글과 띄어쓰기만 |
| 서버가 꺼졌다 켜진 뒤 기록이 늦게 바뀜 | 정상. 꺼진 동안의 기록은 브라우저 대기열(`hanseokbot.pending`)에 있다가 서버가 살아난 걸 확인하면(최대 10초) 올라감. 브라우저 콘솔 `localStorage.getItem('hanseokbot.pending')`로 확인 |
| 궁서체가 아니라 명조로 보임 | `hmi/fonts/ChosunGs.TTF` 없음 (서버 시작 시 경고). 파일 이름 대소문자 확인 |
| 첫 화면 한자(名字星畵)가 붓글씨가 아님 | 인터넷이 없어 Google Fonts를 못 받음. 기능에는 영향 없음 |
| (12/18 전) roslib을 못 불러옴 | 12/18부터 화면이 roslib을 쓰지 않으므로 해당 없음 |
| 관리자 창을 닫아도 첫 화면으로 안 돌아감 | 게이트웨이 미연결, DB 서버(server.py) 꺼짐, (응답 없음 잠금을 켠 경우) `robot_status`가 안 옴, 또는 로봇이 쓰거나 움직이는 중·오류. 화면에 나온 이유 확인 |
| 확인을 눌러도 '로봇이 아직 이전 글자를 쓰고 있어요' | 로봇이 `robot_status = writing`을 보내는 중. 작업이 끝나면 `idle`로 바꿔 보내는지 확인 |
| `error: externally-managed-environment` | Ubuntu 24.04(Jazzy)에서 시스템 `pip install`이 막힌 것. §3 "파이썬 패키지 설치"의 apt 또는 가상환경 방법 사용 |
| 관리자 비밀번호가 맞는데 안 열림 | 대부분 한글 입력 상태. 칸 아래에 "한/영 키를 눌러 주세요"가 뜸. 두벌식으로 친 `ㅁ으ㅑㅜ`는 자동으로 `admin`으로 인식하지만 영문으로 바꿔 입력하는 게 확실함 |
| `Address already in use` | 서버가 이미 켜져 있음. `python3 server.py --port 8080` 또는 기존 프로세스 종료 |
| DB를 처음 상태로 | 서버를 끄고 `hmi/hanseokbot.db*` 삭제 → 다시 실행하면 `seed_data.json`으로 새로 만듦 (기록도 지워짐, 먼저 CSV 받기) |
| 잠금이 안 풀림(비상) | 관리자 창을 못 열면: 브라우저 콘솔에서 `localStorage.removeItem('hanseokbot.lock')` + `curl -X POST localhost:8000/api/lock/release` |

---

## 8. 참고: 파일 지도와 REST API

**무엇을 고치려면 어디를**
| 하고 싶은 것 | 파일 |
|---|---|
| 주소·상수 | `static/js/config.js` (통신 이름은 `ros2_ws/tools/hmi_topics.py`) |
| 게이트웨이 연결·재연결·받기 | `static/js/ros.js` (브라우저 쪽), `ros_gateway.py` (서버 쪽, 12/18) |
| 쓰기 흐름(전송·진행률·완료·타임아웃·나중에 보내기 대기열) | `static/js/screens/writing.js` |
| 화선지 A5 미리보기 (칸·줄·글자 위치) | `static/js/paper.js` (`ui.js` `setPaper`가 부름) |
| 관리자 로봇 조작 | PyQt 앱 `admin_qt/` (토픽·서비스 `admin_qt/config.py`), 켜기·끄기 `admin_qt_launcher.py` + `server.py` `/api/admin-qt` |
| 잠금 사유·비밀번호 창 | `static/js/lock.js` |
| 시작·화면 전환·잠금 조건 연결(로봇 응답 없음 포함) | `static/js/app.js` |
| 영→한 변환 규칙 / 로마자 / 입력 검사 | `static/js/hangul.js` |
| 영어 이름 예외 사전 (Stephen → 스티븐) | `static/js/name_dict.js` |
| 초기 문구·K-스타 데이터 | `seed_data.json` (DB가 비어 있을 때만 들어감) |
| DB 테이블·쿼리 / API | `db.py` / `server.py` |
| 붓 초상화: 사진 → 획 변환·배치 / 세션·QR·휴대폰 페이지 / 화면 | `portrait.py` / `portrait_api.py` / `static/js/screens/portrait.js` |

**REST API** (`http://localhost:8000/api/docs`에서 직접 눌러 볼 수 있음)
| 메서드 | 경로 | 용도 |
|---|---|---|
| GET | `/api/health` | 서버 살아 있는지 |
| GET/POST, PUT/DELETE | `/api/phrases`, `/api/phrases/{id}` | 추천 문구 (`text`는 한글+띄어쓰기만, `kind`: 속담/사자성어) |
| GET/POST, PUT/DELETE | `/api/stars`, `/api/stars/{id}` | K-스타 이름 (`tab`: idol/character/drama, `name_ko`는 한글+띄어쓰기만) |
| GET/POST, DELETE | `/api/exceptions`, `/api/exceptions/{id}` | 예외 글자 (한글 한 글자) |
| GET, POST | `/api/pen-count`, `/api/pen-count/increment`, `/api/pen-count/reset` | 붓펜 횟수 |
| GET/POST, PUT | `/api/logs?kind=write\|error`, `/api/logs/{id}` | 작성 기록 생성(`mode`: name/word/star/portrait, `text`: 한글)·결과, 기록 조회 |
| GET, POST, PUT, DELETE | `/api/portrait/status`, `/api/portrait/layout?name=`, `/api/portrait/sessions`, `/api/portrait/sessions/{token}`, `…/{token}/photo`, `…/{token}/name`, `…/{token}/scope` | 붓 초상화: 준비 여부, 배치, 세션(QR) 만들기·상태·닫기, 웹캠 사진 변환, 글 바꾸기(그림이 이미 있으면 배치만 다시), 그리는 범위 `scope` = `face`·`shoulder`·`collar`·`picture`(캐릭터·그림) |
| GET, POST | `:8001/p/{key}` (LAN, `portrait_api.upload_app`) | 휴대폰 사진 올리기 페이지 (경로 둘뿐, 주소 고정. 사진은 지금 열린 세션으로, 기다리는 중이 아니면 409) |
| GET | `/api/text-preview?text=` | 글씨 작성 중 화면용 글자별·획별 먹 `{"chars": [[stroke…]…]}`(종이 mm, 로봇과 같은 계획 `path_planner.Writer.text_preview`). 못 만들면 503 → 화면은 글꼴로 (#48) |
| GET | `/api/logs.csv` | 작성+오류 기록 CSV |
| GET | `/api/stats` | 오늘 작성 건수·붓펜 횟수 |
| GET/POST | `/api/lock`, `/api/lock/release` | 잠금 상태·걸기·해제 |
| GET/POST | `/api/translate` | 영→한 오프라인 번역(`translator.py`). GET = 모델 준비 여부, POST `{text, names:{"Tom":"톰"}}` → `{ko, raw, names_kept}`. 모델 없으면 503 |

---

## 9. 바뀐 내용 기록 (통합 담당이 알아야 할 것만)

| 언제 | 바뀐 것 | 통합에 미치는 영향 |
|---|---|---|
| QA 반영 (2026-12-11) | 최대 글자 수 `MAX_CHARS = 20` 확정 (공백 제외) | 로봇은 20글자 넘는 문자열을 받지 않음. 원하는 글자 입력창은 20자에서 멈추고, 이름·K-스타는 21자부터 확인 버튼이 막힘 |
| QA 반영 | 로봇 응답 없음 잠금(`ROBOT_STATUS_STALE_MS`, 사유 `robot_silent`) 추가, **기본 꺼짐(`null`)** (사용자 결정) | 없음. 로봇 노드가 `robot_status`를 1초마다 보내면 나중에 켤 수 있음 (§1 #10) |
| QA 반영 | DB 서버가 꺼진 사이 끝난 작업의 기록·붓펜 +1을 `localStorage` 대기열(`hanseokbot.pending`)에 쌓았다가 다시 보냄 | 없음. 서버가 잠깐 꺼져도 기록이 사라지지 않음 |
| QA 반영 | `server.py` pydantic 1/2 겸용, 한글·`mode` 서버 검증(어기면 400) | apt 설치(pydantic 1.10)로 바로 실행 가능. API를 직접 쓰는 도구가 있다면 한글만 보내야 함 |
| QA 반영 | 화선지 1~3줄 자동 줄바꿈, 입력 화면 레이아웃 고정 | 없음 |
| A5 반영 | 종이를 A5 가로로 정함 → 모든 화선지를 210:148 비율로, 문구 관리 표의 짧은 글자는 가로 한 줄·긴 속담만 단어 단위 줄바꿈·수정/삭제 버튼은 오른쪽 고정, 로봇 없이 테스트하는 법 `TESTING.md` 추가 | 로봇 쪽 글자 배치도 A5 가로(210×148mm) 기준으로 맞추기 |
| QA 반영 | 관리자 대시보드 `끊김 · 재시도 중` 표시, 관리자 중 완료 시 복귀하면 완성 화면 | 없음 |
| QA 반영 | `requirements.txt` `websockets>=10`, `tools/mock_rosbridge.py`에 `robot_status` 1초 발행과 `h` 명령 | 없음 |
| 속담 정리 | 추천 문구에 `kind`(속담/사자성어) 칸, 건강 = 밥이 보약이다 | 없음 (기존 DB는 서버를 켤 때 자동 갱신) |
| 글자 25 mm·A5 미리보기 (2026-12-14) | 최대 글자를 `MAX_CHARS 20(공백 제외)` → **종이 칸 수 18칸(띄어쓰기 포함)**으로. `MAX_CHARS`는 더 줄일 때만(`null`). 화선지를 A5 mm SVG(`paper.js`)로 다시 그림, `static/layout.json`이 있으면 그 값 사용 | 로봇 `robot.yaml` `writing.cell_mm`·`paper`와 `config.js` `PAPER`가 같아야 함 (main의 `export_layout.py` → `layout.json`이 있으면 자동) |
| QA 반영 (2026-12-14) | P1 관리자 동작 중 `사용자 모드 복귀`·관람객 전송 막음, 로봇 상태 `busy` 추가 · P2 rosbridge는 ws_dsr source 후 실행 · 예외 글자 미리보기 빨간색 | 로봇 노드: 관리자 동작 중 `busy` 발행, 그동안 `write_text` 거절 (§2-1 약속 1-1) |
| 막을 글자 (2026-12-14) | main의 `available_chars.json`(672자)을 가져오고, 검사기 오류 글자를 `blocked_chars.json`으로 막음(v12 14자 → v13 1자, 채택안 바뀔 때 다시 만듦). 검토 글자는 막지 않고 파일에만 | 로봇 노드도 없는 글자·오류 글자는 `write_done(false)`로 거절 권장. 채택안 교체 때 두 스크립트 실행 |
| 관리자 앱 (2026-12-14) | PyQt 데스크톱 앱 `admin_qt/`는 쓰지 않기로 하고 지움(그때 코드는 커밋 `01e5f09`, 보관 브랜치는 12/15 정리). 앱에만 있던 기능(명령 받는 노드 수·정지 서비스 표시, 노드 없으면 버튼 막기, Esc 정지, 정지 실패 경고, 기록 파일)을 웹 `로봇 조작`으로 옮김 | rosbridge에 rosapi가 있어야 노드·서비스 표시가 됨(기본 launch에 포함) |
| PyQt 앱 복귀 (2026-12-14) | 과제 요구사항이라 `admin_qt/`를 보관 브랜치에서 되살림. 웹 관리자 페이지에 들어가면 `server.py`가 켜고, 나가기·탭 닫기(sendBeacon)·ping 15초 끊김·서버 종료 때 끔(`admin_qt_launcher.py`). 정지 서비스 이름은 `/dsr01/dsr_controller2/motion/move_stop`로 맞춤. 웹 로봇 조작 기능은 그대로 둠 | ros 모드는 server.py를 ROS·ws_dsr를 source한 터미널에서 띄워야 함. 실제 로봇에서 PyQt 정지 확인 필요 |
| 웹 로봇 조작 제거 (2026-12-15) | PyQt 앱과 겹치는 웹 관리자 `로봇 조작` 페이지(정지·명령 버튼·노드/서비스 확인·A5 미리보기·명령 기록 `/api/robot-log`)를 뺌. 대시보드에 PyQt 창 상태와 `창 다시 열기`만 둠. 웹은 `robot_status`의 `busy`만 보고 관람객 전송·복귀를 막음 | 로봇 조작은 PyQt 창에서만. `--admin-qt off`면 로봇 조작 수단이 없음 |
| 웹 관리자 입구 화면 제거 (2026-12-17) | PC 한 대로 쓰는데 같은 화면에 페이지가 하나 더 떠서 뺌. 비밀번호 → 바로 관리자 창, 웹은 첫 화면 위 작은 가림만(주문 차단·막는 이유·창 다시 열기). 새로고침해도 관리자 창을 닫지 않음(탭을 닫으면 15초 뒤 꺼짐) | 관리는 PyQt 창에서만 |
| 관리자 창을 켠 채 주문 허용 (2026-12-17) | 문제가 없으면 관리자 창이 켜져 있어도 주문을 받음. 주문과 관리자 동작이 겹치면 로봇 노드가 하나만 받음. 노드를 거치지 않는 작업면 보정은 `POST /api/admin-qt/hold?on=true`로 그동안 새 주문을 409로 거절 | 없음 |
| 웹 관리자 → 입구 화면 (2026-12-15) | PyQt 관리자 통합에 맞춰 웹 관리자의 대시보드·작업 기록·문구 관리(`manage.js`)를 뺌. 웹은 입구 화면 하나: PyQt 창 상태 + `창 다시 열기`, ROS 연결·로봇 상태, 잠금 안내, `사용자 모드 복귀`. 서버 API(`/api/stats`·`/api/logs`·`/api/phrases` 등)는 PyQt가 그대로 씀 | 관리는 PyQt 창에서만. `--admin-qt off`면 통계·문구 편집 수단도 없음(서버 API·DB 직접) |
| 로봇 조작 (2026-12-14) | 관리자 `로봇 조작` 페이지: `/hanseokbot/admin_cmd`·`/hanseokbot/admin_result` 토픽, 정지 버튼 = `/dsr01/dsr_controller2/motion/move_stop` 서비스 직접 호출 | 로봇 노드가 §2-1 명령을 구현해야 버튼이 동작. 정지 서비스 이름·필드는 확인 필요 |
| 2026-12-15 | **붓 초상화** 메뉴 추가: `/hanseokbot/draw_portrait`(JSON) 발행, 진행률·완료는 글씨 토픽 재사용 (§2-2) | 로봇 노드가 초상화 토픽을 구독하고 `ros2_ws/tools/draw_portrait.py plan()/run()`을 부름. 없으면 화면은 20분 뒤 타임아웃 잠금 (이후 노드가 받음, 타임아웃은 12/15 끔) |
| 2026-12-15 | **여백 20 → 25 mm** (`config.js PAPER.MARGIN_MM`, `layout.json`, `robot.yaml paper.margin_mm`, `paper_layout.py` 기본값). 칸 수는 그대로 6 × 3 = 18 | 로봇은 `calibrate.py anchor`(25 mm 안쪽 기준점) → `workspace`를 다시 해야 `workspace.json` 여백이 25가 됨. 그 전까지 `write_text.py`는 예전 20 mm로 배치해 화면 미리보기와 위치가 다름. 쓰기 영역이 160 mm라 `하늘과 바람과`(6.5칸) 같은 줄은 이제 둘로 나뉨 |
| 영→한 번역 (2026-12-15) | `원하는 글자`에 영어로 쓰면 아래 '한국어 (수정 가능)' 칸에 오프라인 번역(Argos 영→한, `translator.py`, `/api/translate`). 이름 단어는 소리대로(Tom → 톰). 화면 공용 함수 `js/translate.js` | 로봇에는 늘 한국어 칸의 한글만 감. 부스 PC에 한 번 `bash tools/setup_translate.sh`(인터넷 필요). 안 하면 번역만 꺼지고 한국어 칸에 직접 입력 |
| PR #20 통합 (2026-12-14~15) | 토픽 이름 `/hanseokbot/` 아래로 확정(웹·PyQt·가짜 로봇 같이), 거절 토픽 `write_rejected`, 로봇 응답 없음 잠금 `ROBOT_STATUS_STALE_MS` `5000`(첫 상태 뒤부터), launch의 rosbridge·rosapi 직접 실행 | 로봇 노드가 죽으면 5초 안에 `로봇 응답 없음` 잠금. 노드는 1초 발행을 지켜야 함 |
