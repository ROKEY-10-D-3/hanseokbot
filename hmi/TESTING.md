# HMI 테스트 방법 (로봇 없이)

로봇(M0609) 없이 HMI 화면이 제대로 동작하는지 확인하는 방법입니다.
실제 로봇과 합칠 때 바꿀 값과 토픽 약속은 [INTEGRATION.md](INTEGRATION.md), 화면·데이터 설명은 [README.md](README.md)를 보세요.

| 방법 | 필요한 것 | 언제 쓰나 |
|---|---|---|
| **A. 서버 안 가짜 로봇** (`server.py --robot sim`, 12/18) | 파이썬만 (ROS 없음) | 화면 흐름·잠금·DB 확인. 맥북 등 ROS 없는 PC |
| **B. 가짜 로봇** (`tools/fake_robot.py`) | ROS 2 Jazzy | 실제 ROS 토픽까지 확인 (토픽명·도메인·게이트웨이 문제 찾기). 키로 고장 넣기 |
| **C. 자동 테스트** (Playwright, 헤드리스) | A 또는 B + Playwright | 같은 확인을 여러 번 반복할 때 |

12/18부터 화면은 rosbridge가 아니라 `server.py` 안 로봇 게이트웨이(`/ws/robot`)로 로봇과 통신합니다. `tools/mock_rosbridge.py`는 12/18 지웠습니다(대신 A의 `server.py --robot sim`, 고장 흉내는 `POST /api/sim/<키>`).

가상 시험 한 번에: `python3 scripts/virtual_check.py` (설치는 [SETUP](../docs/SETUP.md))

---

## 0. 준비 (처음 한 번)

```bash
cd ~/hanseokbot && git checkout main && git pull

# 서버 의존성 — Ubuntu 24.04는 시스템 pip가 막혀 있으므로 apt
sudo apt install python3-fastapi python3-uvicorn python3-websockets

# (선택) 붓글씨 폰트 — 저장소의 조선궁서체 원본을 복사. 없어도 대체 글꼴로 동작
cp glyph_data/data/chosun_gs/chosun.ttf hmi/fonts/ChosunGs.TTF
```
- ROS 없는 PC(맥북 등)는 `cd hmi && pip install -r requirements.txt`.
- apt 버전(pydantic 1.10, websockets 10.4)으로 동작합니다.
- 테스트 데이터로 DB를 처음 상태로 돌리려면: 서버를 끄고 `hmi/hanseokbot.db`, `-wal`, `-shm`을 지운 뒤 다시 실행 (지우기 전에 필요하면 관리자 화면에서 CSV 받기).

---

## A. 서버 안 가짜 로봇 — ROS 없이 (`server.py --robot sim`, 12/18)

서버 안에서 `ros2_ws/tools/fsm_core.py`(로봇 노드와 같은 코드) + 가짜 로봇 동작(`sim_io.py`)을 돌립니다(예전 `mock_rosbridge.py --fsm` 자리). 거절·`busy`·붓펜 집기·진행률·완료가 진짜 노드 규칙대로 나옵니다.

```bash
cd hmi
python3 server.py --robot sim --char-sec 0.5       # 터미널 하나 → http://localhost:8000 (글자당 0.5초)
```
고장 흉내 (예전 `mock_rosbridge.py` 키, 12/18부터 서버 안): `curl -X POST localhost:8000/api/sim/<키>`
| 키 | 동작 | 화면에서 기대하는 것 |
|---|---|---|
| `p` | 붓펜 낙하(E6) | 즉시 `붓펜 낙하` 잠금, 쓰던 작업은 실패 |
| `e` | 보호정지(E4) | `로봇 오류` 잠금. 관리자 `홈 이동`으로 풀림 |
| `c` | 다음 획에서 통신 끊김(E3) | 2초 뒤 다시 붙어 같은 획부터 |
| `n` / `g` | 다음 펜 집기: 펜 없음 / 집기 실패 | 작성 실패 안내 |
| `r` | 다음 작업 거절 | 잠그지 않고 안내 |
| `x` | 비상정지 켜기/끄기 | `비상정지` 잠금 |
| `h` | 1초 상태 발행 멈춤/재개 (로봇 노드가 죽은 상황) | `ROBOT_STATUS_STALE_MS` 뒤 `로봇 응답 없음` 잠금. 쓰는 중이었으면 다시 `h` → 관리자 카드 `확인했어요` → 작성 중 화면에 다시 붙음(12/19) |
| `o` | 관리자 `홈 이동` 흉내 (오류 → 대기, 12/19) | 쓰는 중 오류(`e`·`p`)였으면 첫 화면 위에 `다시 하기 / 처음으로` |
| `s` | 상태를 서버 로그에 | - |
브라우저(Chrome)에서 `http://localhost:8000`을 엽니다. 관리자 비밀번호는 `admin`입니다.

- 잠금을 풀려면: 잠금 창에 비밀번호 → 관리자 창 → 창 닫기.
- `p` 뒤에는 `i`를 먼저 보내야 합니다. 낙하 신호가 오는 동안에는 첫 화면으로 돌아가지 않고 할 일이 나옵니다(실제 로봇도 다시 집을 때까지 낙하 신호를 반복하는 약속). `--fsm`에서는 `i`로 오류가 풀리지 않으니 PyQt `홈 이동`이 필요합니다.

---

## B. 가짜 로봇 — 실제 ROS 2 토픽으로

```bash
# 모든 터미널에서 같은 ROS 환경 (팀 설정: 도메인 70 + Discovery Server 변수도 같게)
source /opt/ros/jazzy/setup.bash
export ROS_DOMAIN_ID=70
source ~/ws_cobot_pjt/ws_dsr/install/setup.bash        # 두산 메시지(dsr_msgs2). 서버 터미널은 필수: 없으면 관리자 '정지'가 안 됨

#   가짜 정지 서비스까지 보려면 터미널 1을: python3 tools/fake_robot.py --ros-args -p stop_service:=true
python3 tools/fake_robot.py --ros-args -p char_sec:=0.5         # 터미널 1 (명령 p/e/f/s/i/q, 아래 A 옛 표와 같음)
cd hmi && python3 server.py --robot ros                         # 터미널 2 (게이트웨이: Action 서버가 없으니 토픽으로 보냄)
ros2 topic echo /hanseokbot/write_text                                # 터미널 3: 확인 한 번에 1건만 오는지
```
- 로봇 노드가 죽은 상황은 서버는 켜 둔 채 `fake_robot.py`만 Ctrl+C로 끕니다.
- 토픽을 손으로 보낼 때는 `--once`만 쓰면 상대를 찾기 전에 끝나 안 갈 수 있습니다: `ros2 topic pub --keep-alive 3 --once /hanseokbot/pen_dropped std_msgs/msg/Bool "{data: true}"`
- 화면은 연결됨인데 토픽이 안 보이면 터미널마다 `env | grep ROS`가 같은지 확인하세요.

---

## C. 자동 테스트 (헤드리스 브라우저)

Playwright로 Chromium을 화면 없이 띄워 실제 클릭·입력·새로고침을 하고, 서버·fake_robot을 껐다 켜는 것도 스크립트가 합니다.

```bash
# 저장소 밖 가상환경
python3 -m venv ~/.venvs/hanseokbot
~/.venvs/hanseokbot/bin/pip install playwright
~/.venvs/hanseokbot/bin/playwright install chromium
```

**저장소 파일을 고치지 않고 설정만 바꾸기:** 브라우저가 `config.js`를 받을 때 가로채서 끝에 한 줄을 붙입니다.
```js
await page.route('**/js/config.js', async (route) => {
  const res = await route.fetch();
  const body = (await res.text()) + '\nObject.assign(HS.CONFIG, { WRITE_TIMEOUT_MS: 3000, PEN_REPLACE_X: 5 });';
  route.fulfill({ response: res, body });
});
```
테스트에서만 줄여 쓰는 값:
| 설정 | 기본 | 테스트 |
|---|---|---|
| `WRITE_TIMEOUT_MS` (작성 타임아웃) | 0 = 끔 (12/15) | 2~4초 |
| `PEN_REPLACE_X` (붓펜 교체 기준) | 미정(`null`) | 5 |
| `IDLE_HOME_MS`, `ADMIN_MODAL_CLOSE_MS` | 60초, 30초 | 3초 |
| `ROBOT_STATUS_STALE_MS` (로봇 응답 없음) | `config.js` 값 (12/14부터 켬) | 3~5초 |

**무엇으로 판정하나**
| 볼 것 | 방법 |
|---|---|
| 지금 화면 | `page.evaluate(() => HS.app.current())` → `home`/`name`/`word`/`star`/`writing`/`done` |
| 잠금 | `HS.lock.isLocked()`, `HS.lock.state().reason` (`pen_drop`, `network`, `timeout`, `robot_error`, `estop`, `admin_stop`, `pendant_control`, `robot_silent`, `write_failed`, `result_unknown`, `server`) |
| 기록·붓펜 | `GET /api/logs?kind=write&limit=1`, `GET /api/logs?kind=error&limit=1`, `GET /api/pen-count` |
| 밀린 기록 | `localStorage.getItem('hanseokbot.pending')` (다 보내면 `null`) |
| 로봇에 보낸 횟수 | mock 로그의 `[수신]` 줄 수, 또는 `ros2 topic echo` 건수 |
| 화면 넘침 | `getBoundingClientRect()`로 화선지가 `#stage` 안인지, 글자가 화선지 안인지 |

예: 글자 하나 쓰고 완성 화면까지
```js
await page.goto('http://localhost:8000/'); await page.waitForTimeout(2500);
await page.click('.card-word');
await page.fill('#wordInput', '사랑'); await page.dispatchEvent('#wordInput', 'input');
await page.click('#wordOk');
while (await page.evaluate(() => HS.app.current()) !== 'done') await page.waitForTimeout(300);
```

---

### C-2. 관리자 로봇 조작 (PyQt 창)
로봇 조작은 PyQt 창에만 있습니다(웹 `로봇 조작` 페이지는 2026-12-15 뺌). 확인 방법은 `admin_qt/README.md`, 켜고 끄기는 아래 C-3.
ROS가 있으면 `python3 tools/fake_robot.py` + `server.py`(ROS·ws_dsr source)로 PyQt 창의 `명령 받는 노드 1개 · 정지 서비스 있음`과 명령 결과를 봅니다.

### C-3. PyQt 관리자 앱이 웹에서 켜지고 꺼지는지

```bash
cd hmi && python3 -m pytest tests/test_admin_qt_launcher.py -q            # 켜기·ping·끄기·15초 끊김·죽었을 때 알림 (PyQt 없이)
QT_QPA_PLATFORM=offscreen python3 -m pytest admin_qt/tests -q              # PyQt 앱 화면 (가짜 로봇)
python3 server.py --admin-qt sim                                          # 손으로: 아래 순서
```
1. 첫 화면에서는 `curl localhost:8000/api/admin-qt` → `"running": false`
2. 비밀번호를 넣으면 PyQt 창이 뜨고 `"running": true`
   - `관람객 화면 보기` → 창이 위쪽 작은 막대로 줄고 관람객 화면이 보이고 그대로 주문할 수 있음(오류·보정 중에는 막힘) → `관리자 화면으로`로 되돌아옴
3. 창을 닫으면 웹이 2초 안에 첫 화면. 웹의 `관리자 창 닫기`로도 같음. 비밀번호를 다시 넣으면 다시 뜸
4. 새로고침 → 창은 그대로, 가림도 그대로. 탭 닫기 → 15초 안에 창이 닫힘
5. `--admin-qt ros`인데 ROS를 source하지 않은 터미널이면 → 웹에 '관리자 창이 꺼져 있어요 … rclpy를 불러오지 못함'
6. 서버를 Ctrl+C로 끄면 창도 닫힘

## D. 손으로 꼭 볼 것 (체크리스트)

- [ ] 첫 실행: 추천 문구 8개, K-스타 20명
- [ ] 관리자 대시보드 `ROS 연결: 연결됨`, 로봇 상태 `idle`
- [ ] `내 이름`: `Michael` → `마이클`, 발음 `ma · i · keul` / `홍길동`은 발음 없이 그대로
- [ ] 확인을 두 번 눌러도 로봇에는 1번만 감
- [ ] 긋는 중인 획이 시작점부터 그려지고, 끝난 획은 먹색으로 남음 → 완성 화면 → 10초 뒤 첫 화면 (`처음으로` 버튼으로 바로도), 붓펜 +1
- [ ] 추천 문구 `가족` → 작성 중·완성 화면에 속담·영어·`— 사자성어` / 직접 입력은 속담 없음
- [ ] `p` / `e` / `f` / `s` 각각 잠금
- [ ] 잠금 중 새로고침해도 유지, 틀린 비밀번호로는 안 풀림
- [ ] 비밀번호 `admin`과 한글 자판으로 친 `ㅁ으ㅑㅜ` 둘 다 들어가짐
- [ ] 쓰는 중 새로고침 → 같은 글자를 다시 안 보내고 이어서 완성
- [ ] `붓 초상화`: 글 `사랑해 대한민국` → 오른쪽 끝 세로 두 열(오른쪽부터 사랑해, 대한민국) 미리보기, 카운터 `7 / 8`, 9글자는 막힘
- [ ] 들어가면 로딩 뒤 오른쪽 종이에 실시간 붓 그림, 범위 단추를 바꾸면 그 범위로 바뀜, 글을 비우면 그림이 가운데
- [ ] 웹캠 `여기서 찍기` → 바로 확인 단계(획 + 세로 글) → `다시 찍기` → QR 주소를 휴대폰(같은 와이파이)에서 열고 사진 올림 → 키오스크가 1초 안에 미리보기로 바뀜 → `다시 찍기` 뒤 휴대폰 페이지를 새로 열지 않고 또 올려도 됨
- [ ] 얼굴 없는 사진 → '얼굴을 찾지 못했어요' 안내, 화면은 그대로 글·사진 페이지
- [ ] `이대로 그리기` → 작성 중 화면에서 획이 하나씩 먹색으로 → 완성 화면에 초상화 (가짜 로봇 획당 `--stroke-sec`, 기본 0.3초)
- [ ] 로봇 쪽 확인: `python3 ros2_ws/tools/draw_portrait.py hmi/portraits/<최근 파일>.json --plan` (실기 전 `--hover-mm 30`)
- [ ] `server.py` 끄기 → 10초 안에 `서버 연결 끊김` 잠금. 다시 켜면 오류 기록과 밀린 작업 기록(완료·붓펜 +1)이 반영
- [ ] `server.py`를 끈 채 관리자 창 닫기 → 첫 화면으로 안 돌아감
- [ ] 게이트웨이 연결 끊기(서버 재시작 등) → `로봇 통신 끊김` 잠금 (12/18 게이트웨이로 바뀐 뒤 잠금 문구는 다시 확인 필요) → 다시 켜고 `대기`가 3초 이어지면 잠금이 저절로 풀림. 쓰는 중에 끄면 다시 연결돼도 잠금 유지(직접 해제)
- [ ] 예외 글자에 `복` 추가 → `행복` 입력 시 안내 + 확인 버튼 막힘
- [ ] PyQt `콘텐츠` 탭에서 추천 문구·K-스타·예외 글자 추가·수정·삭제 → 사용자 화면에 반영 (첫 화면으로 돌아올 때 다시 읽음)
- [ ] 붓펜 X를 정한 뒤: 80%에서 `교체 준비`, X에서 `붓펜을 교체하세요`, 리셋 → 0
- [ ] CSV를 엑셀로 열었을 때 한글 정상
- [ ] 1366×768 / 1920×1080 / F11에서 스크롤 없음
- [ ] 화선지가 A5(210×148)이고 여백 2.5 cm 점선 안에 글자가 가운데 정렬로 보임 (`사랑해 대한민국` → `사랑해` / `대한민국` 두 줄, 가로·세로 가운데). 18칸(띄어쓰기 포함)에서 19칸째는 입력되지 않음
- [ ] PyQt 창: 글자를 넣으면 A5 미리보기에 줄 띠·가운데선·칸 번호·치수와 `n칸 / 최대 18칸 · 1줄 「…」 · 2줄 「…」`
- [ ] 웹 배치 = 로봇 배치: `cd hmi && python3 -m pytest tests -q` (같은 문구 15개 × center·top_left 좌표 비교). **node.js 필요**: 없으면 30개가 전부 skip되어 통과처럼 보이니 `skipped`가 0인지 확인
- [ ] PyQt 창: `홈 이동` → (확인 창 없이) 기다림 → `완료`. 그동안 다른 움직이는 버튼은 막힘
- [ ] PyQt 창: `명령 받는 노드 1개 · 정지 서비스 있음`. fake_robot을 끄면 노드 0개 + 정지 말고 버튼 막힘
- [ ] PyQt 창: 정지 단추 = 정지(Esc 단축키 없음). 명령 기록이 `hmi/logs/admin_qt.log`에 쌓임
- [ ] 관리자 창이 켜진 동안: 문제가 없으면 왼쪽 아래 `관리자 창 켜짐` 표시만 보이고 주문할 수 있음. 로봇 오류·잠금·작업면 보정 중에는 가운데 카드로 막힘. 창이 비정상으로 꺼지면 이유 + `관리자 창 다시 열기` → 누르면 다시 뜸
- [ ] PyQt 창: 쓰는 중에는 움직이는 버튼이 막히고 정지·일시정지·재개만 눌림
- [ ] `펜 들기`를 누르고 바로 관리자 창 닫기 → 이유를 보이고 기다렸다가, 완료되면 저절로 첫 화면. 관리자 동작 중 관람객 확인 → '로봇이 준비 중' 안내, 로봇에 안 감
- [ ] 예외 글자(예: `복`)를 넣으면 미리보기에서 그 글자가 빨간색
- [ ] `정지` → 명령 기록에 정지 서비스 `완료`. 정지 서비스가 없으면(fake_robot만 켬) `실패` + '펜던트·비상정지 버튼을 누르세요' 안내

---

## E. 테스트 중 자주 겪는 것

| 증상 | 원인 / 해결 |
|---|---|
| 문구 관리 저장 시 `저장 실패: 500`, 서버 로그 `model_dump` | 예전 코드 + apt의 pydantic 1.10. 최신 `main`은 pydantic 1/2 둘 다 지원 |
| 콘솔에 `/fonts/ChosunGs.TTF 404` | 폰트를 안 넣음. 대체 글꼴로 동작 |
| 켜자마자 `로봇 통신 끊김` | 서버가 `--robot off`이거나 ROS를 source하지 않고 `--robot ros`로 띄움. `curl localhost:8000/api/health`의 `robot_link` 확인 (12/18 전: mock·rosbridge 9090) |
| `Address already in use` | 서버가 이미 켜져 있음. 기존 프로세스를 끄거나 `python3 server.py --port 8080` |
| 붓펜 횟수·기록이 서버를 켠 뒤 늦게 맞춰짐 | 정상. 꺼진 동안의 기록은 브라우저에 있다가 서버가 살아난 걸 확인하면(최대 약 10초) 올라감 |
| 비상: 잠금이 안 풀림 | 브라우저 콘솔 `localStorage.removeItem('hanseokbot.lock')` + `curl -X POST localhost:8000/api/lock/release` |
