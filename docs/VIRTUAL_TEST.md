# 다른 노트북에서 가상 시험 (2026-12-18, ROS 2 패키지 리팩터링 확인용)

실제 로봇 없이 두산 에뮬레이터로 리팩터링 변경(서비스·Action·웹 서버 게이트웨이)을 확인한다. **로봇 PC와 실제 로봇은 쓰지 않는다.**

## 1. 처음 한 번 준비

1. Ubuntu 24.04 + ROS 2 Jazzy. 필요한 패키지는 [SETUP.md](SETUP.md) 「처음 한 번 설치」의 필수 한 줄.
2. Docker와 두산 에뮬레이터 이미지 `doosanrobot/dsr_emulator:3.0.1`
   - 두산 드라이버 워크스페이스의 `src/doosan-robot2/install_emulator.sh`로 받는다.
3. 두산 드라이버 워크스페이스(`m0609_rg2_bringup`·`dsr_msgs2` 포함)를 빌드한다.
   - 위치가 `~/ws_cobot_pjt/ws_dsr`가 아니면 아래 명령 앞에 `WS_DSR=경로`를 붙인다.
4. 저장소:
   ```bash
   git clone https://github.com/ROKEY-10-D-3/hanseokbot.git
   cd hanseokbot   # main (refactor/ros2-package는 12/18 main에 병합됨)
   ```

## 2. 시험할 때마다

```bash
cd hanseokbot
git pull                                              # 최신 브랜치
source /opt/ros/jazzy/setup.bash
(cd ros2_ws && colcon build --symlink-install)        # 메시지 패키지 (서비스·Action). 코드만 바뀌었으면 생략 가능
python3 -m pytest -q ros2_ws/tools/tests              # 자동 시험 (로봇 없음)
(cd hmi && python3 -m pytest -q)
python3 scripts/virtual_check.py                      # 가상 시험 한 줄 (켜기 → 시험 → 끄기)
```

- `virtual_check.py`는 `mode:=virtual domain:=99`로 전체를 켜고 7가지를 시험한 뒤 Ctrl+C로 끈다.
  - 시험 항목: 기동, 노드 상태, 관리자 서비스, Action 거절·성공, 웹 경로, 정지·복구, 끄기
  - 결과 표는 화면과 `logs/virtual_check_<시각>.md`에 남는다. 실패하면 같은 폴더의 `_launch.log`를 본다.
- 드라이버 없이 흐름만 볼 때: `python3 scripts/virtual_check.py --mode fake`
- 화면을 눈으로 볼 때: `scripts/run_hanseokbot.sh mode:=virtual domain:=99 kiosk:=false` 뒤 브라우저로 `http://localhost:8000`
  - 끄기: 그 터미널에서 Ctrl+C
- 남은 프로세스가 있으면 `scripts/stop_hanseokbot.sh`

## 3. 결과 보내기

`logs/virtual_check_<시각>.md`를 그대로 붙여 보낸다. 커밋하지 않는다(`logs/`는 git에서 뺌).

## 4. 가상으로는 알 수 없는 것 (실기에서만)

| 항목 | 왜 |
|---|---|
| 힘 제어·붓 닿기 | 가상 모드에서는 힘 함수가 실제로 보내지 않고 성공만 돌려준다 (두산 ROS 2 매뉴얼) |
| 펜 꽂기(place) | 바닥에 닿았는지를 **힘이 오르는 것**으로 판단하는데 가상에는 접촉 힘이 없다 → 가상에서는 늘 **E7 꽂기 실패**(재시도 포함 약 3분). 결과 표에 「가상 한계(예상)」로 나옴. 꽂기 코드는 main과 같음 (12/18 확인) |
| 펜 쥐었는지 판정 | 그리퍼 폭 토픽이 가상에는 없다 → 기록 파일(`ros2_ws/state/pen_state.json`)로 판단. 새 노트북은 스크립트가 '거치대'로 만듦 |
| 글씨 품질·누름 깊이·진동 | 실제 붓과 종이 |

main에 합치기 전 실기 확인: 글씨 1회, 초상화 1회, 정지·복구 1회.
