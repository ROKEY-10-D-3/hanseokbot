# 설치와 실행 전 점검 — 한석봇(HANSEOKBOT)

새 PC에서 한 번 하는 설치와, 로봇을 켜기 전에 매번 볼 것입니다. 실행 명령은 [루트 README](../README.md#실행)에 있습니다.

## 처음 한 번 설치 (Ubuntu 24.04 + ROS 2 Jazzy)

팀 PC를 같은 환경으로 맞출 때는 아래 한 줄(필수)과 버전 확인을 먼저 합니다. 항목별 설명은 그 아래 체크리스트.

```bash
# 필수 (sudo 비밀번호 때문에 일반 터미널에서). rosbridge-suite는 12/18부터 화면에 필요 없음(게이트웨이가 대신함, 깔려 있어도 무해)
sudo apt install -y ros-jazzy-rosbridge-suite python3-fastapi python3-uvicorn python3-websockets python3-pyqt5 python3-scipy
pip3 install --user --break-system-packages "pymodbus==3.6.9"   # 그리퍼 드라이버 (12/15 실기 PC에서 확인한 버전, 아래 설명)
# 확인: 아래 표와 같은 값이 나오면 됨
python3 -c "import fastapi,uvicorn,websockets,pymodbus;from PyQt5.QtCore import PYQT_VERSION_STR as q;print(fastapi.__version__,uvicorn.__version__,websockets.__version__,pymodbus.__version__,q)"
ls /opt/ros/jazzy/share | grep -x rosbridge_server   # 선택: 12/18부터 화면에 필요 없음
```

| 항목 | 검증된 버전 (12/15, 실기 PC) | 비고 |
|---|---|---|
| OS · Python · ROS | Ubuntu 24.04.5 · Python 3.12.3 · ROS 2 Jazzy | |
| rosbridge_suite | 2.7.1 (apt) | 12/18부터 화면에 필요 없음(웹 서버 안 로봇 게이트웨이가 대신함). 설치돼 있어도 무해, 예전 도구용 |
| fastapi · uvicorn · websockets | 0.101.0 · 0.27.1 · 10.4 (apt) | 관람객 화면 서버 `hmi/server.py` |
| PyQt5 | 5.15.10 (apt) | 관리자 앱. pip로 깔지 않음 |
| pymodbus | 3.6.9 (pip) | 그리퍼 드라이버 |
| numpy · PyYAML · pytest | 1.26.4 · 6.0.1 · 7.4.4 (Ubuntu 기본) | |
| 브라우저 | Google Chrome 159 | launch 기본은 `chromium`. Chrome만 있으면 `browser:=google-chrome` |
| 선택 — 붓 초상화 | opencv 4.6.0 (Ubuntu 기본, `cv2.ximgproc` 있음) · mediapipe 1.4.0 (pip, `--no-deps`) · scipy 1.11.4 (apt) · numpy 1.26.4 유지 | 없으면 초상화 메뉴만 꺼짐 |
| 선택 — 제어권 | `scripts/build_driver_patch.sh` (PC마다 한 번) | 없으면 관리자 창의 제어권 가져오기·넘기기만 꺼짐. 실기 확인 전 |
| 선택 — 번역 | ctranslate2 없음 | 없으면 번역만 꺼짐 |
| 테스트 전용 | node.js 없음 | 없으면 웹·로봇 배치 비교 30개가 skip (`hmi/TESTING.md`) |

- [ ] 두산 드라이버 워크스페이스(ws_dsr, `m0609_rg2_bringup`·`dsr_msgs2` 포함) 빌드. 위치가 `~/ws_cobot_pjt/ws_dsr`가 아니면 실행 때 `WS_DSR=경로 scripts/run_hanseokbot.sh …`
- [ ] (선택) rosbridge: `sudo apt install ros-jazzy-rosbridge-suite` — 12/18부터 화면은 `hmi/server.py`의 게이트웨이(`/ws/robot`)로 로봇과 통신하므로 없어도 됨
- [ ] 웹 서버: `sudo apt install python3-fastapi python3-uvicorn python3-websockets` (또는 `pip install -r hmi/requirements.txt`)
- [ ] PyQt 관리자 앱: `sudo apt install python3-pyqt5` (pip로 깔지 말 것, ROS rqt와 충돌)
- [ ] **그리퍼 드라이버용 `pymodbus`** — 없으면 OnRobot 드라이버가 죽어(`No module named 'pymodbus'`) 붓펜 낙하 감시(E6)가 꺼짐. 12/15 실기 PC에서 확인한 명령:
  ```bash
  pip3 install --user --break-system-packages "pymodbus==3.6.9"
  python3 -c "import pymodbus; print(pymodbus.__version__)"       # 3.6.9
  ros2 topic echo /onrobot_joint_states --once                    # 로봇을 켠 상태에서 값이 나오면 됨
  ```
  드라이버가 예전 판(`grep -rn "from pymodbus" <ws_dsr>/src`에 `pymodbus.client.sync`)이면 `"pymodbus<3"`
  자세한 것: [ros2_ws/README.md](../ros2_ws/README.md) "그리퍼 드라이버(pymodbus)"
- [ ] 전체 화면(키오스크) 브라우저: `sudo snap install chromium` — `mode:=real`은 기본으로 전체 화면을 띄움(끄려면 `kiosk:=false`). 다른 브라우저면 `browser:=실행파일`. 없으면 경고만 내고 나머지는 켜짐
- [ ] 선택 — **붓 초상화** (안 하면 화면에 "지금은 붓 초상화를 쓸 수 없어요"가 뜨고 그 메뉴만 막힘). 12/15 실기 PC에서 확인한 방법, **저장소 맨 위 폴더에서**:
  ```bash
  # 1) opencv: Ubuntu 기본 opencv에 cv2.ximgproc가 있는지 먼저 확인 (있으면 opencv는 설치하지 않음)
  python3 -c "import cv2; cv2.ximgproc; print(cv2.__version__)"
  # 2-a) 있으면 (실기 PC: 4.6.0) → mediapipe만, --no-deps로 (numpy 1.26.4를 그대로 둬야 ROS·PyQt가 안 깨짐)
  pip3 install --user --break-system-packages --no-deps \
    "mediapipe==1.4.0" "absl-py==2.5.1" "flatbuffers==25.12.19" "sounddevice==0.5.6"
  # 2-b) 없으면 → 버전을 묶어서 (설치 미리보기로만 확인)
  #   pip3 install --user --break-system-packages "numpy<2" "opencv-contrib-python<4.12" mediapipe
  # 3) 모델 2개 (저장소에 없음, PC마다). 홈 폴더에서 하면 ~/portrait/...에 받아져 안 쓰임
  mkdir -p portrait/models
  wget -P portrait/models https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task
  wget -P portrait/models https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/latest/selfie_multiclass_256x256.tflite
  # 4) 확인
  python3 -c "import cv2, mediapipe, numpy; cv2.ximgproc; print(cv2.__version__, mediapipe.__version__, numpy.__version__)"   # 4.6.0 1.4.0 1.26.4
  source /opt/ros/jazzy/setup.bash && python3 -c "import rclpy, PyQt5.QtWidgets; print('ok')"                       # ROS·PyQt 그대로인지
  ```
  - 설치 뒤 **웹 서버를 다시 켜기** (준비 검사는 서버가 켜질 때 한 번만 함, 전체를 껐다 켜는 게 가장 간단). 확인: `curl -s localhost:8000/api/portrait/status` → `"ok":true`, 아니면 `reason`에 빠진 것이 나옴 (`No module named 'mediapipe'` → 위 설치 / `모델 파일 없음` → 모델 위치)
  - 서버가 안 꺼지면(일반 종료 신호로 안 꺼진 적 있음): `pgrep -f "python3 server.py"`로 PID를 찾아 `kill -KILL <PID>` → launch가 자동으로 다시 띄움
  - 휴대폰 사진 올리기 QR은 라이브러리 없이 화면이 직접 그림(`python3-qrcode`는 이제 선택). QR 주소가 휴대폰이 닿지 않는 주소(도커 172.x 등)로 나오면 PC의 와이파이 주소를 직접 줌:
    `hostname -I` → `HANSEOKBOT_LAN_HOST=192.168.x.x scripts/run_hanseokbot.sh mode:=real` (휴대폰과 PC가 같은 와이파이)
  - 되돌리기: `pip3 uninstall --break-system-packages mediapipe absl-py flatbuffers sounddevice`
- [ ] 선택 — 영→한 번역: 인터넷 될 때 `bash hmi/tools/setup_translate.sh` 한 번. 없으면 번역만 꺼짐
- [ ] 선택 — 붓글씨 글꼴 `hmi/fonts/ChosunGs.TTF` (저장소에 없음, 따로 받기. 없으면 미리보기만 다른 글꼴)

## 매번 켜기 전

- [ ] `git checkout main && git pull`
- [ ] 시험(virtual·fake)할 때는 실제 로봇과 섞이지 않게 `unset ROS_DISCOVERY_SERVER ROS_SUPER_CLIENT` 후 `domain:=99`. real은 평소 도메인(기본 70) 그대로
- [ ] 로봇 전원·펜던트 자동 모드, 보호정지 없음
- [ ] 붓펜이 **거치대에 꽂혀 있음**(로봇이 직접 집음). 손에 쥐고 있으면 PyQt `펜 꽂기` 먼저
- [ ] 종이(화선지)가 판 위 제자리에 있음
- [ ] **비상정지 버튼 옆에 사람**이 있음 (real)
- [ ] 보정값 확인: `ros2_ws/config/workspace.json` `pen.tilt.length_mm`(기울여 잡은 붓펜 길이)·`pen_zero.offset_mm`(붓 0점). 바뀔 수 있는 값이라 숫자는 파일에서 확인
  ```bash
  python3 -c "import json;w=json.load(open('ros2_ws/config/workspace.json'));print(w['pen']['tilt']['length_mm'],w['pen_zero']['offset_mm'])"
  ```
- [ ] 켠 뒤 노드 로그에 `pymodbus 없음`·`/onrobot_joint_states 안 옴`·`…초째 INIT` 경고가 없는지 확인
