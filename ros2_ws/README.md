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
**xy는 한 번만 손으로, 높이는 로봇이 힘 제어로 자동 측정**합니다. 종이는 로봇 x·y축과 평행하게 놓는다고 가정하고,
종이 크기(`robot.yaml` paper, A5 210×148)와 여백(15 mm)을 알고 있으니 **기준점 TL**(종이 좌상단에서 오른쪽·아래로 15 mm) 하나만 맞추면
나머지 여백 모서리(BL, BR, TR)와 가운데(C)는 계산됩니다. 이 5점의 좌표·높이는 `workspace.json`의 `workspace.points`에 저장되고,
다른 스크립트에서는 `workspace_lib.point(ws, 'TL')`로 씁니다.

| 항목 | 저장하는 값 | 다시 잴 때 | 명령 |
|---|---|---|---|
| `workspace` | 기준점 TL 자세, 종이 크기, 작업면 평면 z = ax + by + c, 5점(TL BL BR TR C) | 판·종이를 옮겼을 때 | `workspace` (높이만: `workspace --heights 1`) |
| `tcp` | 티치펜던트에 등록한 붓펜 TCP 이름·길이 | 홀더 교체 (→ zero도) | `tcp --name BrushPen --length 182` |
| `pen_zero` | 측정 평면에서 먹이 처음 묻을 때까지 붓펜을 더 누르는 양 | 붓펜을 다시 집음, 잉크 상태 변화 | `zero` |
| `poses` | 붓펜 거치대·종이 집기·건네기 6축 자세 | 거치대·판을 옮김 | `pose NAME` |

순서: `sod` → (다른 터미널) `sodvir` 또는 `sodreal` → `python3 ros2_ws/tools/calibrate.py ...`
1. **준비**: 종이를 작업대 인서트(구멍)를 피해 로봇 축과 평행하게 놓고, 밑에 2~3장을 깝니다. 테이프는 각 변 가운데에(측정점은 모서리 15 mm 안쪽).
2. **`workspace`** (붓펜 없이, 그리퍼 폭 **10 mm**(`probe_grip_width_mm`), TCP `GripperDA_v1`):
   그리퍼를 수직으로 세워 **기준점 TL** 위로 수평 이동 → 종이 위 5~10 mm까지 내리고 Enter. 이때 자세(x y z rx ry rz)를 기록합니다.
   로봇이 5점을 차례로 찾아가 아래로 5 N을 밀며 내려가다 Fz가 2.5 N 늘면 접촉으로 기록하고 물러납니다.
   이동은 안전 높이(종이 위 15 mm) 위에서는 빠르게, 그 아래(내려가기·들어올리기)는 느리게 합니다(`robot.yaml` speed fast/slow).
   손으로 잡는 대신 티치펜던트 값으로 `--anchor X Y Z A B C`.
   - 경고: 평면 잔차 RMS 0.3 mm 초과, 가운데가 모서리 평면에서 0.2 mm 넘게 벗어남(판이 휨·종이 뜸), 기울기 1° 초과.
   - `--heights 1`: 저장된 xy·기울기 그대로 가운데 1점만 찍어 높이만 갱신 (종이 장수가 바뀌었을 때 등). `--heights 3`/`4`/`5`는 기울기까지 다시.
   - `--plan --anchor X Y`: 로봇 없이 찍을 점만 출력.
3. **`check`**: 5점을 종이 위 2 mm에 띄워 지나갑니다. 간격이 고르면 통과.
4. **붓펜을 집고** TCP를 붓펜으로 → **`zero`**: 평면 기준 −1.0~+1.0 mm에서 짧은 선 11개 → 처음 먹이 묻은 offset 입력.
   그리퍼 손끝과 붓펜의 TCP 길이 차, 붓펜을 물 때마다 달라지는 위치는 여기서 한 번에 보정됩니다.
5. **`pose pen_holder`**, **`pose paper_pick`**, **`pose handover`**: 로봇을 그 자세로 옮겨 놓고 Enter.

참고
- **처음 실행 전에 `robot.yaml` paper의 `right_axis`/`down_axis`를 조그로 확인**: 종이 오른쪽(글씨 진행)과 아래가 로봇의 어느 축 방향인지. 거울상 조합이면 오류로 멈춥니다.
- 높이 측정 TCP는 펜던트에 있는 `GripperDA_v1`을 그대로 씁니다. 정확한 손끝일 필요는 없고, **측정 내내 같은 TCP + 같은 그리퍼 폭**만 지키면 됩니다(차이는 일정하므로 `zero`가 보정). 펜던트에 없는 TCP가 필요하면 `robot.yaml`의 `tcps`에 `pos`를 적으면 스크립트가 `add_tcp`로 등록합니다. 길이가 2~3 mm 틀려도 기울기는 정확하고 남는 높이 차는 `zero`가 보정합니다.
- 힘 제어 순서는 팀 예제 `D_3_drl_block_pick_n_place.py`(순응 → 힘 → 감지 → 힘 해제 → 후퇴 → 순응 해제)를 따랐습니다. 힘 값은 `robot.yaml`의 `touch`에서 조정합니다(목표 5 N, 접촉 2.5 N: 예제 8/2.5 N보다 약하게. 10 N은 더 빨리 내려가지만 닿을 때 충격이 큼).
- 가상 모드에서는 접촉이 생기지 않아 30 mm 내려가면 중단됩니다. 실제 로봇 검증 전입니다.
- 손으로 로봇을 옮기는 직접 교시 모드와 스크립트 실행을 오갈 때 펜던트에서 모드 전환이 필요한지는 확인 필요.
- 저장할 때마다 이전 파일은 `config/history/`에 남습니다. 측정값 변화는 PERF_LOG가 아니라 이 history로 추적합니다.
- 종이 좌표: 종이 왼쪽 아래 모서리가 원점, u 오른쪽, v 위쪽 [mm]. 글자 데이터(y 아래 방향)를 놓을 때 v = 칸 위쪽 − y로 바꿉니다.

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
