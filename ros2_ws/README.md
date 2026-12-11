# ros2_ws — 로봇 실행 (ROS 2)

M0609·RG2를 움직이는 ROS 2 워크스페이스입니다. 패키지는 `src/` 아래에 만듭니다.
맡을 일: 글자 데이터 제공, 궤적 계획(배치·mm 변환·깊이·작업면 보정), 작업 진행·재개·예외 처리,
그리퍼·안전 감시, 실행 설정(launch, rosbridge).

빌드 산출물(build/ install/ log/)은 커밋하지 않습니다.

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
