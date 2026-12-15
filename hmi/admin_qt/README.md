# 관리자 로봇 조작 앱 (PyQt5 + rclpy)

관리자 **로봇 조작**만 데스크톱 앱으로 분리했습니다. 관람객 화면은 그대로 웹(HTML + rosbridge)입니다.

| 화면 | 방식 | 이유 |
|---|---|---|
| 관람객 (이름·문구 입력, 작성 중, 완성) | 웹 `hmi/static` + rosbridge | 단순 UI. 터치 화면·전체 화면 브라우저로 충분 |
| 관리자 로봇 조작 (펜 집기·꽂기, 그리퍼, 홈, 정지) | **이 앱** (PyQt5 + rclpy) | ROS 2와 **직접** 통신: rosbridge·브라우저를 거치지 않음, `dsr_msgs2` 서비스를 그대로 부름, 명령을 받을 노드가 있는지(구독 수)·정지 서비스가 보이는지 확인 가능 |

로봇 조작은 **이 앱에만** 있습니다(웹 관리자 페이지의 같은 기능은 2026-12-15 뺌). 웹 관리자 페이지에 들어가면 server.py가 이 앱을 켜고, 나가면 끕니다. 웹 대시보드에는 이 창의 상태와 `창 다시 열기`만 있습니다.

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

- **정지 (Esc)**: `/admin_cmd` `stop`(로봇 노드가 남은 순서 버림) + 두산 `/dsr01/dsr_controller2/motion/move_stop` `stop_mode=1`(DR_QSTOP) 직접 호출. 언제나 누를 수 있음. 3초 안에 응답이 없거나 실패하면 빨간 창 "펜던트·비상정지 버튼을 누르세요". **소프트웨어 정지일 뿐 안전 등급 비상정지가 아닙니다.**
- **조작 버튼**: 홈 이동 · 위로 올리기 · 펜 들기 · 펜 꽂기 · 그리퍼 열기·닫기 · 일시정지 · 재개. 그리퍼 열기·펜 꽂기·홈은 확인 창(기본 선택은 취소).
- **막는 조건**: 명령을 받을 노드 없음(구독 0) → 정지 외 전부 / 로봇이 `writing`·`busy`이거나 앞 명령 결과 대기 중 → 움직이는 버튼(일시정지·재개는 가능).
- **응답 없음**: 90초 안에 같은 id의 결과가 없으면 `응답 없음`, 그 뒤 도착한 결과는 `늦은 결과`로 기록.
- **상태 줄**: 로봇 상태(3초 넘게 안 오면 `수신 없음`), 붓펜 낙하, 명령 받는 노드 수, 정지 서비스 보임 여부, 관람객 작업 진행.
  - `명령 받는 노드`는 `/TEMP_admin_cmd`를 구독하는 **모든** 노드 수입니다. `ros2 topic echo /TEMP_admin_cmd`를 켜 두면 로봇 노드가 죽어도 `1개`로 보이고 버튼이 켜지니, 운영 중에는 echo를 끄세요.
  - 로봇 상태가 `수신 없음`이어도 버튼 판단은 마지막으로 받은 상태로 합니다(노드가 죽으면 위 노드 수가 0이 되어 막힘).
- **A5 배치 미리보기**: 210×148, 여백 20, 칸 25 mm, 최대 3줄·18칸(띄어쓰기 포함). 가운데 정렬로, 배치는 저장소의 `ros2_ws/tools/paper_layout.py`를 그대로 불러 씀(웹 `paper.js`와 같은 결과). 완성형 한글·띄어쓰기만 입력됨, 넘치면 빨간 경고. 로봇 `write_text.py` 기본 배치(가운데 정렬)와 같은 자리.
- **기록**: 화면 아래 표(최근 50줄) + 파일 `~/.hanseokbot/admin_qt.log`(1 MB × 4개 순환). `HANSEOKBOT_LOG_DIR`로 위치 변경.

## 토픽 (웹 `static/js/config.js`, `tools/fake_robot.py`, `tools/mock_rosbridge.py`와 같아야 함 → 바꾸면 네 곳 모두)

| 용도 | 이름 (`config.py`) | 타입 | 방향 |
|---|---|---|---|
| 명령 | `/TEMP_admin_cmd` | `std_msgs/String` JSON `{"id","cmd"}` | 앱 → 로봇 |
| 결과 | `/TEMP_admin_result` | `std_msgs/String` JSON `{"id","cmd","ok","msg"}` | 로봇 → 앱 |
| 로봇 상태 | `/TEMP_robot_status` | `std_msgs/String` idle/writing/busy/error | 로봇 → 앱 |
| 진행률·완료·붓펜 낙하 | `/TEMP_write_progress`·`/TEMP_write_done`·`/TEMP_pen_dropped` | Int32·Bool·Bool | 로봇 → 앱 (표시만) |
| 정지 | `/dsr01/dsr_controller2/motion/move_stop` | `dsr_msgs2/srv/MoveStop` (`int32 stop_mode` → `bool success`) | 앱 → 두산 드라이버 |

로봇 노드가 지킬 약속은 웹과 같습니다(`INTEGRATION.md` §2-1): 명령은 한 번에 하나, 동작 중 `robot_status = busy`(1초마다), 그동안 `write_text`는 `write_done(false)`, 정지 뒤 스스로 다시 움직이지 않음.

## 구조

```
admin_qt/
├─ __main__.py   실행·인자 (--sim, --full, --stop-service)
├─ app.py        창: 상태 줄, 정지, 조작 버튼, 확인 창, 시간 초과, 기록
├─ links.py      RosLink(rclpy) / SimLink(ROS 없음) — 같은 Qt 시그널
├─ paper.py      A5 배치 계산(웹 paper.js와 같은 규칙) + 미리보기 위젯
├─ config.py     토픽·서비스·시간·종이 값
└─ tests/        pytest (ROS 없이)
```

rclpy와 Qt 이벤트 루프: rclpy는 `SingleThreadedExecutor`를 **별도 스레드**에서 spin하고, 구독 콜백은 Qt 시그널만 emit합니다. 시그널은 메인 스레드 이벤트 루프로 넘어가 처리되므로 위젯은 메인 스레드에서만 바뀝니다. 정지 서비스는 `call_async` + 완료 콜백이라 화면이 멈추지 않습니다.

## 확인

```bash
cd hmi && QT_QPA_PLATFORM=offscreen python3 -m pytest -q admin_qt/tests    # 12개, ROS 없이
```

실기·ROS 확인 순서 (fake_robot):
1. 앱 상태 줄: 로봇 상태 `대기 (idle)`, 명령 받는 노드 `1개`.
2. `펜 들기` → 버튼 주황, 로봇 상태 `busy`, 6초 뒤 `완료`. 그동안 다른 이동 버튼 꺼짐.
3. 응답 없음: `python3 -m admin_qt --sim`에서 `결과 안 보냄`을 켜고 명령 → 90초 뒤 `응답 없음`, 끄고 다시 명령하면 정상. (fake_robot의 `s`는 **글쓰기 진행만** 멈추고 관리자 결과는 그대로 보내므로 이 확인에 못 씀)
4. fake_robot을 끄면(Ctrl+C) 몇 초 안에 명령 받는 노드 `없음`, 이동 버튼 꺼짐.
5. 정지: 드라이버가 없으면 누르는 즉시(1초 안) `정지 서비스 … 가 보이지 않음` 빨간 창이 떠야 정상(3초 뒤 창이 또 뜨면 안 됨). ws_dsr 없이 실행했으면 `dsr_msgs2를 못 불러옴` 창. 드라이버 없이 성공까지 보려면 `python3 tools/fake_robot.py --ros-args -p stop_service:=true`(ws_dsr source 필요).
