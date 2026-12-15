# main 합치기 순서·체크리스트 (2026-12-14)

HMI(`feat/sbh-dboard`)와 가운데 정렬(`claude/project-thread-2n71ha`)을 main에 합치기 전 정리.
두 브랜치 모두 **최신 main(3dffa9c, PR #15까지)을 머지해 충돌을 풀어 둔 상태**이고, 두 브랜치를 차례로 합쳐 보는 시험도 했다(충돌은 `docs/LIBRARY.html` 하나, 다시 만들면 끝).

## 1. 합칠 대상

| 순서 | 브랜치 | PR | 내용 | 머지 시험 |
|---|---|---|---|---|
| ① | `claude/project-thread-2n71ha` | **아직 없음 → 새로 만들어야 함** | 로봇 배치 `paper_layout.py`(가운데 정렬), `write_text.py` 기본 배치 = 가운데 정렬(예전 방식 `--align top_left`), `docs/2026-12-14/PAPER_LAYOUT.md` | main 머지 후 충돌 = `LIBRARY.html`만 |
| ② | `feat/sbh-dboard` | #4 | HMI 웹(A5 미리보기 가운데 정렬, 관리자 로봇 조작, 쓸 수 없는 글자 막기), PyQt 관리자 앱 `hmi/admin_qt/`, ARCHITECTURE.html 토픽 표 | main 머지 후 충돌 없음 |
| (별개) | `feat/jjg-v13` | #16 | 글자 데이터 smooth_v13 | ②와 겹치는 파일: `hmi/static/available_chars.json`·`blocked_chars.json`(생성 파일) |

**①을 먼저** 합친다. HMI는 `ros2_ws/tools/paper_layout.py`를 불러 쓰는데(웹 `paper.js`와 PyQt `paper.py`), 이 파일은 두 브랜치에서 **바이트까지 같다**. 그래서 어느 쪽이 먼저 들어가도 충돌은 없지만, 로봇 쪽 규칙이 먼저 main에 있어야 "HMI가 로봇 규칙을 따른다"는 순서가 맞다. 또 ①이 들어가야 `write_text.py` 기본값이 가운데 정렬이 되어 HMI 미리보기와 실제 쓰는 자리가 같아진다.

#16(smooth_v13)이 ②보다 먼저 들어가면, ②를 합친 뒤 4절의 생성 파일 두 개를 다시 만든다(#16이 나중이면 #16 쪽에서 다시 만든다).

## 2. 합치는 방법 (TEAM_WORKFLOW.md 규칙)

1. GitHub에서 **Squash and merge**. 브랜치 커밋 여러 개가 main에 커밋 1개로 들어간다.
2. Squash 커밋 제목은 `feat(hmi): …`, `feat(layout): …`처럼 기능 단위로. 본문에 문제 해결 기록(`문제:/원인:/해결:/확인:`)이 있으면 옮겨 적는다.
3. 커밋·PR 본문에 개인 정보(이메일·실명 계정)를 넣지 않는다.
4. 하나 합칠 때마다 다음 브랜치를 최신 main으로 다시 머지하고 아래 3절을 돌린다.
5. 다 합친 뒤 main에서 `python3 docs/make_library.py`를 실행해 `docs/LIBRARY.html`을 다시 만들고 따로 커밋한다(문서 추가·이름 변경이 있었으므로). 두 브랜치를 합칠 때 생기는 `LIBRARY.html` 충돌은 어느 쪽을 골라도 되고, 이 명령으로 다시 만들면 된다.

## 3. 합치기 전·후 확인 체크리스트

- [ ] `python3 -m pytest ros2_ws/tools/tests -q` → 89 passed (① 합친 뒤 기준. numpy·pyyaml·opencv·pillow 필요)
  - pytest 9에서는 `test_write_text.py`의 5개가 `pytest.approx()` 중첩 튜플 오류로 실패한다. Ubuntu 24.04 apt pytest(7.4)에서는 통과. 테스트 코드 문제이고 기능 문제는 아님.
- [ ] `cd hmi && python3 -m pytest tests -q` → 30 passed (PyQt 앱을 지운 뒤 기준). PyQt 복귀(feat/sbh-admin-qt-1214) 뒤에는 `QT_QPA_PLATFORM=offscreen python3 -m pytest tests admin_qt/tests -q` → 50 passed
  - `hmi/tests/test_paper_js_matches_python.py`: 같은 문구 15개 × (center·top_left)로 웹 `paper.js`와 로봇 `paper_layout.py`의 줄 나눔·칸 좌표가 0.001 mm 안에서 같은지 비교 (node 필요)
- [ ] 브라우저로 원하는 글자 `사랑해 대한민국` → 두 줄 가운데 정렬, 작성 중·완성 화면도 같은 배치 (`hmi/TESTING.md` 체크리스트)
- [ ] `python3 ros2_ws/tools/paper_layout.py "사랑해 대한민국"`의 칸 좌표와 HMI 미리보기가 같은 자리
- [ ] 실기: `write_text.py`를 **옵션 없이** 실행 → 가운데 정렬로 써짐 (예전 방식 `--align top_left`로 돌리면 `hmi/static/js/config.js` `PAPER.ALIGN`도 `'top_left'`로 바꿔야 화면과 맞음)
- [ ] 글자 데이터가 바뀌었으면 `cd glyph_data && python3 scripts/export_available_chars.py && python3 scripts/export_blocked_chars.py` → 생성 파일 두 개 커밋
- [ ] 칸 크기·종이를 바꿨으면 `python3 ros2_ws/tools/export_layout.py` → `hmi/static/layout.json` 다시 만들기
- [ ] `python3 docs/make_library.py`

## 4. ~~아직 안 정한 것~~: ROS 통신 규약 (`/TEMP_` 토픽 이름)

> **정함 (2026-12-14, 로봇 노드 작업)**: 토픽은 `/hanseokbot/` 아래, 타입은 그대로(String JSON·Int32·Bool), 거절 전용 `/hanseokbot/write_rejected`, 상세 상태 `/hanseokbot/robot_detail`. 아래 표의 파일은 모두 바꿨다. 이 절은 기록으로 남긴다.

**결정(2026-12-14): 규약은 나중에 정하고 먼저 main에 합친다.** 지금 토픽 이름은 전부 임시 `/TEMP_…`이고, 합친 뒤 로봇 노드(FSM, `docs/FSM_DESIGN.md`)를 만들 때 확정한다. 웹 화면은 rosbridge로 이 이름만 바라보므로 이름만 바꾸면 된다.

정할 것
- 토픽 7개 이름: `write_text`, `write_progress`, `write_done`, `pen_dropped`, `robot_status`, `admin_cmd`, `admin_result` (네임스페이스 `/dsr01` 아래로 둘지 포함)
- 타입은 지금 그대로 둘지 (String JSON·Int32·Bool) 아니면 커스텀 메시지로 바꿀지
- `robot_status` 값 목록(idle·writing·busy·error)과 1초 재발행 여부, 관리자용 상세 상태 토픽을 둘지 (`FSM_DESIGN.md` 175줄)
- 정지 서비스 `/dsr01/dsr_controller2/motion/move_stop` (`stop_mode: 1`)는 확인 완료, 그대로

이름을 바꿀 때 고칠 곳 (`grep -rn "TEMP_" hmi docs`로 다시 확인)

| 파일 | 위치 |
|---|---|
| `hmi/static/js/config.js` | `TOPICS` (25~34줄, `TODO(통합)`) |
| `hmi/tools/fake_robot.py` | 36~42줄 상수 + 맨 위 설명 |
| `hmi/tools/mock_rosbridge.py` | 토픽 상수 + 맨 위 설명 |
| `hmi/INTEGRATION.md` | 토픽 표(§2, §2-1)·바꿀 값 표 1·2번 |
| `hmi/TESTING.md` | 명령 예시 |
| `docs/ARCHITECTURE.html` | "로봇 ↔ 화면 토픽 7개 + 정지 서비스" 표 |
| `docs/FSM_DESIGN.md` | 175줄 HMI 토픽 설명 |
| `docs/index.html` | 301줄 산출물 표("토픽 이름이 TEMP_") 상태 갱신 |
| 로봇 노드 (새로 만듦) | 구독·발행 이름 |

바꾼 뒤 확인: `tools/fake_robot.py` 또는 `mock_rosbridge.py`로 관람객 작성 1회 + 관리자 `홈 이동` 1회, `ros2 topic list | grep -v TEMP_`.
