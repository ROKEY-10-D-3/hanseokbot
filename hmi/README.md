# hmi — 관람객 화면 + 관리자 페이지

체험 부스 노트북에서 띄우는 웹앱입니다. 관람객이 이름·문구를 고르면 로봇에 보내고,
구석의 관리자 버튼 → 비밀번호로 관리자 페이지(상태·기록·문구 관리)에 들어갑니다.
로봇과는 rosbridge로 통신하며, ROS 빌드와는 따로 실행합니다.

설계 원본: Notion "UI 초기 디자인". 조선궁서체 TTF는 저장소에 없으므로 직접 넣어야 합니다.

> **ROS2 쪽과 연결하는 사람은 [INTEGRATION.md](INTEGRATION.md)부터 보세요.** (토픽 표, 바꿀 값 위치, 체크리스트, 문제 해결)

## 실행

```bash
cd hmi
pip install -r requirements.txt          # 처음 한 번 (fastapi, uvicorn, websockets)
                                          # Ubuntu 24.04(Jazzy)는 대신: sudo apt install python3-fastapi python3-uvicorn python3-websockets
cp <어딘가>/ChosunGs.TTF fonts/           # 처음 한 번 (조선궁서체, 커밋 금지)
python3 server.py                         # → http://localhost:8000  (Chrome에서 열고 F11)
```
- 처음 실행하면 `hanseokbot.db`가 자동으로 생기고 `seed_data.json`의 초기 데이터(추천 문구 8개, K-스타 20명)가 들어갑니다.
- 실행 환경은 **ROS 2 Jazzy**(Ubuntu 24.04)입니다. 로봇 통신을 위해 rosbridge가 켜져 있어야 합니다:
  `sudo apt install ros-jazzy-rosbridge-suite` (처음 한 번) → `source /opt/ros/jazzy/setup.bash && export ROS_DOMAIN_ID=70` → `ros2 launch rosbridge_server rosbridge_websocket_launch.xml`
- 한 PC에서 rosbridge·서버·브라우저를 모두 실행합니다. 서버 API에는 인증이 없으니 외부(`--host 0.0.0.0`)로 열지 마세요.
- **로봇 없이 확인**: ROS2가 있으면 `python3 tools/fake_robot.py`, ROS2가 없으면(맥북 등) `python3 tools/mock_rosbridge.py`. 자세한 건 [INTEGRATION.md §3](INTEGRATION.md#3-실행-방법).
- 관리자 비밀번호: `admin` (`static/js/config.js`에서 변경)

## 화면

| 화면 | 내용 |
|---|---|
| 첫 화면 | 名 내 이름 / 字 원하는 글자 / 星 K-스타 이름 카드 + 훈민정음 서문. 60초 무입력 시 처음으로 |
| 내 이름 | 한글 이름은 그대로, 영어 이름은 외래어 표기법 규칙으로 한글 변환(수정 가능) + 글자별 로마자 발음 |
| 원하는 글자 | 한글만 입력(영어·숫자·기호는 입력 즉시 지움) + 추천 문구 버튼(한글/발음/뜻). 추천 문구로 쓰면 작성 중 화면에 속담+영어 |
| (입력 화면 공통) | 로봇 획 데이터에 없는 글자는 미리보기에서 빨간색 + '아직 쓸 수 없는 글자예요 · Not available yet: 꿀', 확인 버튼 비활성. 영어 이름은 한글로 바꾼 결과로 확인 |
| K-스타 이름 | 아이돌·캐릭터·드라마 탭, 그룹별 이름 버튼 |
| 작성 중 | 흐린 밑글씨 위에 로봇 진행률(`/write_progress`)만큼 먹색으로 채움, 로봇팔 라인아트 |
| 완성 | 작품 안내, 10초 뒤 처음으로 (`처음으로 · Home` 버튼으로 바로 이동 가능) |
| 관리자 | 대시보드(붓펜 n/X·ROS 연결·오늘 작성), 작업 기록(작성·오류, CSV), 문구 관리(DB 편집), 사용자 모드 복귀 |

- 화면은 1600×900 기준으로 만들고 창 크기에 맞춰 비율 그대로 확대·축소합니다(1366×768, 1920×1080, F11 모두 스크롤 없음).
- 입력 화면(내 이름·원하는 글자·K-스타) 오른쪽 위 `← 뒤로 · Back`, Enter = 확인, Esc = 처음으로. 모든 화면 오른쪽 위 연한 ⚙ = 관리자(뒤로가기·30초 자동 닫힘).
- 붓펜 낙하·통신 끊김·타임아웃·로봇 오류·DB 서버 꺼짐 → 점검 잠금(비밀번호로만 통과, 새로고침해도 유지).

## 폴더 구조

```
hmi/
├─ README.md            이 문서 (실행·구조)
├─ INTEGRATION.md       ROS2 통합 가이드 (토픽·바꿀 값·체크리스트·문제 해결)
├─ requirements.txt
├─ server.py            FastAPI: 화면 파일 제공 + REST API (python server.py)
├─ db.py                SQLite 테이블 생성·초기 데이터·쿼리
├─ seed_data.json       초기 데이터 (추천 문구·속담, K-스타 이름, 예외 글자)
├─ fonts/               ChosunGs.TTF 넣는 곳 (커밋 안 함)
├─ tools/
│  ├─ fake_robot.py     가짜 로봇 노드 (rclpy) — 실제 ROS2 + rosbridge로 확인
│  └─ mock_rosbridge.py 가짜 rosbridge + 가짜 로봇 — ROS2 없이 확인
└─ static/              브라우저가 받는 파일
   ├─ index.html        화면 틀 (모든 화면·모달)
   ├─ available_chars.json  로봇이 쓸 수 있는 한글 목록 (자동 생성, 직접 고치지 않음 — 아래 '쓸 수 있는 글자')
   ├─ css/  base.css (공통·색·글꼴) / user.css (관람객) / admin.css (관리자)
   ├─ vendor/roslib.min.js   roslibjs 1.4.1 사본 (CDN이 안 될 때 자동 사용, BSD-2)
   └─ js/
      ├─ config.js      ★ 설정값 모음 (토픽명·주소·X·최대 글자 수·비밀번호·타임아웃)
      ├─ ui.js          공통 도우미 (화선지 글자 크기, 토스트, 화면 비율)
      ├─ api.js         서버 REST 호출, 서버 꺼짐 감지
      ├─ ros.js         rosbridge 연결·5초 재연결·토픽 송수신
      ├─ hangul.js      영→한 변환, 로마자 발음, 입력 검사
      ├─ name_dict.js   영어 이름 예외 사전 (Stephen → 스티븐 …)
      ├─ lock.js        점검 잠금 + 관리자 비밀번호 창
      ├─ app.js         시작·화면 전환·단축키·잠금 조건 연결
      └─ screens/       home, name, word, star, writing(쓰기 흐름), done, admin, manage
```
통합 때 손볼 곳은 `TODO(통합)`으로 표시했습니다: `grep -rn "TODO(통합)" hmi`

## 쓸 수 있는 글자
- 로봇은 채택 glyphData(`glyph_data/data/adopted.json`의 `robot_glyphs`)에 있는 글자만 씁니다. 화면은 `static/available_chars.json`에 없는 글자를 막습니다.
- 이 파일은 `glyph_data/`에서 `python3 scripts/export_available_chars.py`로 만듭니다. **채택안이 바뀌거나 글자를 추가하면 다시 실행**하고 서버를 켠 채라면 화면을 새로고침하세요(`--check`로 최신인지 확인).
- 파일을 못 읽으면 콘솔에 경고만 남기고 이 검사를 건너뜁니다(로봇이 `write_done(false)`로 거절). 관리자 `예외 글자`는 이 목록과 별개로 그대로 동작합니다(목록에 있어도 막고 싶은 글자).
- 관리자 `문구 관리`에서 목록에 없는 글자가 든 문구·K-스타를 저장하면 저장은 되고 경고가 뜹니다.

## 데이터·백업
- DB 파일: `hmi/hanseokbot.db` (커밋 금지). 백업은 서버를 끈 뒤 이 파일을 복사하거나, 관리자 화면에서 CSV를 받으세요.
- 초기화: 서버를 끄고 `hanseokbot.db*`를 지우면 다음 실행 때 `seed_data.json`으로 새로 만듭니다.
- 운영 중 문구 수정은 관리자 `문구 관리`에서 합니다(`seed_data.json`은 처음 한 번만 쓰임).
- 예전 초기 속담(내리사랑 등)이 들어 있는 DB는 서버를 켤 때 새 속담으로 자동으로 바뀝니다(`db.py`의 `PROVERB_FIXES`, 관리자가 직접 고친 문구는 건드리지 않음).
- 관리자 비밀번호 칸은 Chrome 비밀번호 저장·자동완성 창이 뜨지 않도록 `type="password"` 대신 CSS로 글자를 가립니다.

## 알려진 한계
- 영어 이름 변환은 철자 기반 추정 규칙이라 틀릴 수 있습니다(그래서 결과를 고칠 수 있게 했습니다). 자주 틀리는 이름은 `static/js/name_dict.js`에 한 줄씩 추가하세요.
- 로마자 발음은 글자 단위 표기입니다(연음·자음동화 미반영). 추천 문구는 DB에 적힌 발음을 그대로 씁니다.
- 첫 화면 붓글씨 한자(Ma Shan Zheng)와 Noto Sans KR은 Google Fonts라 인터넷이 없으면 대체 글꼴로 보입니다(기능 영향 없음).
