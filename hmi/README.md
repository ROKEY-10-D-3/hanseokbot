# hmi — 관람객 화면 + 관리자 창

체험 부스 노트북에서 띄우는 웹앱입니다. 관람객이 이름·문구를 고르면 로봇에 보내고,
구석의 관리자 버튼 → 비밀번호를 넣으면 **PyQt 관리자 창**이 자동으로 뜹니다. 관리(통계·로봇·복구·작업면·문구·기록)는 모두 이 창에서 합니다. 창이 켜져 있어도 문제가 없으면 관람객 화면은 그대로 쓸 수 있고, 로봇 오류·잠금·작업면 보정 중에만 막습니다.
로봇과는 `server.py` 안의 로봇 게이트웨이(`ros_gateway.py`, 12/18)로 통신합니다. 브라우저는 WebSocket `/ws/robot` 하나만 쓰고, 서버가 rclpy로 로봇 노드에 Action `/hanseokbot/write_job`(없으면 토픽)을 보냅니다. rosbridge·roslib은 더 쓰지 않습니다.

| 무엇 | 어디 | 누가 쓰나 |
|---|---|---|
| 관람객 화면 (웹) | `static/` + `server.py` | 관람객, 부스 담당 |
| 관리자 앱 (PyQt5 + rclpy) | `admin_qt/` ([README](admin_qt/README.md)) | 부스 담당·개발자 (비밀번호를 넣으면 자동으로 켜짐) |

**PyQt 관리자 앱은 웹에서 켜고 끕니다.** 비밀번호를 넣으면 `server.py`가 `python3 -m admin_qt --managed`를 띄우고,
첫 화면으로 돌아가면 끕니다. 새로고침해도 창은 그대로입니다. 탭을 닫거나 죽어 신호(5초마다 ping)가 15초 끊기면 서버가 끄고, 서버를 끄면 같이 꺼집니다(`admin_qt_launcher.py`).
**관리 기능은 PyQt 창에만 있습니다.** PC 한 대로 쓰므로 웹 관리자 페이지는 없습니다(2026-12-17 뺌). 2026-12-14 한때 PyQt를 지웠다가(그때 코드: 커밋 `01e5f09`) 과제 요구사항이라 다시 넣었습니다.

설계 원본: Notion "UI 초기 디자인". 조선궁서체 TTF는 `glyph_data/data/chosun_gs/chosun.ttf`에서 `fonts/`로 복사해 씁니다(아래 실행).

> **ROS2 쪽과 연결하는 사람은 [INTEGRATION.md](INTEGRATION.md)부터 보세요.** (토픽 표, 바꿀 값 위치, 체크리스트, 문제 해결)

## 실행

```bash
cd hmi
pip install -r requirements.txt          # 처음 한 번 (fastapi, uvicorn, websockets). 붓 초상화 패키지는 안 깔림(선택, 아래 '붓 초상화')
                                          # Ubuntu 24.04(Jazzy)는 대신: sudo apt install python3-fastapi python3-uvicorn python3-websockets
                                          # (apt의 pydantic 1.10·websockets 10.4에서도 동작)
cp ../glyph_data/data/chosun_gs/chosun.ttf fonts/ChosunGs.TTF   # 처음 한 번 (조선궁서체, 이 복사본은 커밋 안 함)
python3 server.py                         # → http://localhost:8000  (Chrome에서 열고 F11)
                                          # PyQt 앱이 ROS와 통신하려면 이 터미널에서 먼저 ROS·ws_dsr를 source (아래)
python3 server.py --admin-qt sim          # ROS 없이: PyQt 앱을 가짜 로봇으로 (화면 시험)
python3 server.py --admin-qt off          # PyQt 앱을 켜지 않음 (로봇 조작 없이 화면만)
```
- `--admin-qt ros`(기본)는 `server.py`를 띄운 파이썬으로 `python3 -m admin_qt --managed`를 실행합니다. 그래서 **server.py를 `source /opt/ros/jazzy/setup.bash && source ~/ws_cobot_pjt/ws_dsr/install/setup.bash && export ROS_DOMAIN_ID=70` 한 터미널에서** 띄워야 합니다. 안 하면 웹에 "관리자 창이 꺼져 있어요 … rclpy를 불러오지 못함"이 뜹니다. 다른 파이썬(예: venv의 서버 + 시스템 ROS)이면 `--admin-qt-python /usr/bin/python3`. 앱 출력은 `logs/admin_qt_proc.log`.
- 처음 실행하면 `hanseokbot.db`가 자동으로 생기고 `seed_data.json`의 초기 데이터(추천 문구 8개, K-스타 20명)가 들어갑니다.
- 실행 환경은 **ROS 2 Jazzy**(Ubuntu 24.04)입니다. 12/18부터 rosbridge는 필요 없습니다. `server.py --robot ros|sim|off`(기본 ros): ros는 rclpy로 로봇 노드와 통신하므로 **server.py를 `source /opt/ros/jazzy/setup.bash && source ~/ws_cobot_pjt/ws_dsr/install/setup.bash && export ROS_DOMAIN_ID=70` 한 터미널에서** 띄웁니다(**ws_dsr도 source해야** 관리자 `정지`가 두산 정지 서비스를 부를 수 있습니다). 연결 상태는 `/api/health`의 `robot_link`.
- 한 PC에서 서버·브라우저·로봇 노드를 모두 실행합니다. 서버 API에는 인증이 없으니 외부(`--host 0.0.0.0`)로 열지 마세요.
- **로봇 없이 확인**: ROS2가 없으면(맥북 등) `python3 server.py --robot sim`(서버 안에서 진짜 FSM + 가짜 로봇, 예전 `mock_rosbridge.py --fsm` 자리), ROS2가 있으면 `python3 tools/fake_robot.py` + `python3 server.py`. `tools/mock_rosbridge.py`는 12/18 지웠습니다(대신 `server.py --robot sim`, 고장 흉내는 `POST /api/sim/<키>`). 명령·자동 테스트·체크리스트는 **[TESTING.md](TESTING.md)**, 로봇과 합칠 때는 [INTEGRATION.md](INTEGRATION.md).
- **영→한 번역(오프라인)**: 부스 PC에서 인터넷 될 때 한 번 `bash tools/setup_translate.sh` (ctranslate2·sentencepiece 설치 + Argos 영→한 모델 약 100 MB를 `models/`에 받음, 커밋 안 함). 그 뒤로는 인터넷 없이 CPU로 번역합니다. 모델이 없으면 번역만 꺼지고 한국어 칸에 직접 쓰면 됩니다. 시험: `python3 translator.py "I love you, Tom" Tom=톰`
- 관리자 비밀번호: 기본 `admin`. 바꿀 때는 `static/js/config.local.js`(커밋 안 함, 아래 참고)
- PyQt 로봇 조작 창의 명령 기록은 `hmi/logs/admin_qt.log`(1 MB × 4개 순환), 앱 출력은 `hmi/logs/admin_qt_proc.log`에 남습니다(커밋 안 함, 위치는 `HANSEOKBOT_LOG_DIR`로 변경).

## 화면

| 화면 | 내용 |
|---|---|
| 첫 화면 | 名 내 이름 / 字 원하는 글자 / 星 K-스타 이름 / 畵 붓 초상화 카드 + 훈민정음 서문. 60초 무입력 시 처음으로 |
| 내 이름 | 한글 이름은 그대로, 영어 이름은 외래어 표기법 규칙으로 한글 변환(수정 가능) + 글자별 로마자 발음 |
| 원하는 글자 | 한글 입력, 또는 **영어로 쓰면 바로 아래 '한국어 (수정 가능)' 칸에 오프라인 번역**(이름 단어는 버튼으로 골라 소리대로: Tom → 톰, 대문자 이름은 미리 골라 둠). 로봇에는 한국어 칸 글자를 보냄. 한글은 숫자·기호를 입력 즉시 지움, 띄어쓰기 포함 최대 18칸 + 추천 문구 버튼(한글/발음/뜻). 추천 문구로 쓰면 작성 중·완성 화면에 속담+영어와 출처 줄(한국 속담 / 사자성어, `문구 관리`의 '종류'로 바꿈) · **🎲 아무거나**: 로봇이 쓸 수 있는 짧은 문구(18칸 이하, 글자 데이터·예외 검사 통과)를 무작위로 넣고 뜻을 보여 줌 (`js/hangul_stories.js`) |
| (입력 화면 공통) | 로봇 획 데이터에 없는 글자는 미리보기에서 빨간색 + '아직 쓸 수 없는 글자예요 · Not available yet: 꿀', 확인 버튼 비활성. 영어 이름은 한글로 바꾼 결과로 확인 |
| K-스타 이름 | 아이돌·캐릭터·드라마 탭, 그룹별 이름 버튼 |
| 붓 초상화 | ① 글·사진(한 페이지): 글(이름이나 짧은 글, 띄어쓰기 빼고 8글자. 비우면 그림만 종이 가운데)과 그리는 범위(얼굴만·어깨까지·옷깃까지, 또는 캐릭터·그림)를 정하면 오른쪽 종이에 그 범위·글 위치대로 실시간으로 보임. **웹캠 촬영**(기본, 누른 순간 떠 있던 그림 그대로·카운트다운 없음) 또는 **휴대폰 QR 업로드**(보조) ② 로봇이 그릴 획 그대로 미리보기·다시 찍기 → 그리기. 초상화(98 mm 정사각 = 여백 25 mm 안 세로 전체)는 종이 가운데(글이 2열이면 글 왼쪽에 붙임), 글은 오른쪽 끝에 세로로(칸 20 mm 고정 — 글씨 25 mm보다 작아 실기 확인 필요, 한 열 4자, 넘치면 어절 단위로 왼쪽에 다음 열(전통 세로쓰기, 오른쪽부터 읽음), 최대 2열, 덩어리 아래쪽 맞춤). 아래 '붓 초상화' 절 |
| 작성 중 | 타이머: 걸린 시간(일시정지는 뺌)과 이번에 실제로 쓴 빠르기로 어림한 남은 시간, 완성 화면에는 걸린 시간. 흐린 밑글씨 위에 로봇이 끝낸 **획**까지 먹색으로 채우고, 긋는 중인 획은 대략의 시간(획 속도 + 내리기·들기, 획이 끝날 때마다 보정)에 맞춰 시작점부터 그려 나감(붓의 실제 위치는 아님)(`/robot_detail` + `/api/text-preview`의 로봇 획, 12/15 #48. 못 받으면 `/write_progress` 글자 단위)과 붓 집기·정리 등 단계 안내, 로봇팔 라인아트 · 추천 문구가 아닌 글(이름·직접 입력·K-스타·초상화)이면 속담 자리에 **한글 이야기** 한 줄(한·영, 24개 중 무작위, 완성 화면에도) |
| 완성 | 작품 안내, 10초 뒤 처음으로 (`처음으로 · Home` 버튼으로 바로 이동 가능) |
| 끊긴 작업 (12/19) | 쓰는 중에 잠금(로봇 오류·경로 이탈·붓펜 낙하·통신 끊김 등)으로 멈춘 작업은 문제가 풀려 관람객 화면으로 돌아갈 때: 로봇이 그 작업을 아직 쓰는 중이면 **작성 중 화면에 다시 붙음**(잠금 전 진행 그대로), 잠긴 사이 끝났으면 **완성 화면**, 아니면 첫 화면 위에 `다시 하기 · Retry`(같은 주문을 새 종이에 처음부터 새로 보냄, 로봇은 주문 검사·펜 집기부터 다시) / `처음으로 · Home`. 고르지 않으면 3분 뒤 처음으로(`config.js` `RETRY_CHOICE_MS`, 관리자 창이 켜진 동안은 기다림). 이어 쓰기(끊긴 획부터)는 로봇 노드에 아직 없음 |
| 관리자 창이 켜진 동안 | 문제가 없으면 관람객이 평소처럼 쓰고, 왼쪽 아래에 `관리자 창 켜짐 · 닫기` 표시만 작게 보임. 로봇 오류·통신 끊김·잠금·작업면 보정 중이면 가운데 카드로 막고, 풀리면 저절로 다시 열림(오류를 거치지 않은 잠금은 카드의 `확인했어요`). 관리자 창의 `관람객 화면 보기`를 누르면 창이 정지 단추가 있는 작은 막대로 줄어듦. 막힌 중에 창을 닫으면 풀린 뒤 첫 화면으로(쓰던 작업이 끊겼으면 위 '끊긴 작업'), 오류면 이유와 할 일을 보여 줌. 쓰는 중에 관리자 창을 열어 보고 돌아와도 작성 중 화면 그대로(12/19 고침). 창이 안 켜지거나 비정상으로 꺼지면 이유 + `관리자 창 다시 열기` |
| PyQt 관리자 창 | 운영(정지·홈·펜·그리퍼·위치·복구·다시 연결·제어권) / 현황(붓펜 n/X·리셋·오늘 작성·통계) / 콘텐츠(추천 문구·K-스타·예외 글자) / 설정(작업면 보정·옵션·오프셋) / 기록·진단(사건·작성·잠금·명령·연결 점검). 자세한 것은 [admin_qt/README](admin_qt/README.md) |

- 종이는 **A5 가로(210×148 mm), 여백 2.5 cm(12/15 2 → 2.5 cm), 글자 칸 25 mm**(`config.js`의 `PAPER`, 로봇 `robot.yaml`과 같은 값)입니다. 한 장에 **6칸 × 3줄 = 최대 18칸(띄어쓰기 포함)**까지 씁니다.
- 화선지 미리보기(입력·작성 중·완성, PyQt 창)는 **가운데 정렬**입니다. 띄어쓰기(어절) 단위로 줄을 나누고 줄마다 가로 가운데, 줄 덩어리 전체를 세로 가운데에 놓습니다(줄 안 띄어쓰기는 반 칸, 긴 어절은 고르게 자름, 어절로 3줄을 넘으면 6칸씩 글자 단위). 규칙은 로봇 쪽 `ros2_ws/tools/paper_layout.py`이고, `js/paper.js`는 그걸 그대로 옮긴 것입니다(`tests/test_paper_js_matches_python.py`가 같은 문구로 좌표를 비교). 관리자 `로봇 조작`에서는 줄 띠·가운데선·칸 번호·치수까지 보입니다.
- 로봇 `write_text.py`의 기본 배치도 가운데 정렬이라(2026-12-14부터, 예전 방식은 `--align top_left`) 옵션 없이 쓰면 미리보기와 같은 자리에 씁니다. 로봇을 `--align top_left`로 돌릴 때는 `config.js` `PAPER.ALIGN`도 `'top_left'`로 바꿔 주세요.
- 화면은 1600×900 기준으로 만들고 창 크기에 맞춰 비율 그대로 확대·축소합니다(1366×768, 1920×1080, F11 모두 스크롤 없음).
- 입력 화면(내 이름·원하는 글자·K-스타) 오른쪽 위 `← 뒤로 · Back`(키보드 단축키 없음, 마우스·터치로만). 모든 화면 오른쪽 위 연한 ⚙ = 관리자(뒤로가기·30초 자동 닫힘).
- 붓펜 낙하·통신 끊김·로봇 오류·로봇 응답 없음(`config.js` `ROBOT_STATUS_STALE_MS`)·DB 서버 꺼짐(작성 타임아웃은 12/15부터 꺼짐, `WRITE_TIMEOUT_MS`·`PORTRAIT.TIMEOUT_MS`로 켤 수 있음) → 점검 잠금(비밀번호로만 통과, 새로고침해도 유지). 단, 로봇이 쉬는 동안 통신이 끊기거나 로봇 노드가 꺼진 잠금은 다시 연결되고 `대기`가 3초 이어지면 자동으로 풀림(INTEGRATION.md §5).
- 실제 로봇 모드가 아니면 화면 맨 위에 모드(가짜·가상·미지정)를 표시합니다. `run_hanseokbot.sh`가 `HANSEOKBOT_MODE`로 넘기며, `server.py`만 따로 켜면 `모드 미지정`입니다(직접 지정: `HANSEOKBOT_MODE=real python3 server.py`).
- DB 서버가 꺼진 사이 끝난 작업의 기록·붓펜 횟수는 브라우저에 쌓아 두었다가 서버가 살아나면 보냅니다.

로봇을 켜는 중이거나 껐다 켠 직후에는 「점검 중」 대신 「로봇을 준비하고 있어요」가 나옵니다. 조작을 막는 것은 같고, 90초 넘게 안 풀리면 「점검 중」으로 바뀝니다(`static/js/lock.js`).

## 붓 초상화

- **인물 사진 · 최대**는 한 사람 또는 여러 사람이 함께 찍힌 사진, **선화 · 최대**는 흰 바탕의 검은 선화용이다. 글을 비운 뒤 모드를 고르면 종이 여백 안에서 자동으로 회전하고 확대한다. 촬영 전 화면은 구도 확인용이다.
- **파일 선택** 또는 웹캠에서는 **그릴 영역 직접 선택**을 체크하면 드래그로 자를 수 있다. 휴대폰 QR에서는 휴대폰의 **보낼 영역 직접 선택**을 쓴다. 선택하지 않으면 전체를 사용한다. 확인 화면에서 **예상 PNG 저장**을 누르면 키오스크 브라우저가 감상 방향으로 `파일명_예상.png`를 내려받는다. 공용 PC에서는 다운로드 폴더에 그림이 남는다. **이대로 그리기**를 눌러야 작업을 보낸다.

- 실험 단추 **인물 정밀**은 한 사람의 얼굴 사진을 찍은 뒤 눈과 입 등 세부 선을 다시 계산한다. **원본 선화**는 배경이 밝은 흑백 선화를 여백까지 살려 그린다. 휴대폰에서 15 MB 이하 PNG를 선택하면 JPEG 재압축을 건너뛴다. 두 단추는 확인 화면에 붓펜 측정표 기반 예상 먹을 표시한다. 자세한 비교 방법은 [초상화 README](../portrait/README.md)에 있다. 아래 가는 선 표시 설명은 기존 모드 기준이다.

- 카메라 미리보기는 먹 그림, 「이렇게 그려 드릴게요」는 그 먹 그림을 로봇 획·붓 굵기로 바꾼 것이다(12/17). 둘이 비슷하도록 가장 가는 획(`ros2_ws/config/options.json` `portrait_min_mm`)을 붓 한계 가까이 내린다. 얼굴 맨 바깥선은 한 획으로 잇고 조금 두껍게 하며 미리보기에도 같이 그린다(관리자 창 설정 `portrait_outline`, 굵기는 `portrait/xdog_portrait.py` `FACE_OUTLINE_W`). 붓보다 가는 선은 관리자 창 설정 「붓보다 가는 선도 그리기」(`portrait_thin`)로 정한다. 켬 = 미리보기 굵기 그대로 보내고 확인 화면에도 그대로 보임(종이에서는 끊기거나 더 굵을 수 있음), 끔 = `portrait_min_mm`까지 굵게. 가는 선이 안 닿으면 「그림 가는 선 최소 깊이」(`portrait_depth_min`)로 가는 선만 더 누른다(획 수·이름은 그대로, 확인 화면 굵기에는 안 보임). 미리보기에서 획까지 만들면 한 장에 약 3초라 하지 않는다.
- 선화 방식 (기본 `ink` = **v22.10**, 12/17): `portrait/xdog_v22_10.py` — v22.9에서 눈동자를 사진에 보이는 홍채 영역만큼 채우고, 안광은 사진에 실제로 있는 밝은 점만 그 자리에 비운다(없으면 안 넣음). 앞머리 사이 눈썹은 미리보기에서도 큰 크기로 찾는다. 되돌리기 `HANSEOK_PORTRAIT=v22.9`. v22.9(`xdog_v22_9.py`)는 v22.8(`xdog_default.py`)에서 눈만 '찍기' 때 큰 사진으로 다시 계산하고, 눈 획은 `EYE_MM`까지 가늘게(`portrait_min_mm`이 더 작으면 그 값), 사진에 보이는 안광은 비워 둔다(미리보기의 눈은 v22.8 그대로). v22.8은 눈·코·입과 바깥 윤곽은 v22(`xdog_portrait.py`)처럼 사진에서 딴 먹 모양(XDoG)이고, 앞머리·이마 경계선·턱선·머릿결을 정리했다(`xdog_v22_8.py`). 머릿결과 앞머리 위쪽은 결 방향을 따라 만든 선이다. 이전 방식은 `HANSEOK_PORTRAIT=v22.8` 또는 `v22`로 서버를 켠다. 카메라 미리보기도 같은 방식이고 그릴 자리만 잘라 종이의 초상화 칸에 보인다(`POST /api/portrait/live`, 저장 안 함. 첫 그림 전에는 로딩, 얼굴이 안 보이면 안내). 모델 `selfie_multiclass_256x256.tflite`가 더 필요하다([portrait/README.md](../portrait/README.md) 「준비」). 그림 획 속도와 가장 가는 획은 `ros2_ws/config/options.json`의 `portrait_speed`·`portrait_min_mm`(관리자 앱에서 고침).
- 그리는 범위(글·사진 페이지 단추, 웹캠·휴대폰 공통): 얼굴만(기본)·어깨까지·옷깃까지 = 턱 아래로 얼굴 폭의 몇 배까지 담을지(`xdog_portrait.py` `REACH`). 사진이 거기서 끝나면 사진 끝까지다. 칸 크기는 같아서 넓게 담을수록 얼굴은 작아진다.
- 캐릭터·그림: 얼굴을 찾지 않고 그림의 선을 얼굴 모드와 같은 XDoG로 딴다(`xdog_portrait.py` `picture_lines()`, 값 `PIC_XDOG`·`PIC_DOT`, 12/17 어두운 면을 따던 방식에서 바꿈). 눈·코 같은 작은 검은 점은 채우고, 카메라에 들어 보인 사진·휴대폰 화면은 네모 테두리 안만 그린다. 넓은 검은 면은 테두리만 남기고(`FILL_MM`), 거울상으로 뒤집지 않는다. 검은 선이 없는 그림(연한 색·색면만)은 「선을 찾지 못했어요」로 거절한다. 실기로 그려 본 적은 아직 없다(12/17). 웹캠은 카메라 화면 전체를 고정 틀로 쓰고(자르지 않아 크기가 오락가락하지 않음) 최근 3장 다수결로 선 깜빡임을 줄인다. 찍으면 화면에 보인 먹 그림 그대로 획을 만든다(얼굴 모드와 같음). 맨 바깥 윤곽선 두껍게는 먹 그림에서 해서 미리보기에도 보인다(12/17).
- 변환: `portrait.py`가 `portrait/`의 선화(기본 `xdog_v22_10.py`, 위 줄)를 사진 한 장에 돌려 종이 mm 획으로 바꿉니다. (12/16 이전 '혼합' 방식 hybrid는 12/18 지움) CPU만으로 약 1초. 선 굵기는 1 px → 0.5 mm로 붓펜 측정표 범위(0.52~2.0 mm)에 맞춥니다.
- 준비(선택, 처음 한 번): [docs/SETUP.md](../docs/SETUP.md)의 붓 초상화 항목을 그대로 따릅니다(mediapipe는 `--no-deps`로, numpy 1.26.4를 지켜야 ROS·PyQt가 안 깨짐. 모델 파일 위치도 거기). QR은 python `qrcode`가 없어도 브라우저가 그림. 없으면 서버 시작 때 `붓 초상화: 쓸 수 없음 — 이유`가 나오고 화면은 찍기 버튼을 막습니다.
- 휴대폰 업로드: `server.py`가 업로드 전용 서버를 `0.0.0.0:8001`에 같이 띄웁니다(경로 `/p/<키>` GET·POST 둘뿐). 주소는 늘 같아서 휴대폰 페이지를 한 번 열어 두면 계속 보낼 수 있고(12/17), 키오스크가 사진을 기다릴 때만 받습니다. 키는 `hmi/.upload_key`(커밋 안 함)이고, 지우고 서버를 다시 켜면 주소가 바뀝니다. DB·관리자 API는 그대로 127.0.0.1에만 있습니다. 휴대폰과 PC가 같은 와이파이여야 하고, 방화벽이 8001을 막으면 `sudo ufw allow 8001/tcp`. QR 주소가 틀리면 `HANSEOKBOT_LAN_HOST=192.168.x.x python3 server.py`. 쓰지 않으려면 `--no-upload`(웹캠만).
- 웹캠: 브라우저가 `http://localhost`에서 카메라 권한을 한 번 묻습니다(허용). 카메라가 없으면 화면이 QR만 안내합니다.
- 원본 사진은 저장하지 않습니다. '이대로 그리기'를 누른 변환 결과(획 좌표·글)만 `hmi/portraits/`(커밋 안 함)에 남고, 로봇 쪽은 `ros2_ws/tools/draw_portrait.py`가 같은 파일을 그립니다(INTEGRATION.md §2-2).
- 글 방향·크기·초상화 위치는 `portrait.py` 위쪽 상수(`NAME_DIR` = `vertical`/`horizontal`, `NAME_CELL`, `NAME_MAX`, `NAME_MAX_LINES`)에서 바꿉니다.

## 폴더 구조

```
hmi/
├─ README.md            이 문서 (실행·구조)
├─ INTEGRATION.md       ROS2 통합 가이드 (토픽·바꿀 값·체크리스트·문제 해결)
├─ TESTING.md           로봇 없이 테스트하는 법 (server.py --robot sim·가짜 로봇·자동 테스트·체크리스트)
├─ requirements.txt
├─ server.py            FastAPI: 화면 파일 제공 + REST API + /ws/robot (python server.py --robot ros|sim|off)
├─ ros_gateway.py       로봇 게이트웨이 (12/18): 브라우저 ↔ rclpy 노드 hmi_gateway ↔ 로봇 노드 (Action write_job, 없으면 토픽)
├─ db.py                SQLite 테이블 생성·초기 데이터·쿼리
├─ portrait.py          붓 초상화: 사진 → 획(종이 mm) + 글 배치 (portrait/ 선화)
├─ portrait_api.py      붓 초상화: 세션·QR·웹캠 사진 API + 휴대폰 업로드 서버(:8001)
├─ labels.py          서버 값 → 화면 글자(모드·결과·잠금 사유). 웹 lock.js와 같아야 함(tests/test_labels_match_web.py)
├─ admin_qt_launcher.py  웹에서 관리자 비밀번호를 넣으면 PyQt 관리자 앱을 켜고, 첫 화면으로 돌아가면 끔
├─ translator.py        영→한 오프라인 번역 (Argos 모델 + ctranslate2, 이름은 소리대로) → /api/translate
├─ models/              번역 모델 (tools/setup_translate.sh가 받음, 커밋 안 함)
├─ seed_data.json       초기 데이터 (추천 문구·속담, K-스타 이름, 예외 글자)
├─ fonts/               ChosunGs.TTF 넣는 곳 (커밋 안 함)
├─ logs/               PyQt 로봇 조작 기록 admin_qt.log·admin_qt_proc.log (커밋 안 함)
├─ admin_qt/           PyQt 관리자 앱 (admin_qt/README.md)
│  ├─ app.py            창 (상태 줄·정지·조작 버튼·기록), links.py (rclpy 연결 / --sim), paper.py (A5 배치)
│  └─ tests/            pytest (ROS 없이, QT_QPA_PLATFORM=offscreen)
├─ tests/               pytest(게이트웨이·통신 이름·문구 검사·초상화·번역·기록, 웹 paper.js 배치 = 로봇 paper_layout.py 배치) + node 테스트 *.test.js
├─ tools/
│  ├─ fake_robot.py     가짜 로봇 노드 (rclpy) — 실제 ROS2 토픽으로 확인(server.py --robot ros와 같이). 관리자 명령·busy·가짜 정지 서비스(-p stop_service:=true)
│  ├─ setup_portrait.sh 초상화 모델 받기 (--check로 확인만)
│  └─ setup_translate.sh 번역 모델 받기 → models/
└─ static/              브라우저가 받는 파일
   ├─ index.html        화면 틀 (모든 화면·모달)
   ├─ available_chars.json  로봇이 쓸 수 있는 글자 (생성 파일, 위 '쓸 수 없는 글자 막기')
   ├─ blocked_chars.json    검사기 오류라 막는 글자 + 검토 글자 (생성 파일)
   ├─ layout.json       한 장에 쓸 칸 수 (생성 파일, ros2_ws/tools/export_layout.py)
   ├─ banned_words.json 금지어 (낱말이 똑같을 때만 막음)
   ├─ img/              로고
   ├─ vendor/           qrcode.js (라이선스 qrcode.LICENSE.txt)
   ├─ css/  base.css (공통·색·글꼴) / user.css (관람객) / admin.css (관리자)
   └─ js/
      ├─ config.js      ★ 설정값 모음 (GATEWAY_URL·종이/칸 크기·X·비밀번호·타임아웃. 통신 이름은 ros2_ws/tools/hmi_topics.py)
      ├─ config.local.example.js  운영 PC 전용 설정 예시 (config.local.js로 복사, 커밋 안 함)
      ├─ ui.js          공통 도우미 (화선지 그리기 호출, 토스트, 확인 창, 화면 비율)
      ├─ paper.js       A5 종이 미리보기 (mm 단위 SVG, 로봇 write_text.py와 같은 칸 배치·최대 칸 수)
      ├─ api.js         서버 REST 호출, 서버 꺼짐 감지
      ├─ ros.js         서버 게이트웨이 /ws/robot 연결·5초 재연결·작업 보내기·상태 받기 (12/18 전 rosbridge)
      ├─ hangul.js      영→한 변환, 로마자 발음, 입력 검사 (쓸 수 있는 글자·막을 글자·최대 칸)
      ├─ name_dict.js   영어 이름 예외 사전 (Stephen → 스티븐 …)
      ├─ translate.js   영→한 오프라인 번역 서버(/api/translate) 호출 + 이름 예외
      ├─ bilingual.js   "한국어 · English" 안내를 두 줄로 나눠 보여 줌
      ├─ hangul_stories.js  한글 이야기와 '아무거나' 무작위 문구
      ├─ brushlive.js   카메라 실시간 초상화 미리보기
      ├─ art_crop.js    그림 사진에서 그릴 부분만 잘라 보냄 (휴대폰·키오스크 공용)
      ├─ lock.js        점검 잠금 + 관리자 비밀번호 창
      ├─ app.js         시작·화면 전환·잠금 조건 연결
      └─ screens/       home, name, word, star, portrait(붓 초상화), writing(쓰기 흐름), done, admin(관리자 창 켜짐 표시)
```
통합 때 손볼 곳은 `TODO(통합)`으로 표시했습니다: `grep -rn "TODO(통합)" hmi`

## 쓸 수 없는 글자 막기 (세 겹)

입력 화면은 아래 세 가지를 모두 "아직 쓸 수 없는 글자예요"로 막고, 미리보기에서 그 글자를 빨간색으로 보여 줍니다.

| 무엇 | 파일 / 위치 | 만드는 법 | 지금 |
|---|---|---|---|
| ① 글자 데이터가 **없는** 글자 | `static/available_chars.json` (쓸 수 있는 글자 목록) | `cd glyph_data && python3 scripts/export_available_chars.py` | 파일의 `adopted`·`count` (12/18: smooth_v18, 772자) |
| ② 데이터는 있지만 **자동 검사기 오류**(획 수·방향 틀림) | `static/blocked_chars.json` | `cd glyph_data && python3 scripts/export_blocked_chars.py` (채택안의 검사 결과 CSV에서 `오류`만) | 파일의 `chars` (12/18 smooth_v18: 없음) |
| ③ 현장에서 관리자가 손으로 막는 글자 | DB (PyQt `콘텐츠 > 예외 글자`) | PyQt 창에서 추가·삭제 | 비어 있음 |

- ①②는 **채택안이 바뀔 때마다 두 스크립트를 같이 다시 실행**합니다(손으로 고치지 않음). 글자 데이터가 고쳐져 검사기 오류가 없어지면 ②에서 자동으로 빠집니다.
- ②의 파일에는 막지 않는 **검토 글자**(사람이 그림으로 봐야 하는 글자)를 `review`에 이유와 함께 적습니다(smooth_v18은 없음). 육안 확인 뒤 문제가 있으면 ③으로 막으세요.
- PyQt `예외 글자` 표에는 ③만 보입니다. ①②로 막힌 글자는 표에 없고 거기서 지울 수도 없습니다.
- **금지어 (12/18)**: `static/banned_words.json`의 `words`. 띄어쓰기로 나눈 **낱말이 똑같을 때만** 막습니다(「시발점」처럼 낱말 안에 든 것은 통과). 시연용으로 「바보」 하나만 들어 있고, 실제 목록은 팀이 정해 추가합니다. 화면은 「쓸 수 없는 낱말이 있어요」로 막습니다.
- **관리자 저장 검사 (12/18)**: PyQt에서 추천 문구·K-스타 이름을 저장할 때 서버가 ①②③ + 최대 칸 수 + 금지어를 같은 기준으로 봅니다. 걸리면 「저장하지 않았습니다 — 이유」가 뜹니다. 채택안·예외·금지어가 바뀐 뒤 이미 저장된 문구는 `GET /api/content/check`로 확인합니다(서버를 켤 때 로그에도 `[content]`로 나옴).
- 파일을 못 읽으면(없음·깨짐) 그 검사만 건너뜁니다. 이때는 로봇 노드가 `write_done(false)`로 거절해야 합니다.

## 데이터·백업
- PyQt 대시보드의 **시연 · 작성 기록 ON**(기본값)을 눌러 확인하면 **연습 · 작성 기록 OFF**로 바뀝니다. 다음 작업부터 적용되고 서버를 다시 켜도 유지됩니다. 연습은 작성 이력·통계에서 제외합니다. 붓펜 사용 횟수, 오류·복구·관리자 기록, 새로고침용 브라우저 임시 저장은 유지됩니다. 시연 전 ON을 확인하세요.
- 기록 탭(명령 기록 포함)의 **화면 초기화**는 해당 화면에서 이전 기록을 숨깁니다. 진행 중인 작성과 잠금은 계속 표시합니다. **이전 기록 보기**로 복원할 수 있고 원본 DB·파일·CSV는 유지됩니다.
- 작업 복원이나 진행 확인 뒤 로봇이 대기 상태로 돌아오고 3초 안에 완료·거절 신호가 없으면 **결과 미확인**으로 잠깁니다. 자동 재전송은 하지 않습니다. 관리자가 작품과 붓펜 사용 횟수를 확인한 뒤 복귀하세요. 기록에는 시간 초과로 분류하고 상세에 결과 미확인을 표시합니다.
- 서버도 입력을 검사합니다: 문구·K-스타 한글 이름·예외 글자는 완성형 한글과 띄어쓰기만, 작성 기록 `mode`는 name/word/star/portrait만(아니면 400).
- DB 파일: `hmi/hanseokbot.db` (커밋 금지). 백업은 서버를 끈 뒤 이 파일을 복사하거나, PyQt `기록` 탭에서 CSV를 받으세요.
- 초기화: 서버를 끄고 `hanseokbot.db*`를 지우면 다음 실행 때 `seed_data.json`으로 새로 만듭니다.
- 운영 중 문구 수정은 PyQt `콘텐츠` 탭에서 합니다(`seed_data.json`은 처음 한 번만 쓰임).
- 예전 초기 속담(내리사랑 등)이 들어 있는 DB는 서버를 켤 때 새 속담으로 자동으로 바뀝니다(`db.py`의 `PROVERB_FIXES`, 관리자가 직접 고친 문구는 건드리지 않음). 예전 DB에는 속담 '종류'(속담/사자성어) 칸도 자동으로 붙고, 가화만사성만 사자성어로 표시됩니다.
- 관리자 비밀번호는 운영 PC에서 `static/js/config.local.example.js`를 `config.local.js`로 복사해 바꿉니다(커밋 안 함, 없으면 기본값 `admin`). 저장소가 공개라 `config.js`에 적지 않습니다.
- 관리자 비밀번호 칸은 Chrome 비밀번호 저장·자동완성 창이 뜨지 않도록 `type="password"` 대신 CSS로 글자를 가립니다.

## 알려진 한계
- 영어 이름 변환은 철자 기반 추정 규칙이라 틀릴 수 있습니다(그래서 결과를 고칠 수 있게 했습니다). 자주 틀리는 이름은 `static/js/name_dict.js`에 한 줄씩 추가하세요.
- 로마자 발음은 글자 단위 표기입니다(연음·자음동화 미반영). 추천 문구는 DB에 적힌 발음을 그대로 씁니다.
- 첫 화면 붓글씨 한자(Ma Shan Zheng)와 Noto Sans KR은 Google Fonts라 인터넷이 없으면 대체 글꼴로 보입니다(기능 영향 없음).
