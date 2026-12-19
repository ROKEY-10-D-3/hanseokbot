<div align="center">

<img src="hmi/static/img/hanseokbot_logo.jpg" width="120" alt="한석봇 로고">

# 한석봇 (HANSEOKBOT)

**21세기 디지털 서예가, 한석봇**

한글 문구를 입력하면 협동로봇이 붓펜으로 궁서체 글씨를 써 주고, 사진을 찍으면 붓 초상화를 그려 줍니다.

![ROS 2 Jazzy](https://img.shields.io/badge/ROS_2-Jazzy-22314E?logo=ros&logoColor=white) ![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white) ![Doosan M0609](https://img.shields.io/badge/Doosan-M0609-B82E2E) ![OnRobot RG2](https://img.shields.io/badge/OnRobot-RG2-1F7A72)

[문서 사이트](https://rokey-10-d-3.github.io/hanseokbot/docs/) · [실행](#실행) · [설치](docs/SETUP.md) · [진행 상황](docs/STATUS.md) · [트러블슈팅](docs/TROUBLESHOOTING_INDEX.md) · [개발 규칙](docs/CONTRIBUTING.md)

<img src="docs/img/real_writing.jpg" width="620" alt="로봇이 종이에 붓펜으로 쓴 '사랑해 대한민국'">

*로봇이 A5 종이에 쓴 글씨 (2026-12-14 실기)*

</div>

## 화면

| 첫 화면 | 원하는 글자 쓰기 | 쓰는 중 |
|:---:|:---:|:---:|
| <img src="docs/img/screen_home.png" alt="메뉴 네 개가 있는 첫 화면"> | <img src="docs/img/screen_word.png" alt="문구를 넣고 종이 배치를 미리 보는 화면"> | <img src="docs/img/screen_writing.png" alt="로봇이 쓰는 동안의 화면"> |
| 이름·원하는 글자·K-스타·붓 초상화 | 종이에 놓일 자리와 발음·뜻을 미리 봄 | 걸린 시간과 진행률을 보여 줌 |

## 주문부터 완성까지

![주문, 획 준비, 궤적 변환, 붓펜 집기, 쓰기, 꽂기로 이어지는 순서도](docs/2026-12-17/img/flow_F0.png)

## 어떻게 쓰나

폰트에는 획순도 굵기도 누르는 힘도 없습니다. 그래서 아래 네 가지를 따로 만들어 합칩니다.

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

![폰트 글자에 획순을 붙이고 검사해 획 데이터로 저장하는 순서도](docs/2026-12-17/img/flow_F2.png)

## 실행

처음 쓰는 PC라면 [설치와 실행 전 점검](docs/SETUP.md)을 먼저 합니다.

```bash
git checkout main && git pull                           # 저장소 폴더에서, 최신 main
scripts/run_hanseokbot.sh                               # 기본 = mode:=real. 붓펜을 쥐고 있으면 켜자마자 들고 홈으로 움직임. 실제 로봇 + 관람객 화면 전체 화면 (비상정지 버튼 옆에 사람이 있을 때만)
scripts/run_hanseokbot.sh mode:=real kiosk:=false       # 전체 화면 없이 (브라우저는 직접 열기)
scripts/run_hanseokbot.sh mode:=virtual domain:=99      # 두산 에뮬레이터(가상 로봇)
scripts/run_hanseokbot.sh mode:=fake domain:=99         # 로봇 없이 (가짜 로봇 동작, 화면 시험)
```

끄기: 실행한 터미널에서 Ctrl+C 한 번. 창을 닫아 버렸거나 '이미 켜져 있습니다'가 나오면 `scripts/stop_hanseokbot.sh`

ROS 2 패키지로도 실행할 수 있습니다: `cd ros2_ws && colcon build --symlink-install && source install/setup.bash` 뒤 `ros2 launch hanseokbot hanseokbot.launch.py mode:=fake domain:=99` (자세히: [ros2_ws/README.md](ros2_ws/README.md#ros-2-패키지-2026-12-18))

켜지는 것(순서대로):
1. 두산 드라이버 + RG2 (`m0609_rg2_bringup`, real·virtual만). 꺼지면 전체 종료
2. 웹 서버 `hmi/server.py` (:8000) — 화면 + 로봇 게이트웨이(`hmi/ros_gateway.py`, rclpy 노드 `hmi_gateway`). 죽으면 2초 뒤 다시. 12/18부터 rosbridge·rosapi는 띄우지 않음
3. 로봇 노드 `hanseokbot_node` — real·virtual은 드라이버가 **실제로 답하고 로봇이 대기 상태인 것을 확인한 뒤**(`driver_probe.py`, 최대 `driver_timeout:=`초), fake는 바로(가짜 로봇). 죽어도 다시 안 띄움
4. 키오스크(전체 화면) 브라우저: mode real은 기본으로 켬, fake·virtual은 `kiosk:=true`일 때만. 기본 chromium(`browser:=`), 없으면 경고만 내고 건너뜀

- **관람객 화면:** http://localhost:8000
- **PyQt 관리자 앱:** 웹 화면 구석의 관리자 버튼 → 비밀번호(기본 `admin`, 바꾸기는 [hmi/README.md](hmi/README.md)) → 서버가 PyQt 창을 **자동으로** 켭니다. `나가기`를 누르면 꺼지고, `관람객 화면 보기`는 작은 막대로 줄입니다. 문제가 없으면 켠 채로도 주문을 받습니다. 직접 켤 일은 보통 없습니다([hmi/admin_qt/README.md](hmi/admin_qt/README.md)).
- 자세한 것: [ros2_ws/README.md](ros2_ws/README.md) "로봇 노드", [hmi/README.md](hmi/README.md)

## 구성
- 로봇: 두산 M0609, OnRobot RG2 그리퍼, 카트리지식 붓펜 (거치대에서 그리퍼가 기울여 깊게 잡아 씀, 쓸 때마다 뽑고 꽂음)
- 소프트웨어: ROS 2 (doosan-robot2 / dsr_control2), Python, Tegaki(폰트 → 획 데이터)

## 저장소 구조
```
README.md     이 문서 — 프로젝트 개요, 실행, 구조
AGENTS.md     LLM 에이전트 작업 지침
glyph_data/   글자 데이터 (오프라인): 폰트 → 획 위치·굵기·순서 → glyph_db
brush_lut/    붓펜 측정 (오프라인): 누름 깊이 ↔ 굵기 측정표(LUT)
ros2_ws/      로봇 실행 (ROS 2): 궤적 계획, 작업 진행·예외, 그리퍼·안전
portrait/     붓 초상화: 사진 → 로봇이 그릴 획
hmi/          관람객 화면 (웹앱, server.py의 로봇 게이트웨이로 로봇과 통신) + PyQt 관리자 앱 (admin_qt/)
docs/         설치(SETUP), 개발 규칙(CONTRIBUTING), 아키텍처, 순서도, 트러블슈팅, 발표 자료
```
각 폴더의 README에 무엇을 넣는지 적어 두었습니다. 로봇 브링업 단축 명령(`sod`, `sodvir`, `sodreal`)은 [ros2_ws/README.md](ros2_ws/README.md#실행-단축-명령-sod--sodvir--sodreal). 세부 구조는 작업하면서 그 폴더 안에서 정합니다.

**[진행 상황과 다음 작업](docs/STATUS.md)** · **[프로젝트 허브](docs/index.html)** · **[문서 모음](docs/LIBRARY.html)**

## 역할 분담 (2026-12-11 정함)
| 역할 | 담당 | 구역 | 주요 일 |
|---|---|---|---|
| A. 글자 데이터 | 정제경 | `glyph_data/` | 시연 글자 확정([상태](glyph_data/docs/DEMO_GLYPHS.md)), 채택 glyphData(= glyph_db, `glyph_data/data/adopted.json`) 관리 |
| B. 보정·측정 | 정성윤 | `brush_lut/`, `ros2_ws`(보정) | 작업 영역·붓 끝 0점·TCP 측정, 깊이↔굵기 측정표 |
| C. 로봇 실행 | 박수형 | `ros2_ws/` | 인터페이스, 궤적 생성, FSM·재개, 예외 4종 |
| D. HMI·발표 | 손병현 | `hmi/`, `docs/` | 관람객 웹앱·PyQt 관리자 앱, 로봇 게이트웨이 연결(12/18 전 rosbridge), 발표 자료 |

주고받는 것: A→C 채택 glyphData(= glyph_db), B→C `workspace.json`·LUT, C↔D 로봇 상태·주문(12/18부터 `hmi/server.py` 게이트웨이가 rclpy로 토픽·관리자 서비스·작업 Action을 주고받음).

## 프로젝트
- **서비스명:** 한석봇 (HANSEOKBOT)
- **프로젝트명:** 협동로봇 기반 맞춤형 한글 서예 작품 자동 제작 시스템
- **기술명:** 붓 특성 모델링 및 3차원 궤적 생성 기반 한글 서예 로봇 시스템
- **영문명:** *Robotic Hangul Calligraphy System Based on Brush Modeling and 3D Trajectory Planning*

사용자가 입력한 한글 문구를 **조선궁서체 모양 그대로, 올바른 획순으로, 굵기가 변하는 붓펜 글씨로** 종이에 쓰는 협동로봇 시스템입니다.
DOOSAN ROKEY 협동로봇 프로젝트(1주, 팀 D-3)의 결과물입니다.

## 알려진 한계
- 관리자 비밀번호(기본 `admin`)는 **브라우저 화면 안에서만** 비교합니다(`hmi/static/js/config.js` `ADMIN_PASSWORD`, 운영 PC는 `config.local.js`로 바꿈). 서버 API에는 인증이 없어 보안 장치가 아니라 관람객 오조작 방지용입니다. 그래서 `hmi/server.py`는 기본으로 이 PC(127.0.0.1)에서만 열고, 휴대폰 사진 올리기용 업로드 앱(`/p/<키>`)만 같은 와이파이에 엽니다.

## 라이선스·자료
- 조선궁서체(조선일보사): 무료·상업 사용 가능, 무료 재배포 가능(대가 요구·수정 판매 금지, 배포 형태 그대로). 원본 TTF를 `glyph_data/data/chosun_gs/chosun.ttf`에 수정 없이 넣었습니다. 조건과 출처: [LICENSE.md](glyph_data/data/chosun_gs/LICENSE.md). 폰트에서 뽑은 경로 데이터의 공개·상업 사용 가능 여부는 확인 필요.
- Tegaki: MIT. 이 저장소는 Tegaki 코드를 포함하지 않고 저장소 옆 폴더에서 실행합니다.
- hangul-writer(표준 획순 대조): MIT, [사본](glyph_data/data/references/hangul-writer.LICENSE). 화면의 qrcode: [qrcode](hmi/static/vendor/qrcode.LICENSE.txt).
- FrequencyWords(글자 고르기에 쓴 단어 빈도): CC BY-SA 4.0, 출처는 [ext_v2 결과](glyph_data/outputs/ext_v2/RESULTS.md).
- 초상화 모델(MediaPipe 등): [LICENSES.md](portrait/LICENSES.md). 모델 파일은 저장소에 없습니다. 영→한 번역 모델(Argos)의 라이선스는 확인 필요.
