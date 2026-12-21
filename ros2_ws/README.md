# ros2_ws — 로봇 실행 (ROS 2)

M0609·RG2를 움직이는 ROS 2 워크스페이스입니다. 패키지는 `src/` 아래에 만듭니다.
맡을 일: 글자 데이터 제공, 궤적 계획(배치·mm 변환·깊이·작업면 보정), 작업 진행·재개·예외 처리,
그리퍼·안전 감시, 실행 설정(launch). 화면 통신은 12/18부터 `hmi/server.py` 안 게이트웨이(rosbridge 없음).

빌드 산출물(build/ install/ log/)은 커밋하지 않습니다.

```
config/robot.yaml        로봇 공통 설정: TCP(GripperDA_v1 하나)·툴 이름, 쓰는 자세(orientation)·기울여 잡기(tilt_grip), 속도, 종이 크기, 0점 찾기 설정
config/workspace.json    작업 영역 보정값 (calibrate.py가 씀, 손으로 고치지 않음)
config/options.json      글씨·초상화 옵션 (text_join·portrait_*·force_limit 등, 관리자 앱에서 고침, tools/options_lib.py가 읽고 검사)
config/history/          이전 보정값·옵션 (자동 보관)
tools/calibrate.py       작업 영역 보정 스크립트
tools/workspace_lib.py   종이 좌표 ↔ 로봇 좌표, 작업면 높이, 누름 깊이 계산 (ROS 노드도 이것을 쓴다)
tools/dsr_robot.py       DSR_ROBOT2 래퍼 (교육 예제 rokey/move.py와 같은 방식, 예제는 교육 자료·저장소 밖)
tools/gripper.py         RG2 open / close(디지털 출력 → 펜던트 그리퍼 프로그램 50·5 mm), mm(OnRobot 드라이버), width. 소유권 이전 없이 PC에서
tools/pen_station.py     붓펜 거치대에서 집기·꽂기 (pick / place / up / home). 늘 기울여 깊게 잡기 (robot.yaml tilt_grip)
tools/export_layout.py   글자 크기(robot.yaml writing.cell_mm) → HMI 최대 칸 수 hmi/static/layout.json (25 mm = 6 × 3 = 18칸)
tools/write_text_tilt.py  시험용: 쓰기 영역에 글자 쓰기 (기울여 잡은 붓펜, --end hold/needle/off, 서예식 역입 --reverse-mm, 기본 가운데 정렬·어절 줄바꿈, --align top_left 예전 왼쪽 위 방식(--row/--col), --cell-mm 크기, --hover-mm 허공 시험, --plan 미리 보기, --resample 1 점 재분할, 속도 기록 → logs/)
tools/draw_portrait.py   HMI 붓 초상화 작업(hmi/portraits/*.json) 그리기: 초상화 획(굵기 → 측정표 깊이) + 오른쪽 세로 글(write_text 획 처리), --plan, --hover-mm. plan()/run()은 ROS 노드가 부를 함수
tools/write_text.py      예전 이름: write_text_tilt.py를 그대로 부름
tools/driver_guard.py    두산 드라이버를 맡아 남은 것 검사 → 켜기 → 로봇 노드 뒤에 끄기. --clean = scripts/stop_hanseokbot.sh
tools/driver_probe.py    드라이버가 실제로 답하는지 확인 (로봇 노드를 켜기 전)
tools/event_log.py       사건 기록 (hmi/logs/robot_events.jsonl, 관리자 창 기록·진단)
driver_patch/            두산 드라이버 제어권 패치 (scripts/build_driver_patch.sh로 빌드, 선택)
tools/paper_layout.py    A5 글자 배치 계산 (문구 → 글자별 칸 좌표 mm, 가운데 정렬). 설명: docs/2026-12-14/PAPER_LAYOUT.md
tools/compare_log.py     속도 기록(실제 손끝) ↔ 명령 경로 비교: 명령보다 깊이 눌린 양, 닿을 때 하강 속도, xy 이탈, 획별 깊이 프로필 (로봇 없이)
tools/score_photo.py     사진 ↔ 조선궁서체 채점(오프라인, 로봇은 카메라 안 씀): 기준 표식(--marks)이나 기준점으로 종이를 펴고 글자마다 위치 어긋남·IoU·넘친 먹·빠진 먹·굵기 비(먹/폰트) + overlay.png
tools/fsm_core.py        로봇 노드의 두뇌: 주문 처리 상태 기계 (FSM_DESIGN, 순수 파이썬)
tools/hanseokbot_node.py 로봇 노드 (hmi/server.py 게이트웨이의 토픽·관리자 서비스·작업 Action ↔ FSM). robot:=sim 가짜 동작 / robot:=real 실제 로봇
tools/hmi_topics.py      화면 ↔ 노드 토픽 이름 (/hanseokbot/…, 정지 서비스 이름)
tools/ros_api.py         관리자 서비스 /hanseokbot/admin · Action /hanseokbot/write_job · RobotStatus 상태 (interfaces 있을 때만)
tools/sim_io.py          가짜 로봇 동작 (시간만 흐름)
tools/options_lib.py     options.json 읽기·검사·저장 (저장 때 history에 남김)
tools/pen_state.py       붓펜을 쥐고 있는지 판단 (E2 펜 없음·E14 재시작)
tools/force_log.py       쓰는 중 힘 기록 (E5 과도한 누름)
tools/join_path.py       여러 획을 멈추지 않고 잇는 공중 길 (options.json text_join)
tools/time_model.py      쓰는 시간 어림 (로봇 없이)
tools/place_trials.py    꽂기 시험 결과 요약 (place --trial)
tools/tests/             pytest (로봇 없이)
tools/path_planner.py    경로 계산 Writer (글자 데이터 + 보정값 + 측정표 → 획 3D 경로, 화면 미리보기·획 시간). 로봇 없이 시험
tools/real_io.py         실제 로봇 동작 RealIO (fsm_core.RobotIO 구현: 집기·쓰기·꽂기, dsr_robot·pen_station 재사용)
tools/robot_watch.py     감시 일꾼 Watcher (그리퍼 폭·드라이버 끊김·제어권 토픽 → 깃발)
tools/robot_io.py        예전 이름: 위 세 파일을 묶어 그대로 내보냄 (2026-12-18 나눔, write_text_tilt·time_model·hmi/portrait.py·시험이 아직 이 이름으로 가져옴)
launch/bringup_all.launch.py  드라이버·HMI 서버(게이트웨이 포함)·노드(·키오스크)를 한 번에 (입구: ../scripts/run_hanseokbot.sh)
```

## ROS 2 패키지 (2026-12-18)

`ros2_ws/src/`에 패키지 두 개. 코드 본체는 아직 `tools/`에 있고, 패키지는 `ros2 run`·`ros2 launch` 입구다(예전 `python3 ros2_ws/tools/…` 명령도 그대로 됨).

| 패키지 | 종류 | 내용 |
|---|---|---|
| `hanseokbot` | ament_python | 실행 파일 `hanseokbot_node`·`calibrate`·`write_text`·`pen_station`·`gripper`, `launch/hanseokbot.launch.py`(= `launch/bringup_all.launch.py` 포함) |
| `hanseokbot_interfaces` | ament_cmake | `msg/RobotStatus`, `srv/AdminCommand`, `action/WriteJob` |

```bash
cd ros2_ws && colcon build --symlink-install     # symlink 설치라야 config/·tools/를 원본 자리에서 찾음
source install/setup.bash
ros2 run hanseokbot hanseokbot_node --ros-args -p robot:=sim
ros2 launch hanseokbot hanseokbot.launch.py mode:=fake domain:=99
```
symlink 없이 설치했으면 `HANSEOKBOT_ROOT=<저장소 루트>`를 준다. `build/ install/ log/`는 git에서 뺌.

**통신 (12/18, `tools/ros_api.py`)** — 토픽은 그대로 두고 관리자용 정석 통신을 더했다. 빌드·source를 안 했으면 이 셋 없이 토픽만으로 돈다.

| 이름 | 종류 | 쓰는 곳 | 내용 |
|---|---|---|---|
| `/hanseokbot/admin` | 서비스 `AdminCommand` | 관리자 창(PyQt, 없으면 `admin_cmd` 토픽) | 짧은 명령 → `ok`·`message`. 기다리는 한도는 명령별(`ADMIN_TIMEOUT_BY_CMD`) |
| `/hanseokbot/write_job` | Action `WriteJob` | 웹 서버 게이트웨이(`hmi/ros_gateway.py`, 화면 작업)·시험 도구. 없으면 게이트웨이가 토픽으로 | 글씨·초상화 한 작업. 진행은 바뀔 때만, 취소 = 관리자 정지(E17) |
| `/hanseokbot/status` | 토픽 `RobotStatus` | 누구나 | 바뀔 때만 발행 + 마지막 값 유지(TRANSIENT_LOCAL). 1초 살아 있음은 `robot_status` 그대로 |

실행기는 `MultiThreadedExecutor`(스레드 6개 고정, 긴 관리자 명령은 한 번에 하나): 서비스·Action 콜백(ReentrantCallbackGroup)이 결과를 기다리는 동안에도 1초 상태 발행이 돈다. 로봇은 여전히 FSM 스레드 하나만 움직인다.
```bash
ros2 service call /hanseokbot/admin hanseokbot_interfaces/srv/AdminCommand "{cmd: home}"
ros2 action send_goal --feedback /hanseokbot/write_job hanseokbot_interfaces/action/WriteJob "{kind: text, text: '가나'}"
```

## 붓 초상화 CLI 중단 및 재개

- 실기 연결 때 `config/robot.yaml`의 `robot.tool`과 제어기 등록명이 일치해야 한다. 이미 선택돼 있으면 설정을 유지하고, 선택 실패나 조회 불일치가 발생하면 이동 전에 중단한다. TCP 이름은 `robot.tcp`에서 별도로 관리한다.
- 초상화 CLI의 `--extra-depth-mm`은 그 실행에서 그림 획에만 깊이를 더한다. 시작 경사와 깊이 한계, 과압 감시를 유지한다. 기본은 한계를 넘으면 거절하며 `--cap-extra`를 함께 주면 추가분만 한계까지 제한한다. 보정값은 바꾸지 않는다. 중단 기록에는 추가 깊이도 저장하며 재개할 때 명시한 값이 기록보다 우선한다. `--plan`으로 경로를 미리 확인할 수 있다.
- 초상화 CLI에서 그리기 중 예외를 처리하면 `logs/portrait-*.json`에 완료한 획·이름 글자 수와 경로 해시를 남긴다. 강제 종료나 정지 호출 무응답 때는 기록이 없을 수 있다. 같은 원본으로 `python3 tools/draw_portrait.py 원본.json --resume 기록.json --plan`을 실행해 남은 경로를 확인한다. 경로 좌표나 진행 단위가 달라지면 거절한다. 재개 시 미완료 획이나 이름 글자는 처음부터 다시 그려 일부가 겹칠 수 있다. 원인을 해소하고 펜을 종이에서 뗀 상태로 정상 복귀한 뒤에만 `--plan`을 빼고 실행한다.
- `--lift-on-press`는 실기 미검증 옵션으로 기본은 꺼져 있다. 그리기 중 과압(E5)이 발생하면 정지 성공과 대기 상태, 그리퍼 폭, 쓰기 영역과 위치 안정성을 확인한 뒤 수직 들기를 시도한다. 통신 단절, 경로 이탈, 보호정지에는 자동으로 들지 않는다. 자동 재개와 자동 반납은 하지 않는다.

## 로봇 노드 (2026-12-14)

설계 `docs/FSM_DESIGN.md`, 화면 규약 `hmi/INTEGRATION.md`. 노드 하나 안에 일꾼 셋: 받는 일꾼(토픽 → 할 일 줄, 1초마다 상태), 일하는 일꾼(FSM, 로봇을 부르는 건 여기만), 지켜보는 일꾼(그리퍼 폭·끊김 토픽 → 깃발).

```bash
# 한 번에 (권장): 환경 source·dsr_msgs2 확인 후 launch
scripts/run_hanseokbot.sh mode:=fake domain:=99      # 드라이버 없이, 실제 로봇과 분리 (가짜 동작 hanseokbot_node robot:=sim)
scripts/run_hanseokbot.sh mode:=virtual               # 가상 드라이버 + 실제 동작 코드 (힘 판정은 확인 불가)
scripts/run_hanseokbot.sh                             # 기본 = mode:=real (12/16). 붓펜을 쥐고 있으면 켜자마자 들고 홈으로 움직임. 실제 로봇 + 전체 화면 브라우저(기본, 끄려면 kiosk:=false). 사람이 비상정지 버튼 옆에 있을 때만
#   인자: host:= domain:= kiosk:= browser:= fake_robot:=true(예전 가짜) char_sec:= driver_timeout:=
#   경로: ROS_SETUP=/opt/ros/jazzy/setup.bash, WS_DSR=~/ws_cobot_pjt/ws_dsr (다르면 환경 변수로)

# 노드만 따로 (드라이버·server.py는 따로 띄운 뒤)
python3 ros2_ws/tools/hanseokbot_node.py                               # 가짜 동작, 터미널에서 p e c n g r s q
python3 ros2_ws/tools/hanseokbot_node.py --ros-args -p robot:=real     # 실제 로봇
```
- 글씨 획 멈춤 없이 잇기는 12/17부터 켜 둠(사용자 결정). `config/options.json` `text_join`(PyQt 설정 탭 「글씨 획 멈춤 없이 잇기」)으로 켜고 끄며 다음 글씨부터 적용된다. 켜면 아래 smooth_air보다 우선한다. `write_text.py --text-join`으로 실기 1회 끝까지 썼고, **사이트(노드)에서는 가상만 확인**. 자세히: `docs/2026-12-16/TROUBLESHOOTING.md` ⑥
- 초상화 획 멈춤 없이 잇기(12/16)는 `config/options.json` `portrait_join`(PyQt 설정 탭 「그림 획 멈춤 없이 잇기」). `portrait_smooth_air`보다 우선하고, 끄면 부드러운 이동으로 돌아간다. 12/17 실기 3장 완주. 자세히: `docs/2026-12-17/TROUBLESHOOTING.md` ⑩
- 글씨 획 사이 부드러운 이동은 켜 둠(`text_join`이 켜져 있으면 그쪽이 우선). PyQt 설정 탭 「글씨 획 사이 부드러운 이동」(`config/options.json` `smooth_air`)으로 켜고 끄며 다음 글씨부터 적용된다(`write_text.py`도 따름). 실행 명령에 `smooth_air:=true`를 주면 설정과 상관없이 늘 켠다. 초상화는 「그림 획 사이 부드러운 이동」이 따로 있다. 첫 접근·마지막 들기·길들이기는 기존 방식이다. 실습 PC의 두산 래퍼에서 `amoveb`와 `check_motion` 동작 및 이동 중 정지·끝점 도착은 가상으로, 글씨 쓰기는 실기로 확인했다(12/16, `write_text.py`). 사이트(노드)에서는 실기 중 알람 1205로 멈춘 뒤 고쳤고, 고친 뒤의 실기는 아직이다.
- 죽으면: 드라이버 → 전체 종료 / server.py·키오스크 → 2초 뒤 다시 / 로봇 노드 → **다시 띄우지 않음**(스스로 다시 움직이지 않는 규칙). Ctrl+C 한 번으로 전부 끔. 창을 닫아 버렸거나 '이미 켜져 있습니다'가 나오면 `scripts/stop_hanseokbot.sh`.
- 쓰기 값은 `write_text.py` CLI 기본값과 같다(`path_planner.Writer`). 쓰기가 끝나면 홈 → 완료 알림 → 붓펜을 거치대에 꽂음(12/15부터 쓸 때마다 뽑고 꽂기, 노드 파라미터라 끄려면 `--ros-args -p place_after_job:=false`, 그러면 예전처럼 쥔 채 홈 대기). 꽂기가 두 번 실패하면 완료는 그대로, 로봇은 ERROR(E7, 화면 잠금).
- 시험: `python3 -m pytest ros2_ws/tools/tests -q` (FSM·노드 연결·실제 동작 판정·launch 구조, 로봇 없이). 화면까지: `hmi/TESTING.md` A절 (`hmi/server.py --robot sim`, 12/18).
- 가상 시험 한 번에: `python3 scripts/virtual_check.py`

- 12/15 main(#22~#27) 반영: 노드도 **기울여 깊게 잡기**(robot.yaml `tilt_grip`, 자세 A 90 B 150 C 90, 거치대 잡는 z `grip_z_mm`)로 집고 씀(`path_planner.Writer`가 `workspace_lib.setup_grip`을 write_text와 같이 부름). 여백 25 mm 침범 검사·길들이기 선 쓰기 영역 안도 같음. 관리자 조작은 PyQt 앱(`hmi/admin_qt`)이 `/hanseokbot/admin_cmd`로 보냄(웹 로봇 조작 없음). 붓 초상화 `/hanseokbot/draw_portrait`도 노드가 받음(12/15, 아래)
- **12/15 세로획 끝처리 D2 → D1 기본**: `write_text_tilt.py --end` 기본이 `needle`(D1 현침: 끝 길이는 `config/options.json` `needle_mm`·명령줄 `--needle-mm`, 짧은 획은 길이의 절반에 걸쳐 깊이를 0까지 줄이며 움직이며 들기). 예전 D2(수로: 끝 깊이 × 0.8 유지 후 끝점 바로 위로 들기)는 `--end hold`. 노드·붓 초상화 이름도 같음. `config/options.json`의 `end`(needle/hold/off)·`needle_mm`·`end_hold`로 바꾸고, PyQt 작업면·설정 탭에서 고를 수 있음(다음 글씨부터)
- 12/15 8차 실기 뒤: **그리퍼 드라이버** — real 노드가 시작 때 `pymodbus`가 없으면, 10초 동안 `/onrobot_joint_states`가 안 오면 로그 경고(E6 감시 꺼짐). 설치는 아래 "그리퍼 드라이버(pymodbus)". 누름 한계(`max_press_mm`) 자르기는 넣었다가 담당자 결정으로 뺌(12/15): 0점을 내리면 가장 굵은 획이 1.6 mm보다 깊어질 수 있음
- 12/15 8차 실기(0c84d5a): CLI 허공 `봇`(알람 0), 노드 real 종이 `봇`(52초, E5·이탈 0), PyQt 쓰는 중 정지(획 위치 정확), 돌려 꽂기, Ctrl+C 통과. 첫 시작에서 노드가 INIT에 멈춤(드라이버 첫 요청 응답 없음) → `dsr_robot.wait_dsr_clients`가 첫 DSR 호출 전 서비스를 기다림(30초 넘으면 E11), INIT 20초 넘으면 노드 로그 경고. 실기 그리퍼 노드는 `pymodbus`가 없으면 죽어 `/onrobot_joint_states`가 안 나옴(폭 감시·E6 꺼짐, 펜 상태는 기록 파일로)
- 12/15 main #31(예외 처리·`write_text_tilt.py` 본체·돌려 꽂기) 반영: 노드 경로는 `write_text_tilt`와 같음(`write_text`는 별칭, 시험이 비교), 보정값은 workspace.json 실측(`pen_zero.pen_length_mm`·`pen_zero.offset_mm`, 바뀔 수 있어 숫자는 파일에서 확인). 붓펜을 쥐었는지는 `gripper.pen_gap_mm`(6.5~13 mm) 범위로, 폭을 못 읽으면 `ros2_ws/state/pen_state.json` 기록으로 판단하고, 집기·꽂기·빠짐 때 기록을 남김(pen_station·write_text_tilt와 같은 파일). 공중에서 기준 힘을 읽고(획마다 진입점에서, 멈춤 없이 잇기 `text_join`이면 묶음 시작 전에 한 번) 쓰는 중 ΔFz가 한계(`config/options.json` `force_limit`)를 `robot.yaml` `force_guard.hold_s` 넘게 넘으면 멈춤(E5, 길들이기 선은 감시 안 함. 12/20부터 붓이 빠르게 내려가는 순간은 세지 않음, `docs/2026-12-20/TROUBLESHOOTING.md` ①). 관리자 `pen_place`는 `flip_on_place`면 180° 돌려 꽂음(`flip_offset_mm` 보정, `recover.enabled`면 찾아 들어가기). 시험은 붓펜 상태 기록을 임시 폴더에 씀(`tests/conftest.py`). **실기**: 8차에서 노드 real 종이 `봇`·돌려 꽂기 통과(위 줄), 나머지 경로는 확인 전
- 12/15 6차 QA 뒤: 획 쓰기의 공중 이동·내리기·들기를 비동기(`amovel`·`amovejx`)로 보내고 20 ms마다 지켜봄(`RealIO._watched`). 직선 이동이 선분에서 5 mm(공중 이동은 60 mm) 넘게 벗어나면 끝나기를 기다리지 않고 바로 정지 → ERROR(can_move=False). 예전엔 movel이 끝난 뒤에야 알아서 3210 알람부터 ERROR까지 1~1.8초. **가상·실기 확인 전**
- 12/15 붓 초상화: 노드가 `/hanseokbot/draw_portrait`(JSON `{"id","name","total","job"}`)를 받아 글씨와 같은 순서(CHECK → 펜 집기 → 길들이기 선(`config/options.json` `warmup`이 켜져 있을 때만. 위치는 `robot.yaml` `warmup_pad` 연습지) → 그리기 → 홈)로 그림. 경로 = `draw_portrait.plan()`(기울여 잡은 붓펜 길이), 진행률 = 초상화 획·이름 글자마다 1 … `total`, 실패·거절은 글씨와 같음(`write_rejected` 또는 `write_done(false)`). `draw_portrait.py` CLI도 노드의 기울인 자세·경로 계획과 `portrait_join`·`portrait_smooth_air`를 사용한다. `--plan`은 로봇 없이 예상 묶음 수를 표시한다. CLI는 붓펜 집기·반납과 길들이기를 자동 실행하지 않는다. 노드와 동시에 조작하지 않는다. **12/16 실기에서 92획 완주(부드러운 이동), 12/17 멈춤 없이 잇기로 3장 완주**
**ROS PC·실기에서 확인할 것** (12/14 1차 ROS PC QA: fake 6/8, virtual 4/7, real 안 함 → 아래 1·2·3 고침, 다시 확인)
- 격리: `domain:=99`만으로는 bashrc의 `ROS_DISCOVERY_SERVER`·`ROS_SUPER_CLIENT`가 남음 → 시험 전에 `unset` (virtual도 `domain:=99` 권장)
- 고친 것: ① 노드 홈(거치대 홈 포함) 뒤마다 팔 자세(solution space)를 다시 읽음. 접속 때 자세로 movejx가 돌아 팔이 뒤집혀 특이점·J1 속도 알람(가상 2-5) ② rosbridge·rosapi를 실행 파일로 직접 띄워 각각 다시 뜸(12/18 rosbridge·rosapi 뺌, 게이트웨이로) ③ 화면 로봇 응답 없음 잠금 5초로 켬
- 2차 ROS PC QA(0a1b90a): fake 9/9, virtual 2/8. 고친 것: ④ 이동마다 도착 확인(목표와 2 mm 넘게 다르면 정지·ERROR, 자동 들기 안 함). 노드 밖 move_stop 뒤 다음 획을 쓰러 가던 문제와, 알람으로 엉뚱한 곳에 멈춘 뒤 계속 가던 문제
- 남은 문제: 가상에서 획 끝 드는 movel(스플라인 바로 뒤)에서 J1 속도(3210)·특이점(3205) 알람. `write_text.py` 단독, 세로획 끝처리를 꺼도 남 → 노드 문제가 아님. 가상 에뮬레이터는 TCP가 적용되지 않은 것으로 보임(보고 좌표 = 플랜지 계산값). 실기 허공 시험(`--hover-mm 30`)으로 가상만의 문제인지 확인
- 가상에는 `/onrobot_joint_states`가 없음(2차: `/dsr01/robot_disconnection`은 있음)(있는 것: `/dsr01/gripper_joint_states`) → 첫 작성 전 관리자 `펜 들기` 필요, real에서 이름 확인
1. `mode:=fake domain:=99`: 화면에서 관람객 작성 1회, 관리자 홈 이동·펜 들기·일시정지·재개·정지 1회씩. `ros2 topic list | grep hanseokbot`이 10개(토픽 7 + draw_portrait + write_rejected + robot_detail)
2. 프로세스를 하나씩 `kill`: server.py는 2초 뒤 다시 뜨고 화면이 다시 연결, 노드는 안 뜸(화면 잠김), 드라이버 kill → 전체 종료
3. `mode:=virtual`: `ros2 service list | grep -E 'move_(stop|pause|resume)'` 이름이 `hmi_topics.py`와 같은지, 관리자 홈 이동, 짧은 글자(`봇`) 작성 순서, 일시정지·재개가 실제로 멈추고 이어지는지, 정지 뒤 `error`
4. `ros2 topic echo /onrobot_joint_states` 가 DO 방식 그리퍼에서도 나오는지 (안 나오면 펜 위치를 모름 → 첫 작업 전에 관리자 `펜 들기` 필요, 낙하 감시 꺼짐)
5. `mode:=real`: 먼저 `write_text.py --plan`·`--hover-mm 30`으로 경로를 본 뒤, 펜 들기 → `봇` 한 글자. 보호정지(손으로 막기, 낮은 속도)를 걸어 `error`·`write_done(false)`가 나오는지
6. Ctrl+C 뒤 정지 서비스가 실제로 불리는지 (노드 로그 `Ctrl+C: 하던 동작이 있으면 정지하고 끝냄`)
7. 기준값: 펜 없음 판정 폭 `no_pen_gap_mm` 4.0, 낙하 판정 `drop_mm` 1.5 (`real_io.py`·`robot_watch.py`, 지름 재고 정함)

## 그리퍼 드라이버(pymodbus) (2026-12-15)

OnRobot RG2 드라이버(브링업의 `onrobot` 노드, 폭 토픽 `/onrobot_joint_states`·`/onrobot/sendCommand`)는 Modbus 라이브러리 `pymodbus`가 필요합니다. 없으면 드라이버가 바로 죽고, 붓펜 낙하 감시(E6)와 폭 읽기(`gripper.py mm`·`width`)가 꺼집니다. 12/15 실기 PC에서 **3.6.9**로 확인했습니다(설치 명령은 [docs/SETUP.md](../docs/SETUP.md)).

```bash
pip3 install --user --break-system-packages "pymodbus==3.6.9"   # 12/15 실기 PC 확인
python3 -c "import pymodbus; print(pymodbus.__version__)"        # 3.6.9
grep -rn "from pymodbus" <ws_dsr>/src 2>/dev/null | head -3      # 드라이버가 pymodbus.client.sync(2.x)를 쓰는 예전 판이면 "pymodbus<3"
```

설치 뒤 브링업을 다시 켜고 `ros2 topic echo /onrobot_joint_states --once`로 확인합니다.

## TCP는 하나 (2026-12-12 통일)
모든 스크립트(높이 측정·0점·글씨·붓펜 집기·pose)가 **그리퍼 손끝 TCP `GripperDA_v1`**(펜던트 등록, z 208.4 mm) 하나만 씁니다.
붓 끝은 손끝 아래 **붓펜 길이**만큼에 있고, `workspace_lib.pen_z()`가 그 길이를 더해 손끝 z를 계산합니다. 붓펜은 어느 잡기에서도 수직이라 z만 더하면 됩니다.

## 붓펜 잡는 방식: 기울여 깊게 잡기 하나 (2026-12-15 기본, 12/18 수직 잡기 옵션 없앰)
위쪽을 수직으로 잡으면 붓펜이 그리퍼 안에서 밀려 꽂기가 실패했습니다(12/14 사례 ②④). 그래서 그리퍼를 손가락이 닫히는 축 둘레로 30° 기울여 붓펜 아래쪽(손끝 z 105.87, 손끝 아래 약 37 mm)을 잡는 것을 **모든 스크립트의 유일한 방식**으로 했습니다(12/14 실기: 꽂기 성공 −0.88 mm, +15.4 N). 예전 수직 잡기(`--vertical`, `options.json` `vertical`, `tilt_grip.default`)는 12/18에 없앴습니다.

| 항목 | 값 |
|---|---|
| 자세 A B C | 90, 180 − 30, 90 (`robot.yaml` `tilt_grip`) |
| 잡는 손끝 z | `tilt_grip.grip_z_mm` 105.87 (x y는 `poses.pen_holder`) |
| 붓펜 길이 | `pen.tilt.length_mm` (기울여 잡고 `pen --touch`), 없으면 계산값 = 잡는 z − 거치대 붓 끝 + 경고 |
| 0점 | `pen_zero.grip`이 `tilt`인 값 (예전 수직 잡기 값이면 경고) |

- `pen.length_mm`(89.7~90)은 잡는 방식이 아니라 거치대 기준 붓펜 전체 길이입니다: 거치대 붓 끝 높이(`poses.pen_holder` z − 이 값, 계산값 길이)와 기울여 잡은 길이의 상한에만 씁니다(`workspace_lib.ref_length`).
- 붓펜을 쥔 스크립트는 모두 같은 잡기입니다: `pen_station.py pick` → `calibrate.py pen --touch`·`zero` → `write_text.py`·`draw_portrait.py`·`brush_lut/draw_lines.py` → `pen_station.py place`. (12/18부터 `zero`·`pen_check`는 붓펜을 안 쥐었으면 스스로 집고, 거기서 집었으면 끝나고 다시 꽂음)
- 붓펜 없이 재는 `calibrate.py workspace`·`check`·`anchor`·`pose`는 예전처럼 수직 자세입니다.
- 기울여 잡은 길이·0점을 아직 안 쟀으면 계산값으로 쓰고 경고합니다. 12/14 실기에서는 계산값으로 쓰면 글씨가 굵고 진해 `--hover-mm` 0.6~0.7로 맞췄습니다 → **기울여 잡은 채로 `pen --touch` → `zero`를 다시 재는 것**이 먼저입니다.
- 코드: `workspace_lib.grip`·`grip_length`·`setup_grip` 한 곳에서 정하고, 각 스크립트는 `--tilt`·`--grip-z`만 받습니다.

```
손끝 z = 평면 z − (pen_zero + 깊이) + 붓펜 길이
```

- 붓펜을 바꾸면 펜던트는 그대로 두고 `pen --touch` → `zero`만 다시 합니다. `pen --touch`: 붓펜을 쥔 채 로봇이 BR 여백 점 위에서 0.2 mm씩 내려가고, 붓 끝이 종이에 닿는 순간 `q` → 길이 = 손끝 z − 종이 z(설정 `robot.yaml` pen_touch). 자로 잰 값은 3 mm 넘게 틀린 적이 있음(12/12: 95 mm로 +3.5까지 먹 안 묻음). 남는 1 mm 안쪽 오차와 잡는 위치 차이는 `zero`가 보정합니다.
- 붓펜 길이가 없으면 `pen_z()`가 멈춥니다(손끝을 종이로 보내면 붓이 약 95 mm 박힘).
- 펜던트 좌표는 손끝 기준입니다. 붓 끝 위치는 펜던트 z − 붓펜 길이.
- 붓을 기울여 **쓰게** 되면(붓펜 자체가 기울면) z 덧셈으로는 안 되고 다시 붓 끝 TCP가 필요합니다. 기울여 **잡기**는 붓펜이 수직이라 해당 없음.
- 왜 바꿨는지: `docs/2026-12-12/TROUBLESHOOTING.md` 사례 ⑫.

## 작업 영역 보정 (`tools/calibrate.py`)
**xy는 한 번만 손으로, 높이는 로봇이 힘 제어로 자동 측정**합니다. 종이는 로봇 x·y축과 평행하게 놓는다고 가정하고,
종이 크기(`robot.yaml` paper, A5 210×148)와 여백(25 mm, 상하좌우, 12/15 20 → 25. **여백에는 붓펜이 닿지 않음**: `write_text`가 먹 닿는 점이 여백에 들어가면 움직이기 전에 멈춤)을 알고 있으니 **기준점 TL**(종이 좌상단에서 오른쪽·아래로 여백만큼. 지금 저장된 기준점은 12/11에 20 mm 안쪽에서 가르친 값이고 `workspace.json` `anchor.margin_mm`에 적혀 있어, 여백을 25로 바꿔도 다시 잴 필요 없음) 하나만 맞추면
나머지 여백 모서리(BL, BR, TR)와 가운데(C)는 계산됩니다. 15 mm에서는 그리퍼가 모서리 고정판에 닿을 뻔해서 20 mm로 늘렸습니다. 이 5점의 좌표·높이는 `workspace.json`의 `workspace.points`에 저장되고,
다른 스크립트에서는 `workspace_lib.point(ws, 'TL')`로 씁니다.

| 항목 | 저장하는 값 | 다시 잴 때 | 명령 |
|---|---|---|---|
| `workspace` | 기준점 TL 자세, 종이 크기, 작업면 평면 z = ax + by + c, 5점(TL BL BR TR C) | 판·종이를 옮겼을 때 | `workspace` (높이만: `workspace --heights 1`) |
| `pen` | 붓펜 길이: 그리퍼 손끝(TCP) → 붓 끝 mm. 쓰는 값은 `pen.tilt`(기울여 잡기). `pen.length_mm`은 거치대 기준 전체 길이(계산·상한용) | 붓펜 교체·잡는 위치 변경 (→ zero도) | `pen --touch`(기울여 잡은 채로, 조금씩 내려가다 닿는 순간 `q`) |
| `pen_zero` | 측정 평면에서 먹이 처음 묻을 때까지 붓펜을 더 누르는 양 (잰 잡기 방식 `grip`도 저장) | 붓펜을 다시 집음, 잉크 상태 변화, 잡는 방식 변경 | `zero` (기울여 잡은 채로) |
| `pen_zero` (점검) | 위 0점을 조금 고침: 1줄 = 지금 0점 ±1 mm 사다리 → 먹이 처음 묻은 줄(왼쪽부터 N, 오른쪽부터 −N, 안 묻음 `none`·처음부터 묻음 `all` → 한 줄 더), 2줄 = 2 mm 예상 가로선 → 잰 굵기로 ±0.5 mm (12/18) | 붓펜 교체 | `pen_check` (관리자 창 설정 `붓펜 교체 점검`) |
| `poses` | 붓펜 거치대·종이 집기·건네기 6축 자세 | 거치대·판을 옮김 | `pose NAME` |

순서: `sod` → (다른 터미널) `sodvir` 또는 `sodreal` → `python3 ros2_ws/tools/calibrate.py ...`
1. **준비**: 종이를 작업대 인서트(구멍)를 피해 로봇 축과 평행하게 놓고, 밑에 2~3장을 깝니다. 테이프는 각 변 가운데에(측정점은 모서리 20 mm 안쪽).
2. **`workspace`** (붓펜 없이, 그리퍼 **완전히 닫음**(`probe_grip_width_mm: 0`), TCP `GripperDA_v1`):
   **시작 전 그리퍼 확인(12/15, `check`도 같음):** 그리퍼 폭을 읽어 붓펜을 쥐고 있으면(고무 사이 `pen_gap_mm` 6.5~13 mm) `pen_station.py place`로 먼저 꽂고, 열려 있으면 닫은 뒤 시작합니다. 붓펜 범위도 빈 닫힘(≤4 mm)·열림(≥40 mm)도 아니면 다른 물체로 보고 멈춥니다. 꽂기가 실패하면 매핑을 시작하지 않습니다. 폭을 못 읽으면(OnRobot 드라이버 없음) 붓펜 상태 기록(`ros2_ws/state/pen_state.json`)이 쥐고 있음이면 꽂고, 그 밖엔 눈으로 확인하라고 묻습니다. 끝나면 기록을 '안 쥐고 있음'으로. 기준값 `robot.yaml` `gripper.pen_gap_mm`·`closed_empty_max_mm`·`open_min_mm`, 건너뛰기 `--skip-grip-check`.
   그리퍼를 수직으로 세워 **기준점 TL** 위로 수평 이동 → 종이 위 5~10 mm까지 내리고 Enter. 이때 자세(x y z rx ry rz)를 기록합니다.
   로봇이 5점을 차례로 찾아가 아래로 10 N을 목표로 밀며 내려가다 Fz가 5 N 늘면 접촉으로 기록하고 물러납니다.
   이동은 세 가지로 나눕니다: 공중 이동은 `movejx`(관절 보간, `speed.travel_j`), 종이 근처 내리기·올리기는 `movel`(직선, `speed.fine_l`),
   바닥 찾기는 힘·순응 제어(`touch`의 힘). 첫 점은 손으로 둔 높이에서, 다음 점부터는 **직전에 잰 바닥 + 20 mm**(`touch.approach_mm`)까지 이동한 뒤 힘 제어로 내려갑니다.
   기준점은 `anchor`로 한 번 저장해 두면 됩니다: `calibrate.py anchor X Y Z A B C`(펜던트 값) 또는 로봇을 두고 `calibrate.py anchor`.
   그다음부터는 `calibrate.py workspace`만 실행합니다. 확인 Enter 없이 연속 진행하고, 하나씩 확인하려면 `--ask`.
   - 경고: 평면 잔차 RMS 0.3 mm 초과, 가운데가 모서리 평면에서 0.2 mm 넘게 벗어남(판이 휨·종이 뜸), 기울기 1° 초과.
   - `--heights 1`: 저장된 xy·기울기 그대로 가운데 1점만 찍어 높이만 갱신 (종이 장수가 바뀌었을 때 등). `--heights 3`/`4`/`5`는 기울기까지 다시.
   - `--plan`: 로봇 없이 찍을 점만 출력.
3. **`check`**: 그리퍼 손끝을 5점의 종이 위 2 mm에 띄워 지나갑니다. 간격이 고르면 통과. **붓펜을 쥔 채로 하면 안 됩니다**(붓이 종이에 박힘) → 12/15부터 시작 전에 확인해서 쥐고 있으면 꽂고 시작.
4. **붓펜을 집고**(`pen_station.py pick` = 기울여 잡기, 붓펜 길이는 기울여 잡은 채로 `pen --touch`. 수직이면 89.7 mm) → **`zero`**(같은 잡기 자세로 움직임): 평면 위 2 mm(`zero.start_mm` −2.0)부터 평면 아래 2.0 mm(`zero.end_mm`, 12/12 저녁 3.6 → 2.0)까지
   0.1 mm(`zero.step_mm`) 간격 짧은 선을 **묻지 않고 쭉** 긋습니다(왼쪽 위부터 오른쪽, 22칸마다 아래 줄, 41줄 = 한 장).
   12/18부터 `zero`·`pen_check`는 붓펜을 안 쥐었으면 스스로 `pen_station.py pick`으로 집고, 거기서 집었으면 끝나고 `place`로 다시 꽂습니다.
   먹이 보이면 **`q`**(Enter 없이) → 지금 줄을 마치고 멈춤. 끝나면 먹이 처음 묻은 offset을 한 번 입력(나중에 `zero --set V`도 됨).
   `--range A B`로 구간만(예: `--range 1 3`), `--step`으로 간격, 같은 종이에 이어 그을 땐 `--col N`(끝날 때 알려 줌). 붓펜이 8 N 이상 밀리면 멈춤.
   위에서부터(얇음→두꺼움) 내려가야 길이 오차가 있어도 붓이 상하지 않음. 붓펜 길이 오차, 붓펜을 물 때마다 달라지는 위치는 여기서 한 번에 보정됩니다.
5. **`pose pen_holder`**, **`pose paper_pick`**, **`pose handover`**: 로봇을 그 자세로 옮겨 놓고 Enter.
   모든 pose는 **그리퍼 손끝 TCP `GripperDA_v1`**(robot.yaml `robot.tcp`)로 읽어 저장합니다. 펜던트 숫자를 옮겨 적지 말고
   로봇을 붓펜 잡는 자세에 두고 이 명령으로 읽으세요(2026-12-12: 옮겨 적은 값 z 371.72 → 공중에서 집음, 로봇에서 읽은 값 z 158.37 → 성공).
6. **붓펜 집기·꽂기** (`tools/pen_station.py`, 팀 실기 패턴 `rokey/block_sort.py`(교육 자료, 저장소 밖): 이동은 `movel`, 홈만 `movej`, 반환값 ≠ 0이면 멈춤):
   `pen_station.py pick` (홈 → 거치대 위 100 mm → 수직 하강 → 닫기 → 80 mm 들어 올림 → 홈. 기울여 잡기: 자세 90 150 90, 잡는 z 105.87, 12/14 실기 성공),
   `pen_station.py place` (뚜껑 입구 3 mm 위까지 movel → 순응 + 힘 제어 20 N으로 한 번에 밀기 → 잡는 높이 −4~+2 mm 안에서 힘이 12 N 넘게 오르면 바로 바닥(12/14 2차: 바닥에서 붓펜이 손가락 사이로 미끄러져 "멈춤"이 안 옴) → **누른 채 그리퍼를 연 뒤 힘 해제**, 매번 `ros2_ws/logs/place_<시각>.csv`에 z·힘 기록(12/14: 힘부터 풀면 팔이 튀어 올라 붓펜이 뚜껑에서 빠짐, 글씨 쓰며 붓펜이 밀려 −2.07 mm에서 실패 → 아래 허용 4 mm). 뚜껑 깊이 15 mm 실측. 2026-12-13 실기 성공 1회, docs/2026-12-13/TROUBLESHOOTING.md ①), `pen_station.py up --mm 100` (지금 위치에서 위로).
   `--plan`이면 로봇 없이 순서·좌표만 출력. 속도·높이는 robot.yaml `pen_station`.

참고
- **처음 실행 전에 `robot.yaml` paper의 `right_axis`/`down_axis`를 조그로 확인**: 종이 오른쪽(글씨 진행)과 아래가 로봇의 어느 축 방향인지. 거울상 조합이면 오류로 멈춥니다.
- TCP `GripperDA_v1`은 정확한 손끝일 필요가 없고, **측정 내내 같은 그리퍼 폭**만 지키면 됩니다(남는 높이 차는 `zero`가 보정). 컨트롤러에 그 이름이 없을 때(가상 모드 에뮬레이터)만 `robot.yaml`의 `tcps` 값으로 `add_tcp` 등록합니다.
- 힘 제어 순서는 팀 예제 `D_3_drl_block_pick_n_place.py`(순응 → 힘 → 감지 → 힘 해제 → 후퇴 → 순응 해제)를 따랐습니다. 힘 값은 `robot.yaml`의 `touch`에서 조정합니다(목표 10 N, 접촉 5 N, 25 N 넘으면 중단: 로봇 충돌 감지 약 60 N보다 낮게).
- 가상 모드에서는 접촉이 생기지 않아 30 mm 내려가면 중단됩니다. 실제 로봇에서 잰 작업면 결과는 `config/workspace.json` `plane`에 있습니다.
- 손으로 로봇을 옮기는 직접 교시 모드와 스크립트 실행을 오갈 때 펜던트에서 모드 전환이 필요한지는 확인 필요.
- 저장할 때마다 이전 파일은 `config/history/`에 남습니다. 측정값 변화는 PERF_LOG가 아니라 이 history로 추적합니다.
- 종이 좌표: 종이 왼쪽 아래 모서리가 원점, u 오른쪽, v 위쪽 [mm]. 글자 데이터(y 아래 방향)를 놓을 때 v = 칸 위쪽 − y로 바꿉니다.

## 붓펜 누름 기록 (2026-12-11 실기)
누름(mm)은 그리퍼 손끝으로 잰 평면 기준, 이전 붓펜(손끝 아래 약 100 mm, 당시 TCP `BrushPen` 308.4 mm)일 때 값입니다. 2026-12-12에 붓펜을 바꿔 다시 쟀습니다(길이 89.7 mm, 0점 −1.0, 아래 목록).

| 누름 | 결과 |
|---|---|
| +2.0 이하 | 첫 종이: 거친 선 안 묻음, 세밀 선(+2.0)은 묻음 / 바꾼 종이: 안 묻음 |
| +3.0 | 첫 종이: 얇게 묻음 / 바꾼 종이: 안 묻음 |
| +3.6 | **최대 누름(한계)**. 50 mm 선 시험 (결과 확인 필요) |
| +3.8, +4.0 | 과하게 눌려 긁는 소리 → 쓰지 않음 |

- 이전 붓펜(2026-12-11~12 오전): 0점 +2.4 mm, 최대 누름 평면 +3.4(한계 3.6). 붓펜을 쥔 상태의 높이 오차는 [트러블슈팅 ⑪](../docs/2026-12-12/TROUBLESHOOTING.md)에서 해결 중.
- **2026-12-12 새 붓펜부터 누름 한계는 0점 기준**: `robot.yaml` `zero.max_depth_mm`: 2.6, **12/13부터 2.2**(깊으면 붓펜이 기울어짐) (먹이 처음 묻는 곳에서 더 누르는 최대). 0점을 저장할 때 평면 기준 한계(0점 + 2.6)도 같이 저장되어 `pen_z`가 그보다 깊이 내려가지 않습니다. 새 붓펜: 길이 89.7 mm, 0점 −1.0 → 한계 평면 +1.6 (12/13 집기 후 다시 재서 −1.1 → +1.5). `write_text.py`는 `--depth-min/--depth-max`(0점 기준, 기본 0~2.2, 12/12에는 2.6).
- 먹이 묻기 시작하는 높이(0점)는 **종이마다 달랐습니다**. 측정표·글씨는 같은 종이로 하고, 종이를 바꾸면 `zero`를 다시 합니다.
- 이전 붓펜은 쓸 수 있는 범위가 0점 뒤 약 1.2 mm로 좁았습니다. 새 붓펜은 3.0 mm에서 너무 깊게 눌려 2.6 mm로 낮춤(사용자 판단, 12/12). 12/13 깊게 누르면 붓펜이 기울어져 **2.2 mm**로 다시 낮춤(최대 굵기 2.14 → 1.90 mm).

## 글자 크기 정하기
글자 크기는 **붓펜이 편하게 내는 최대 굵기 W**로 정합니다. 글자 데이터(당시 채택안 650자)에서 잰 비율(중앙값):
가장 굵은 획 ÷ 글자 잉크 높이 = **0.123**, 보통 획 ÷ 높이 = 0.083, 글자 잉크 높이 = 869 단위.
(점의 세 번째 값을 획 지름으로 해석 — 확인 필요)

1. `brush_lut` 측정표로 깊이별 굵기를 재고, 더 눌러도 굵기가 거의 안 늘거나 붓이 휘기 직전의 굵기를 W로 정합니다(최대 깊이는 쓰지 않음).
2. 글자 높이 H ≈ W / 0.12, 칸 ≈ 1.15 H, 배율 = H / 869 [mm/단위] (XY와 굵기에 같이 적용).
3. 가장 얇은 붓 자국(깊이 0 근처)이 이 배율의 가는 획보다 굵으면 가는 획이 뭉개짐 → 글자를 키우거나 감수.

A5 여백 20 mm(쓸 수 있는 영역 170×108 mm, 12/15부터 여백 25 mm → 160×98 mm) 기준 예 (W는 가정, 측정 전):

| W | H | 칸 | 글자 수 |
|---|---|---|---|
| 3 mm | 25 mm | 29 mm | 5 × 3 = 15 |
| 4 mm | 33 mm | 38 mm | 4 × 2 = 8 |
| 5 mm | 41 mm | 47 mm | 3 × 2 = 6 |

**2026-12-13 실측과 결정:** 새 붓펜 W = 2.14 mm(깊이 2.6, 굵기가 멈추는 구간은 없었음) → 설계대로면 칸 약 20 mm지만, 20 mm는 붓펜 굵기에 비해 작아 **30 mm 칸 유지**(사용자 판단). 같은 날 기본 칸을 **25 mm**로 바꿈(사용자 결정, 6칸 × 3줄 = 18칸).
그래서 `write_text.py`는 위치는 칸 배율(칸/1000 mm/단위), 굵기는 따로 **가장 굵은 획 110 단위 = W**(0.0195 mm/단위)로 바꾼 뒤 측정표(`workspace.json` `pens.<종류>.lut`, 없으면 `robot.yaml` `writing.lut`)에서 깊이를 찾습니다.
칸과 같은 배율로 굵기를 쓰면(`--true-width`) 30 mm 칸에서 점의 60%가 최대 깊이에 붙었습니다(12/13 측정, 지금 기본 칸은 25 mm)(ㅇ이 통째로 최대 깊이). `--lut none`은 예전 깊이 직선 비례.

**세로획 끝처리 D2 (12/14 채택 → 12/15부터 기본은 D1 현침, D2는 `--end hold --end-hold 0.8`):** 세로획(아래로 5 mm 이상, 수직 ±22°, 거의 곧은 획: ㅣ·ㅏ·ㅓ·ㅜ 기둥, ㅁ·ㅂ 세로)은 끝 쪽 최대 깊이 × 0.8을 끝까지 유지하고 끝점 바로 위로 듦(D2 수로). 폰트 기둥 끝의 약 5 mm 꼬리를 움직이며 들 때 생기던 갈고리 꼬리를 없앰. ㅅ 삐침·ㄱ 같은 비스듬하거나 꺾인 획은 그대로(적용하면 삐침 끝이 덩어리, 깊이 2.47 mm로 한계 넘음). 시험 도구는 `write_text_vtest.py`(12/18 지움, git 기록에 있음), 근거 `docs/2026-12-14/TROUBLESHOOTING.md` ①.

**움직임 옵션 (12/13 저녁 채택):** 획 속도 `--speed` 6 mm/s(지금 값은 `config/options.json` `write_text.speed`), 시작 깊이 경사 `--start-slope` 0.5(지금 값은 같은 파일 `start_slope`, 시작점에서 첫 먹 깊이로 닿고 획 안에서 점점 누름, 진입은 첫 먹 높이 위 0.5 mm — 트러블슈팅 12/13 ⑫(= ⑧ 시험 3)). 이전: 획 속도 20 mm/s·`--acc` 100, 획 전 내리기·획 후 올리기 `--approach-speed` 10 mm/s·`--approach-acc` 30(전에는 `speed.fine_l` 30). `--marks`: 쓰기 영역 네 꼭짓점(여백 20 mm 선)에 안쪽으로 뻗는 ㄱ자 기준 표식(팔 4 mm) — 사진 채점용 호모그래피 기준점. 로봇은 카메라를 쓰지 않고, 사진은 오프라인 평가에만 씀. 글자와 2 mm 안이면 경고. `--exit-lead-mm MM`(시험, 기본 = `--lead-mm`): 이탈점을 끝점 뒤 MM에, 0이면 끝점 바로 위로 들기(획 끝 꼬리). `--drag-k K`: 끌림 보상, 눌린 붓끝이 뒤로 처지는 만큼(K × 깊이 mm) 경로를 진행 방향으로 앞당김(기본 0 = 끔, 1.0에서 ㅇ이 원에 가까워짐, 트러블슈팅 12/13 ⑦).

## 실행 단축 명령 (sod · sodvir · sodreal)
교육 환경 설정 파일(`~/ws_cobot_pjt/dsr_env.bash`, `~/.bashrc`에서 불러옴)에 들어 있는 개인 alias입니다.
없는 PC에서는 오른쪽 명령을 그대로 쓰면 됩니다.

| 명령 | 하는 일 | 대신 쓸 명령 |
|---|---|---|
| `sod` | 두산 ROS 2 패키지(ws_dsr) 환경 불러오기. 새 터미널마다 먼저 실행 | `source ~/ws_cobot_pjt/ws_dsr/install/setup.bash` |
| `sodvir` | 가상 로봇(에뮬레이터)으로 M0609 + RG2 브링업 | `ros2 launch m0609_rg2_bringup bringup.launch.py mode:=virtual host:=127.0.0.1 port:=12345 model:=m0609` |
| `sodreal` | 실제 로봇(컨트롤러 192.168.1.100)으로 브링업 | `ros2 launch m0609_rg2_bringup bringup.launch.py mode:=real host:=192.168.1.100 port:=12345 model:=m0609` |

- 순서: 터미널 1에서 `sod` → `sodvir` 또는 `sodreal`, 다른 터미널에서 `sod` 후 우리 노드 실행.
- 둘은 `mode`와 `host`만 다릅니다. 코드는 같게 두고, 먼저 가상으로 확인한 뒤 실제 로봇에서 돌립니다.
- 가상 모드는 잉크·접촉이 없어 붓펜 굵기, 작업면 접촉, 힘 제어 결과는 확인할 수 없습니다(힘·순응 제어 서비스가 동작 없이 성공을 돌려줌). 이런 항목은 실제 로봇에서만 검증합니다.
- `ROS_DOMAIN_ID` 등 네트워크 설정도 같은 설정 파일에서 정합니다. 팀원끼리 값이 같아야 서로의 토픽이 보입니다.
