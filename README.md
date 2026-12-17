# 한석봇 (HANSEOKBOT)

**21세기 디지털 서예가, 한석봇**

- **서비스명:** 한석봇 (HANSEOKBOT)
- **프로젝트명:** 협동로봇 기반 맞춤형 한글 서예 작품 자동 제작 시스템
- **기술명:** 붓 특성 모델링 및 3차원 궤적 생성 기반 한글 서예 로봇 시스템
- **영문명:** *Robotic Hangul Calligraphy System Based on Brush Modeling and 3D Trajectory Planning*

사용자가 입력한 한글 문구를 **조선궁서체 모양 그대로, 올바른 획순으로, 굵기가 변하는 붓펜 글씨로** 종이에 쓰는 협동로봇 시스템입니다.
DOOSAN ROKEY 협동로봇 프로젝트(1주, 팀 D-3)의 결과물입니다.

## 한 줄로 전체 실행 (2026-12-15)

```bash
git checkout main && git pull                           # 저장소 폴더에서, 최신 main
scripts/run_hanseokbot.sh                               # 기본 = mode:=real. 붓펜을 쥐고 있으면 켜자마자 들고 홈으로 움직임. 실제 로봇 + 관람객 화면 전체 화면 (비상정지 버튼 옆에 사람이 있을 때만)
scripts/run_hanseokbot.sh mode:=real kiosk:=false       # 전체 화면 없이 (브라우저는 직접 열기)
scripts/run_hanseokbot.sh mode:=virtual domain:=99      # 두산 에뮬레이터(가상 로봇)
scripts/run_hanseokbot.sh mode:=fake domain:=99         # 로봇 없이 (가짜 로봇 동작, 화면 시험)
```

켜지는 것(순서대로, Ctrl+C 한 번이면 전부 꺼짐):
1. 두산 드라이버 + RG2 (`m0609_rg2_bringup`, real·virtual만). 꺼지면 전체 종료
2. rosbridge(:9090) + rosapi. 죽으면 2초 뒤 다시
3. 웹 서버 `hmi/server.py` (:8000). 죽으면 2초 뒤 다시
4. 로봇 노드 `hanseokbot_node` — real·virtual은 드라이버 뒤 **8초**(`node_delay:=`), fake는 바로(가짜 로봇). 죽어도 다시 안 띄움
5. 키오스크(전체 화면) 브라우저: mode real은 기본으로 켬, fake·virtual은 `kiosk:=true`일 때만. 기본 chromium(`browser:=`), 없으면 경고만 내고 건너뜀

- **관람객 화면:** http://localhost:8000
- **PyQt 관리자 앱:** 웹 화면 구석의 관리자 버튼 → 비밀번호(`admin`, `hmi/static/js/config.js`) → 서버가 PyQt 창을 **자동으로** 켭니다. `사용자 모드 복귀`를 누르면 꺼집니다. 직접 켤 일은 보통 없습니다([hmi/admin_qt/README.md](hmi/admin_qt/README.md)).
- 자세한 것: [ros2_ws/README.md](ros2_ws/README.md) "로봇 노드", [hmi/README.md](hmi/README.md)

### 실행 전에 할 일 (체크리스트)

**처음 한 번 설치** (Ubuntu 24.04 + ROS 2 Jazzy)

팀 PC를 같은 환경으로 맞출 때는 아래 한 줄(필수)과 버전 확인을 먼저 합니다. 항목별 설명은 그 아래 체크리스트.

```bash
# 필수 (sudo 비밀번호 때문에 일반 터미널에서)
sudo apt install -y ros-jazzy-rosbridge-suite python3-fastapi python3-uvicorn python3-websockets python3-pyqt5
pip3 install --user --break-system-packages "pymodbus==3.6.9"   # 그리퍼 드라이버 (12/15 실기 PC에서 확인한 버전, 아래 설명)
# 확인: 아래 표와 같은 값이 나오면 됨
python3 -c "import fastapi,uvicorn,websockets,pymodbus;from PyQt5.QtCore import PYQT_VERSION_STR as q;print(fastapi.__version__,uvicorn.__version__,websockets.__version__,pymodbus.__version__,q)"
ls /opt/ros/jazzy/share | grep -x rosbridge_server
```

| 항목 | 검증된 버전 (12/15, 실기 PC) | 비고 |
|---|---|---|
| OS · Python · ROS | Ubuntu 24.04.5 · Python 3.12.3 · ROS 2 Jazzy | |
| rosbridge_suite | 2.7.1 (apt) | 화면 ↔ 로봇 노드, 화면 정지 버튼 |
| fastapi · uvicorn · websockets | 0.101.0 · 0.27.1 · 10.4 (apt) | 관람객 화면 서버 `hmi/server.py` |
| PyQt5 | 5.15.10 (apt) | 관리자 앱. pip로 깔지 않음 |
| pymodbus | 3.6.9 (pip) | 그리퍼 드라이버 |
| numpy · PyYAML · pytest | 1.26.4 · 6.0.1 · 7.4.4 (Ubuntu 기본) | |
| 브라우저 | Google Chrome 159 | launch 기본은 `chromium`. Chrome만 있으면 `browser:=google-chrome` |
| 선택 — 붓 초상화 | opencv 4.6.0 (Ubuntu 기본, `cv2.ximgproc` 있음) · mediapipe 1.4.0 (pip, `--no-deps`) · numpy 1.26.4 유지 | 없으면 초상화 메뉴만 꺼짐 |
| 선택 — 번역 | ctranslate2 없음 | 없으면 번역만 꺼짐 |
| 테스트 전용 | node.js 없음 | 없으면 웹·로봇 배치 비교 30개가 skip (`hmi/TESTING.md`) |

- [ ] 두산 드라이버 워크스페이스(ws_dsr, `m0609_rg2_bringup`·`dsr_msgs2` 포함) 빌드. 위치가 `~/ws_cobot_pjt/ws_dsr`가 아니면 실행 때 `WS_DSR=경로 scripts/run_hanseokbot.sh …`
- [ ] rosbridge: `sudo apt install ros-jazzy-rosbridge-suite`
- [ ] 웹 서버: `sudo apt install python3-fastapi python3-uvicorn python3-websockets` (또는 `pip install -r hmi/requirements.txt`)
- [ ] PyQt 관리자 앱: `sudo apt install python3-pyqt5` (pip로 깔지 말 것, ROS rqt와 충돌)
- [ ] **그리퍼 드라이버용 `pymodbus`** — 없으면 OnRobot 드라이버가 죽어(`No module named 'pymodbus'`) 붓펜 낙하 감시(E6)가 꺼짐. 12/15 실기 PC에서 확인한 명령:
  ```bash
  pip3 install --user --break-system-packages "pymodbus==3.6.9"
  python3 -c "import pymodbus; print(pymodbus.__version__)"       # 3.6.9
  ros2 topic echo /onrobot_joint_states --once                    # 로봇을 켠 상태에서 값이 나오면 됨
  ```
  드라이버가 예전 판(`grep -rn "from pymodbus" <ws_dsr>/src`에 `pymodbus.client.sync`)이면 `"pymodbus<3"`
  자세한 것: [ros2_ws/README.md](ros2_ws/README.md) "그리퍼 드라이버(pymodbus)"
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
  # 3) 모델 3개 (저장소에 없음, PC마다). 홈 폴더에서 하면 ~/portrait/...에 받아져 안 쓰임
  mkdir -p portrait/claude/models
  wget -P portrait/claude/models https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task
  wget -P portrait/claude/models https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_segmenter/float16/latest/selfie_segmenter.tflite
  wget -P portrait/claude/models https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/latest/selfie_multiclass_256x256.tflite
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

**매번 켜기 전**

- [ ] `git checkout main && git pull`
- [ ] 시험(virtual·fake)할 때는 실제 로봇과 섞이지 않게 `unset ROS_DISCOVERY_SERVER ROS_SUPER_CLIENT` 후 `domain:=99`. real은 평소 도메인(기본 70) 그대로
- [ ] 로봇 전원·펜던트 자동 모드, 보호정지 없음
- [ ] 붓펜이 **거치대에 꽂혀 있음**(로봇이 직접 집음). 손에 쥐고 있으면 PyQt `펜 꽂기` 먼저
- [ ] 종이(화선지)가 판 위 제자리에 있음
- [ ] **비상정지 버튼 옆에 사람**이 있음 (real)
- [ ] 보정값 확인: `ros2_ws/config/workspace.json` `pen_zero.pen_length_mm`(기울여 잡은 붓펜 길이)·`pen_zero.offset_mm`(붓 0점). 바뀔 수 있는 값이라 숫자는 파일에서 확인
  ```bash
  python3 -c "import json;p=json.load(open('ros2_ws/config/workspace.json'))['pen_zero'];print(p['pen_length_mm'],p['offset_mm'])"
  ```
- [ ] 켠 뒤 노드 로그에 `pymodbus 없음`·`/onrobot_joint_states 안 옴`·`…초째 INIT` 경고가 없는지 확인

**문서 사이트:** https://rokey-10-d-3.github.io/hanseokbot/docs/ (프로젝트 허브 · 아키텍처 · 개발 기록 · 트러블슈팅. main에 push하면 1~2분 뒤 반영)

- 로봇: 두산 M0609, OnRobot RG2 그리퍼, 카트리지식 붓펜 (거치대에서 그리퍼가 기울여 깊게 잡아 씀, 쓸 때마다 뽑고 꽂음)
- 소프트웨어: ROS 2 (doosan-robot2 / dsr_control2), Python, Tegaki(폰트 → 획 데이터)

## 어떻게 쓰나
| 속성 | 출처 |
|---|---|
| 획 위치·모양, 목표 굵기 | 폰트 — Tegaki가 조선궁서체 외곽선에서 뽑은 중심선과 점별 잉크 폭 |
| 획 나누기·순서·방향 | 한글 획순 규칙 — 보정 레퍼런스 + 자동 검사 + 시연 글자 육안 확인 |
| 누르는 깊이 | 붓펜 실험 — 깊이 ↔ 굵기 측정표(LUT) |
| 속도 | 등속 |

붓 비틀기·속도 리듬처럼 서예가의 붓놀림은 재현하지 않습니다(붓펜은 한 자세로 잡고 깊이만 바꿈).

```
[오프라인]  조선궁서체 TTF ─► Tegaki + 획순 레퍼런스 ─► 검사·후처리 ─► 채택 glyphData (glyph_db, glyph_data/)
            붓펜 직선 실험 ─► 깊이↔굵기 LUT                                          (brush_lut/)
[온라인]    문구 입력(hmi/) ─► 배치·mm 변환 ─► 3D 궤적(x, y, z) ─► M0609 필기       (ros2_ws/)
```

## 저장소 구조
```
README.md     이 문서 — 프로젝트 개요, 구조, 개발·커밋 규칙
AGENTS.md     LLM 에이전트 작업 지침
glyph_data/   글자 데이터 (오프라인): 폰트 → 획 위치·굵기·순서 → glyph_db
brush_lut/    붓펜 측정 (오프라인): 누름 깊이 ↔ 굵기 측정표(LUT)
ros2_ws/      로봇 실행 (ROS 2): 궤적 계획, 작업 진행·예외, 그리퍼·안전
hmi/          관람객 화면 + 관리자 입구 (웹앱, rosbridge로 로봇과 통신) + PyQt 관리자 앱 (admin_qt/)
docs/         팀 제출물 원본: 아키텍처, 순서도, 인터페이스 정의서, 발표 자료 등
```
각 폴더의 README에 무엇을 넣는지 적어 두었습니다. 로봇 브링업 단축 명령(`sod`, `sodvir`, `sodreal`)은 [ros2_ws/README.md](ros2_ws/README.md#실행-단축-명령-sod--sodvir--sodreal). 세부 구조는 작업하면서 그 폴더 안에서 정합니다.

**[진행 상황과 다음 작업](docs/STATUS.md)** · **[프로젝트 허브](docs/index.html)** · **[12월 15일 팀 브리핑](https://rokey-10-d-3.github.io/hanseokbot/docs/2026-12-15/TEAM_BRIEFING.html)**

12월 17일 현재 글자 데이터는 `smooth_v17`(한글 772자)입니다. 로봇 노드(hanseokbot_node)는 가상 완료·**실기 테스트 중**입니다. 12/15 실기에서 글씨는 잘 썼고, 종이 비교로 붓 0점(`ros2_ws/config/workspace.json` `pen_zero.offset_mm`)·세로획 끝처리 **D1(현침)** 을 정했습니다. 관리자 페이지에서 실기 문제가 많아 정리 중입니다. 남은 것: 관리자 페이지 실기 문제 정리, v17 나머지 글자(고친 달·월·활 등 8자 먼저)와 초상화 멈춤 없이 잇기의 실기 확인, 실기 일시정지·보호정지 확인.

## 역할 분담 (2026-12-11 기준, 잠정)
| 역할 | 담당 | 구역 | 주요 일 |
|---|---|---|---|
| A. 글자 데이터 | 정제경 | `glyph_data/` | 시연 글자 확정([상태](glyph_data/docs/DEMO_GLYPHS.md)), 채택 glyphData(= glyph_db, `glyph_data/data/adopted.json`) 관리 |
| B. 보정·측정 | 정성윤 | `brush_lut/`, `ros2_ws`(보정) | 작업 영역·붓 끝 0점·TCP 측정, 깊이↔굵기 측정표 |
| C. 로봇 실행 | 박수형 | `ros2_ws/` | 인터페이스, 궤적 생성, FSM·재개, 예외 4종 |
| D. HMI·발표 | 손병현 | `hmi/`, `docs/` | 관람객 웹앱·PyQt 관리자 앱, rosbridge 연결, 발표 자료 |

주고받는 것: A→C 채택 glyphData(= glyph_db), B→C `workspace.json`·LUT, C→D 상태·명령 토픽.

## 개발 규칙
- **원본 보존**: `glyph_data/data/`와 `.archive/`의 입력은 수정하지 않습니다. 새 레퍼런스·입력은 새 파일로 추가하고 출처·해시를 기록합니다.
- **결과 분리**: 실행 결과는 새 폴더(`glyph_data/outputs/<실행명>/`)에 만들고 기존 결과를 덮어쓰지 않습니다.
- **같은 기준으로 비교**: 방식·파라미터를 바꾸면 같은 평가 기준으로 다시 측정하고, 나빠진 결과도 기록합니다.
- **성능 기록**: 숫자가 바뀐 변경은 [docs/PERF_LOG.md](docs/PERF_LOG.md)에 한 줄(날짜·커밋·바꾼 것·전→후·판정)로 남깁니다.
- **시연 글자 상태**: [glyph_data/docs/DEMO_GLYPHS.md](glyph_data/docs/DEMO_GLYPHS.md)는 채택안이 바뀔 때마다 `scripts/demo_status.py`로 다시 만듭니다(채택안 지정: `glyph_data/data/adopted.json`).
- **가장 좋은 버전 쓰기**: 팀원 누구의 결과든 같은 기준으로 채점해 가장 좋은 것을 채택합니다. 교체할 때 PERF_LOG에 '채택' 줄을 추가하고, 이전 버전 파일은 지우지 않고 남깁니다. 예: 팀원 수동 수정본(sujung)에 규칙 보정을 더한 버전이 이전 채택안보다 좋아 교체(오류 299→291).
- **기준 변경은 함께**: 평가 규칙을 바꾸면 문서(`glyph_data/docs/EVALUATION.md`)와 코드를 같은 커밋에서 고치고 테스트를 추가합니다.
- **로봇 함수는 공식 문서로 확인**: 두산 로봇 함수(movel, movesx, 힘·순응 제어, 좌표계 등)를 쓰거나 바꿀 때는 [Doosan 프로그래밍 매뉴얼 V2.12.1](https://v2-manual.scroll.site/ko/v2-programming-manual/2.12.1/publish)에서 인자·단위·제약을 확인하고, 코드 주석에 해당 함수명을 남깁니다. **반환값은 설치된 ROS 래퍼(`ws_dsr/src/doosan-robot2/dsr_common2/imp/DSR_ROBOT2.py`)가 기준**입니다. 매뉴얼(DRL)과 다를 수 있습니다. 예: `check_force_condition`은 ROS 래퍼에서 조건을 만족하면 0을 돌려줍니다.
- **확인한 것만 완료로**: 실기·측정으로 확인하지 않은 개선이나 로봇 동작은 완료로 적지 않습니다.
- **테스트**: 코드를 바꾸면 해당 부분 테스트가 통과해야 합니다 (`cd glyph_data && python3 -m pytest -q`, `cd brush_lut && python3 -m pytest -q tests`, `cd ros2_ws/tools && python3 -m pytest -q tests`).
- **커밋 금지 파일**: 폰트(`*.ttf`, `*.otf`; 단 조선궁서체 원본 `glyph_data/data/chosun_gs/chosun.ttf`는 예외, 수정 금지), 원본 ZIP, 대용량 생성물, ROS 2 `build/ install/ log/`, HMI DB(`*.db`).
- **브랜치·PR**: 작업은 `feat/…`, `fix/…`, `exp/…` 브랜치에서 하고 PR로 합칩니다. 브랜치는 기능·트러블슈팅 사례·이슈 하나 단위로만 파고, 합친 뒤 지웁니다(`docs/TEAM_WORKFLOW.md` 2절). 일정상 리뷰 없이 바로 병합해도 됩니다(PR 본문에 무엇을 바꿨는지만 적기).
- **롤백**: 병합 후 문제가 생기면 `git revert -m 1 <병합 커밋>`(일반 커밋은 `git revert <커밋>`)으로 되돌리는 커밋을 만들어 올립니다. 이력을 지우는 `reset`·force push는 쓰지 않습니다.

## 충돌이 났을 때
올리기 전에 항상 `git pull --rebase origin main`으로 최신 내용을 먼저 받습니다.
1. 충돌 파일 확인: `git status` → `<<<<<<<`~`>>>>>>>` 부분을 열어 **양쪽 내용을 모두 읽고** 합칩니다. 남의 변경을 통째로 지우지 않습니다.
2. 파일 종류별로:
   - 코드·문서: 직접 합친 뒤 테스트(`cd glyph_data && python3 -m pytest -q`, ROS는 `colcon build`)가 통과하는지 확인
   - `docs/PERF_LOG.md`: 양쪽 줄을 모두 남기고 날짜순으로 정렬
   - 생성된 JSON·CSV(glyphData, 점수, LUT 결과): 손으로 합치지 말고 스크립트로 다시 생성
   - `hanseokbot_interfaces`(msg·srv·action): 혼자 정하지 말고 팀에 알린 뒤 합침
3. 마무리: `git add <파일>` → `git rebase --continue` → `git push`. 헷갈리면 `git rebase --abort`로 되돌리고 팀원과 같이 봅니다.
4. 금지: `main`에 `git push --force`, 확인 없이 `git checkout -- .`·`git reset --hard`.

문서끼리 내용이 다를 때: 구현 방식은 Notion "핵심 기술" 페이지와 `glyph_data/docs/DEVELOPMENT_PLAN.md`(확정한 방식), 수치는 각 실행 폴더의 결과 파일이 기준입니다. 틀린 쪽을 고치고 커밋 본문에 적습니다.

## 커밋 메시지 규칙
```
type(scope): 한국어 요약 (50자 이내, 마침표 없음)

본문 (선택): 무엇을 왜 바꿨는지. exp·data는 아래 항목 필수
- 명령: scripts/run_tegaki.sh … / evaluate.py …
- 결과: 오류 429→299, 통과 184→326, IoU 0.9651→0.9633

문제를 해결한 커밋(fix 등)은 본문에 트러블슈팅 기록을 남깁니다 (발표·보고서의 문제 해결 사례로 씀):
- 문제: 보인 증상 (오류 메시지·수치 그대로)
- 원인: 확인된 원인 (추정이면 "추정"이라고 씀)
- 해결: 바꾼 것
- 확인: 어떻게 확인했는지 (실기/가상/테스트)
```
모아 보기: `git log --grep='원인:'`
| type | 쓰는 경우 |
|---|---|
| `feat` | 새 기능 (검사 규칙, 노드, 출력 형식, 스크립트) |
| `fix` | 버그 수정 |
| `exp` | 실험·후보 비교 결과 (수치 필수) |
| `data` | 레퍼런스·입력·측정표(LUT) 추가·변경 (출처·해시 필수) |
| `docs` | 문서만 변경 |
| `test` | 테스트만 추가·변경 |
| `refactor` | 동작이 같은 구조 변경 |
| `chore` | 설정·의존성·정리 |

scope 예: `glyph`, `checker`, `reference`, `tegaki`, `eval`, `ros2`, `planner`, `hmi`, `docs`.
예: `feat(checker): 가로획 부분 역방향 규칙 추가`, `data(reference): gungseo-fix2 레퍼런스 채택`.
한 커밋에는 한 가지 목적만 담고, 기준 변경과 그 기준으로 낸 결과는 나눠서 커밋합니다.

## 라이선스·자료
- 조선궁서체(조선일보사): 무료·상업 사용 가능, 무료 재배포 가능(대가 요구·수정 판매 금지, 배포 형태 그대로). 원본 TTF를 `glyph_data/data/chosun_gs/chosun.ttf`에 수정 없이 넣었습니다. 조건과 출처: [LICENSE.md](glyph_data/data/chosun_gs/LICENSE.md). 폰트에서 뽑은 경로 데이터의 공개·상업 사용 가능 여부는 확인 필요.
- Tegaki: MIT. 이 저장소는 Tegaki 코드를 포함하지 않고 저장소 옆 폴더에서 실행합니다.
- hangul-writer(표준 획순 대조): MIT, [사본](glyph_data/data/references/hangul-writer.LICENSE). 화면의 roslib·qrcode: [roslib](hmi/static/vendor/roslib.LICENSE.txt), [qrcode](hmi/static/vendor/qrcode.LICENSE.txt).
- FrequencyWords(글자 고르기에 쓴 단어 빈도): CC BY-SA 4.0, 출처는 [ext_v2 결과](glyph_data/outputs/ext_v2/RESULTS.md).
- 초상화 모델(MediaPipe 등): [LICENSES.md](portrait/claude/LICENSES.md). 모델 파일은 저장소에 없습니다. 영→한 번역 모델(Argos)의 라이선스는 확인 필요.
