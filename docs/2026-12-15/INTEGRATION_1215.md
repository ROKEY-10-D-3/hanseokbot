# 12/15 통합 브랜치 안내 — `feat/sbh-1215-integration`

> **main이 아니에요.** 오늘(12/15) 따로 있던 브랜치 3개를 합쳐 보고 QA에서 나온 문제를 고친 **시험용 통합 브랜치**예요.
> main에 넣을지는 PR에서 정해 주세요.

## 1. 이 브랜치에 들어 있는 것

`origin/main`(a3211af, 여백 25 #24와 기울여 잡기 기본 #25 포함) 위에 아래 순서로 합쳤어요.

| 순서 | 합친 것 | 원래 브랜치 | 내용 |
|---|---|---|---|
| ① | 붓 초상화 | `claude/project-thread-6pwoqp` (d5fc13d) | 첫 화면 4번째 메뉴 `畵 붓 초상화`<br>웹캠·휴대폰 QR 사진 → 붓 선화 + 오른쪽 세로 글(최대 8자)<br>로봇 그리기 `ros2_ws/tools/draw_portrait.py` |
| ② | PyQt 관리자 앱 복귀 | `feat/sbh-admin-qt-1214` (27d7ba4, PR #23은 닫힌 상태) | 웹 관리자 페이지에 들어가면 PyQt 창이 켜지고, 나가면 꺼짐<br>로봇 조작은 PyQt 창 하나(웹 로봇 조작 제거) |
| ③ | 영→한 번역 | `claude/project-thread-dk2cqr` (fd2c49b) | `원하는 글자`에 영어로 쓰면 오프라인 번역(이름은 소리대로) |
| ④ | QA 수정 3개 | (이 브랜치에서 새로) | 아래 §3 |

## 2. 실행해 보기

### 처음 한 번 준비

```bash
cd ~/hanseokbot          # 이 브랜치를 받은 폴더
git fetch origin && git switch feat/sbh-1215-integration

# 붓 초상화: 파이썬 패키지 + MediaPipe 모델 3개 (커밋 안 함, portrait/claude/models/)
pip install opencv-contrib-python mediapipe qrcode          # 가상환경 권장
mkdir -p portrait/claude/models && cd portrait/claude/models
U=https://storage.googleapis.com/mediapipe-models
curl -fLo face_landmarker.task           $U/face_landmarker/face_landmarker/float16/latest/face_landmarker.task
curl -fLo selfie_segmenter.tflite        $U/image_segmenter/selfie_segmenter/float16/latest/selfie_segmenter.tflite
curl -fLo selfie_multiclass_256x256.tflite $U/image_segmenter/selfie_multiclass_256x256/float32/latest/selfie_multiclass_256x256.tflite
cd ~/hanseokbot

# 영→한 번역: 라이브러리 + 모델(약 115 MB, hmi/models/, 커밋 안 함)
cd hmi && bash tools/setup_translate.sh && cd ..

# 화면 글꼴(있으면): ChosunGs.TTF → hmi/fonts/ (커밋 안 함)
```

> Ubuntu 24.04 시스템 파이썬에 mediapipe를 깔면 numpy 2가 같이 들어와 시스템 matplotlib과 부딪힐 수 있어요.
> 가상환경(`python3 -m venv --system-site-packages`)을 쓰고, 그 안에 `matplotlib`도 같이 설치하세요.

### 화면만 보기 (로봇 없이)

```bash
# 터미널 1: rosbridge
source /opt/ros/jazzy/setup.bash
ros2 launch rosbridge_server rosbridge_websocket_launch.xml

# 터미널 2: 가짜 로봇 (글씨·초상화 진행률을 흉내)
source /opt/ros/jazzy/setup.bash
cd hmi && python3 tools/fake_robot.py --ros-args -p stroke_sec:=0.2

# 터미널 3: 화면 서버 (관리자 PyQt 창은 가짜 로봇 모드)
cd hmi && python3 server.py --admin-qt sim
#  (가상환경 파이썬으로 띄우면 PyQt는 시스템 파이썬으로: --admin-qt-python /usr/bin/python3)
```

- 브라우저: **http://localhost:8000**
  - 웹캠은 localhost라 바로 허용돼요.
  - 관리자: 오른쪽 위 톱니바퀴 → 비밀번호 `admin`
- 휴대폰 업로드: 같은 와이파이에서 화면의 QR(포트 8001)로 올려요.
  - 주소가 틀리면 `HANSEOKBOT_LAN_HOST=192.168.x.x python3 server.py …`로 띄우세요.

### 로봇 연결해서 (관리자 PyQt 창이 실제 ROS로)

```bash
source /opt/ros/jazzy/setup.bash && source ~/ws_cobot_pjt/ws_dsr/install/setup.bash
cd hmi && python3 server.py          # 기본 --admin-qt ros
```

## 3. 이 브랜치에서 새로 고친 것 (12/15 QA)

| 커밋 | 무엇 | 왜 |
|---|---|---|
| `fix(portrait)` | 초상화 작업 파일 `hmi/portraits/*.json`은 **"이대로 그리기"를 누른 사진만** 남김<br>새 API `POST /api/portrait/sessions/{token}/draw` | 예전에는 사진을 변환할 때마다 저장해서 다시 찍은 사진과 그만둔 사진의 얼굴 선화도 쌓였음 |
| `style(admin_qt)` | PyQt 관리자 창 디자인: 웹 관리자와 같은 색, 머리줄, 상태 카드, 버튼 카드<br>동작은 그대로 | "너무 밋밋하다"는 의견 |
| `fix(translate)` | 번역 품질: 마침표를 붙여 번역, 반복 막기, 이름 처리 순서 바꿈, 자주 쓰는 문구 사전 `PHRASES` | 짧은 문구가 엉뚱하게 번역됨<br>예: Thank you → "이름", Congratulations → "모든 사진 보기", Tom loves Anna → "톰 사 애나", Emma and Liam → "리엄" 60번 반복 |
| `feat(admin_qt)` 작업면 보정 패널 | PyQt 창에 보정 상태(측정 시각·가운데 높이·기울기·평면 오차·여백) + 버튼 2개<br>① 높이 확인(`calibrate.py check`, 5곳을 종이 위 2 mm로, 점마다 **계속 ▶**)<br>② 가운데 높이 다시 재기(`workspace --heights 1`)<br>보정은 임시 복사본에 저장되게 돌리고, 끝나면 이전 → 새 값을 보여 주고 **저장을 누를 때만** 실제 `workspace.json`에 반영(이전 값은 `config/history/`)<br>관람객 작업 중·다른 동작 중·sim 모드·작업면을 한 번도 안 쟀으면 버튼 꺼짐. 정지(Esc)는 보정을 바로 끝냄 | 터미널 없이 종이 높이 확인·재측정 (기준점 잡기·zero·붓펜 길이는 사람 입력이 필요해 터미널 유지) |
| `feat(admin_qt)` 탭 개편·복구·진단 | PyQt 창을 **운영 / 복구 / 작업면 보정 / 진단** 탭으로 나눔. 정지·상태 카드는 모든 탭에서 보임<br>**두산 로봇 상태**(대기·보호정지·서보 꺼짐·비상정지…), 모드, 손끝 위치를 1초마다 읽어 카드에 표시. 보호정지면 '복구 ⚠'<br>**복구 탭**: 두산 알람 목록(앱 켜기 전 마지막 알람 포함) → 보호정지 해제 / 서보 켜기(`SetRobotControl` 2/3, 상태에 맞는 것만 켜짐) → 위로 → 홈. 비상정지는 앱으로 풀지 않고 펜던트 안내<br>**진단 탭**: 웹 서버·rosbridge 포트, 로봇 노드 구독, 상태 수신, 두산 드라이버·정지 서비스, 기록 폴더 열기, 코드 버전<br>디자인 다듬음(작은 정지 버튼, 알약 탭, 지금 눌러야 할 버튼만 청록) | 멈췄을 때 원인을 보러, 흔한 보호정지를 풀러 펜던트에 가는 일을 줄이려고. 조그·시험 쓰기·속도 조절은 위험 대비 이득이 작아 넣지 않음 |
| `feat(hmi)` 관리자 사진 | 웹 관리자 옆 메뉴와 PyQt 머리줄의 '書' → 한석봇 사진 | 요청 |
| `fix(admin_qt)` PyQt 미리보기 여백 | PyQt A5 미리보기가 `static/layout.json`(로봇 설정) 값을 읽음 | 여백 25로 바꿨는데 PyQt만 20으로 보이던 통합 문제 |
| `fix(admin_qt)` 통합 버그 | 서버가 PyQt 앱을 띄울 때 cv2가 넣은 Qt 플러그인 경로 환경변수를 빼고 넘김 | 초상화(cv2)와 PyQt를 합치면 관리자 진입 때 PyQt 창이 바로 죽음("Could not load the Qt platform plugin xcb", 코드 -6). 따로 시험할 때는 안 보이던 문제 |
| `feat(portrait)` 초상화 글 칸 번역 | 영어 문장은 뜻으로 번역하고 이름만 소리대로(원하는 글자 화면과 같은 `/api/translate`)<br>예: `I love you, Tom` → 톰 사랑해요 · `Michael Jackson` → 마이클 잭슨 · `Happy Birthday` → 생일 축하해요<br>흔한 문장부호(, ! ? ')도 받음. 번역기가 없으면 예전처럼 소리대로 | 예전에는 영어를 무조건 소리대로 바꿈(`I love you` → "이 로브 유") |
| `feat(hmi)` 화면 다듬기 | ① 여백 점선을 진하고 굵게<br>② "한국어 · English" 안내문은 한국어 아래 줄에 영어(짧은 것은 한 줄 그대로, `js/bilingual.js`)<br>③ 붓 초상화 카메라를 켜는 동안 종이 테두리·그림자가 둥근 모서리 밖으로 비치던 선 없앰<br>④ 웹캠 미리보기를 원본 영상 대신 **실시간 붓 먹선 그림**으로(`js/brushlive.js`, 브라우저에서 XDoG 계산, 480px) | 사용 후기 (12/15)<br>※ ④는 '이런 느낌' 미리보기예요. 로봇이 그릴 그림은 지금처럼 찍은 사진을 서버가 바꾼 것 |

번역 고친 뒤 예시: `Thank you` → 감사합니다 · `Never give up` → 포기하지 마세요 · `Tom loves Anna` → 톰은 애나를 좋아합니다 · `Happy birthday, Sarah` → 세라 생일 축하해요 · `Emma and Liam` → 에마와 리엄

## 4. 합칠 때 푼 충돌 (같은 걸 main에서 다시 합칠 때 참고)

| 단계 | 파일 | 푼 방법 |
|---|---|---|
| ① 초상화 | `robot.yaml`, `paper_layout.py`, `test_paper_layout.py`, `config.js`, `paper.js` | 둘 다 여백 25 → **main 쪽**(주석·검사가 맞음) |
| | `ros2_ws/README.md` | main의 write_text 설명 + 초상화 `draw_portrait.py` 줄 |
| | `hmi/README.md`, `INTEGRATION.md` | 같은 내용이라 main 쪽(초상화의 160×98 설명만 살림) |
| ② PyQt | `hmi/server.py` | 초상화의 두 서버(8000 + 휴대폰 8001, `--upload-port`·`--no-upload`)와 PyQt의 `--admin-qt`·`--admin-qt-python`·`/api/admin-qt/*` **둘 다** |
| | `hmi/static/js/ros.js` | 웹 관리자 함수(`sendAdminCmd`·`callStop`·`probe`·`/admin_result`) 빼고 `sendPortrait`는 남김 |
| | `hmi/static/js/config.js` | `DRAW_PORTRAIT` 남기고 `ADMIN_CMD`·`ADMIN_RESULT` 뺌 |
| | README·INTEGRATION·TESTING | 두 쪽 모두(여백 25 기준) |
| | `docs/LIBRARY.html` | 손대지 않고 `python3 docs/make_library.py`로 다시 만듦 |
| ③ 번역 | `hmi/server.py` | `/api/translate` 블록 추가. 웹 로봇 조작 기록용 `RobotLogIn`은 ②에서 뺐으므로 다시 넣지 않음 |
| | README·INTEGRATION | 두 쪽 모두 |

## 5. 확인한 것 (12/15, ROS PC, 실제 로봇 미연결)

- **테스트:** `cd hmi && QT_QPA_PLATFORM=offscreen python3 -m pytest tests admin_qt/tests -q` → 55 passed
  - 30 skipped = Node.js가 없어 JS 배치 비교 테스트를 건너뜀
- **테스트:** `cd ros2_ws/tools && python3 -m pytest tests -q` → 114 passed
- **충돌 표시:** `<<<<<<<` 0개
- **화면(자동 브라우저):**
  - 첫 화면 카드 4개
  - 초상화: 이름 → 웹캠 3·2·1 → 미리보기 → 다시 찍기 → 휴대폰 업로드(0.8초 안에 PC 화면 바뀜) → 이대로 그리기 → 진행률 20/20 → 완성
  - JSON 1개, 사진 0개
  - 관리자 작업 기록 `붓 초상화 | 완료`
- **PyQt(sim):** 관리자 진입 → 켜짐, 나가기 → 꺼짐, 창 닫기 → 다시 열기, 탭 닫기 → 꺼짐
- **번역:** `I love you, Tom` → 톰 사랑해요
- **로봇 계획:** `draw_portrait.py <파일> --plan` 오류 없음, `write_text.py 홍길동 --plan` "여백 25 mm" 검사 통과
- **가상 로봇(에뮬레이터)** — 통합 전 각 브랜치에서 확인:
  - 초상화 허공 그리기(`--hover-mm 30`) 20/20 완료, 알람 없음
  - PyQt 정지 버튼으로 움직이던 로봇이 멈춤

## 6. 아직 남은 것 (실기)

- [ ] 실기 허공 → 종이: `write_text.py 홍길동`(여백 25 mm 자로 재기), `draw_portrait.py <파일> --hover-mm 30` → 종이
- [ ] **초상화 시간 추정 맞추기:** 화면은 "약 2분"인데 가상 로봇 실측은 **약 14분**(획 13 + 글 7자)
  - 추정식(`portrait/claude/vectorize.py stats`)에 글자 시간이 빠져 있고, 이동·펜 오르내림 값이 가정치예요.
- [ ] 로봇 노드가 `/TEMP_draw_portrait`를 받아 `draw_portrait.plan()/run()`을 부르게 연결(아직 없음)
- [ ] 토픽 이름 `TEMP_` 확정(INTEGRATION.md §2)
- [ ] 관리자 "사용 종료 / 사용 시작" 화면(제안 단계, 아직 없음)
- [ ] 복구 탭 실기 확인: 에뮬레이터는 알람 3210 뒤에도 '대기'로 남아 보호정지 해제는 시뮬레이션으로만 확인. 실기에서 보호정지 → '보호정지 해제'가 펜던트 없이 되는지 확인
- [ ] 작업면 보정 패널 실기 확인: 높이 확인(2 mm) → 가운데 높이 다시 재기 → 저장/저장 안 함 (가상 로봇은 종이가 없어 접촉 실패 경로만 확인)
