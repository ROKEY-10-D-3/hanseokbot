# ros2_ws — 로봇 실행 (ROS 2)

M0609·RG2를 움직이는 ROS 2 워크스페이스입니다. 패키지는 `src/` 아래에 만듭니다.
맡을 일: 글자 데이터 제공, 궤적 계획(배치·mm 변환·깊이·작업면 보정), 작업 진행·재개·예외 처리,
그리퍼·안전 감시, 실행 설정(launch, rosbridge).

빌드 산출물(build/ install/ log/)은 커밋하지 않습니다.

```
config/robot.yaml        로봇 공통 설정: TCP·툴 이름, 붓 수직 자세, 속도, 종이 크기, 0점 찾기 설정
config/workspace.json    작업 영역 보정값 (calibrate.py가 씀, 손으로 고치지 않음)
config/history/          이전 보정값 (자동 보관)
tools/calibrate.py       작업 영역 보정 스크립트
tools/workspace_lib.py   종이 좌표 ↔ 로봇 좌표, 작업면 높이, 누름 깊이 계산 (ROS 노드도 이것을 쓴다)
tools/dsr_robot.py       DSR_ROBOT2 래퍼 (교육 예제와 같은 방식)
src/                     ROS 2 패키지 (작성 예정)
```

## 작업 영역 보정 (`tools/calibrate.py`)
값은 바뀌는 원인별로 나눠 저장하고, 바뀐 것만 다시 잽니다.

| 항목 | 저장하는 값 | 다시 잴 때 | 명령 |
|---|---|---|---|
| `tcp` | 티치펜던트에 등록한 붓펜 TCP 이름·길이 | 홀더 교체, 붓펜 재장착 (→ zero도) | `calibrate.py tcp --name BrushPen --length 182` |
| `workspace` | 종이 원점·회전·크기, 작업면 평면 z = ax + by + c | 판·종이를 옮겼을 때 (→ zero 권장) | `calibrate.py workspace` |
| `pen_zero` | 붓 끝이 닿은 뒤 먹이 처음 묻을 때까지 더 누르는 양 | 붓펜 교체, 잉크 상태 변화 | `calibrate.py zero` |

순서: `sod` → (다른 터미널) `sodvir` 또는 `sodreal` →
1. `python3 ros2_ws/tools/calibrate.py show`: 현재 값과 측정 시각
2. `tcp`: 티치펜던트에서 TCP를 등록한 뒤 이름·길이 기록
3. `workspace`: 종이를 글씨 방향으로 봤을 때 **A 왼쪽 아래 → B 오른쪽 아래 → C 오른쪽 위 → D 왼쪽 위**에 붓 끝을 "막 닿게" 맞추고 Enter.
   평면 잔차(RMS) 0.3 mm 초과, 잰 크기가 설정과 3 mm 넘게 다름, 기울기 1° 초과면 경고가 나옵니다.
   로봇 연결 없이 티치펜던트 숫자를 입력하려면 `--manual`.
4. `check`: 네 모서리·가운데를 종이 위 2 mm에 띄워 지나갑니다. 간격이 고르면 통과.
5. `zero`: 평면 기준 −1.0~+1.0 mm에서 짧은 선 11개 → 처음 먹이 묻은 offset 입력.
6. `pose pen_holder`, `pose paper_pick`, `pose handover`: 붓펜 거치대·종이 집기·건네기 자세를 로봇을 옮겨 놓고 Enter로 저장.

**`workspace --touch` (힘·순응 제어로 바닥 찾기)**: 각 점 위 5~20 mm에 xy만 손으로 대충 옮겨 두고 Enter →
수직 자세로 맞춘 뒤 아래로 3 N을 밀며 내려가다 Fz가 1.5 N 늘면 접촉으로 기록하고 3 mm 물러납니다(설정: `robot.yaml`의 `touch`).
팀 예제 `D_3_drl_block_pick_n_place.py`의 검증된 순서(순응 → 힘 → 감지 → 힘 해제 → 후퇴 → 순응 해제)를 따랐습니다.
- 접촉으로 판단하는 순간 붓이 약간 눌려 있으므로 z에 일정한 치우침이 생깁니다. 네 점 모두 같은 기준이라 평면의 기울기에는 영향이 없고, 절대 높이는 `zero`가 보정합니다.
- 가상 모드에서는 접촉이 생기지 않아 30 mm 내려가면 중단됩니다. 힘 값(3 N, 1.5 N)은 실제 로봇에서 붓펜이 상하지 않는지 보고 조정합니다.
- 손으로 로봇을 옮기는 직접 교시 모드와 스크립트 실행(자동 모드)을 오갈 때 펜던트에서 모드 전환이 필요한지는 확인 필요.

- 저장할 때마다 이전 파일은 `config/history/`에 남습니다. 측정값이 달라지면 PERF_LOG가 아니라 이 history로 추적합니다.
- 종이 좌표: A가 원점, u는 A→B(오른쪽), v는 A→D(위쪽) [mm]. 글자 데이터(y 아래 방향)를 놓을 때 v = 칸 위쪽 − y로 바꿉니다.
- `check`·`zero`는 `--plan`으로 로봇 없이 동작만 출력할 수 있습니다.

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
