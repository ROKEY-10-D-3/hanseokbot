# A5 글자 칸 배치(정렬) — 방식 비교와 추천

모듈: `ros2_ws/tools/paper_layout.py` (계산만, 표준 라이브러리만) · 테스트: `ros2_ws/tools/tests/test_paper_layout.py`
비교 그림: `ros2_ws/tools/plot_paper_layout.py` → [img/paper_layout_compare.svg](img/paper_layout_compare.svg)

![정렬 방식 비교](img/paper_layout_compare.png)

## 기준 (main과 같음)
- A5 가로 210×148 mm, 여백 20 → 쓰기 영역 170×108 mm (robot.yaml `paper`)
- 문구 칸 25 mm, 줄 간격 28.75 mm(칸 × 1.15), 6칸 × 3줄 = 띄어쓰기 포함 최대 18칸 (`hmi/static/layout.json`, `write_text.grid()`)
- 먹은 칸 위에서 1.02 × 칸까지 내려옴(`write_text.INK_BOTTOM`). 좌표는 종이 왼쪽 위 원점, y 아래(paper.py·paper.js와 같음).
  로봇 좌표(u_left, v_top)는 `to_robot()` = (x, 148 − y).

## 세 가지 방식
| | ① top_left (지금) | ② center (기본) | ③ block |
|---|---|---|---|
| 줄 나누기 | 6칸마다 기계적으로 (어절이 잘림) | 어절 단위, 줄 수 최소·줄 길이 고르게 | ②와 같음 |
| 가로 | 왼쪽 맞춤, 오른쪽 20 mm 항상 빔 | 줄마다 가운데 | 덩어리 가운데, 줄은 왼쪽 맞춤 |
| 세로 | 위에서 시작 | 줄 덩어리를 가운데 | ②와 같음 |
| 짧은 문구(1~6자) | 왼쪽 위에 몰림, 아래 빈 공간이 큼 | 종이 가운데, 여백 상하·좌우 대칭 | ②와 비슷 |
| 띄어쓰기 | 한 칸 (줄 처음에도) | 줄 안 반 칸, 줄바꿈 자리는 버림 | ②와 같음 |
| 로봇 좌표 | write_text.layout()과 같음(테스트로 확인) | 칸 격자에서 벗어난 연속 좌표 | 연속 좌표 |

## 채택: ② 가운데 정렬 (기본값, 2026-12-14 사용자 결정)
- 체험 부스 문구는 대부분 짧다(이름 3자, 문구 4~8자). ①은 1자·6자에서 글씨가 왼쪽 위에 몰려 작품이라기보다 연습지처럼 보인다.
- ②는 어절이 줄 중간에서 끊기지 않고("사랑해 대한 / 민국" → "사랑해 / 대한민국"), 줄 길이를 고르게 나눠 마지막 줄에 한 글자만 남지 않는다("하늘과 / 바람과 별과 / 시" → "하늘과 바람과 / 별과 시").
- ③은 시(詩)처럼 줄 첫머리를 맞추고 싶을 때 좋지만, 줄 길이가 다르면 오른쪽이 들쭉날쭉해 짧은 문구에서는 ②보다 덜 안정적이다.

## 이름(서명)
- 문구 아래에 서명을 따로 쓰는 기능은 넣지 않는다(2026-12-14 사용자 결정).
- 이름만 쓸 때는 이름을 문구로 넘긴다 → 같은 25 mm 칸, 같은 가운데 정렬(그림 둘째 줄 "한석봇").

## 넘침
- 띄어쓰기 포함 18칸 이하 문구는 세 방식 모두 들어간다. 어절 단위로 3줄을 넘으면 글자 단위(6칸씩)로 다시 나눈다.
  → HMI의 최대 칸 수 검사(layout.json `max_cells`)는 그대로 유효하다.
- 넘치거나, 비었거나, 완성형 한글·띄어쓰기 밖의 글자가 있으면 잘라 쓰지 않고 `ok: False`와 이유(`errors`)를 돌려준다. 로봇은 ok가 False면 거절해야 한다.

## 화면·로봇에서 쓰는 법
- 로봇: `write_text.py --align center` (기본은 지금처럼 `grid`). `--hover-mm 30`이면 모든 점을 30 mm 올려 허공에서 시험.
- 화면: `python3 ros2_ws/tools/paper_layout.py "문구"` JSON의 cells(x, y, size)를 SVG에 그대로 그리면 된다
  (paper.js는 아직 왼쪽 위 방식을 JS로 따로 계산함 → 연결은 아직 안 함).

## 실제 로봇 시험 순서
0. 펜던트 비상정지 버튼을 손이 닿는 곳에 두고, 로봇 주변을 비운다.
1. 브랜치 받기 (저장소 폴더에서, `git status`로 고친 파일이 없는지 먼저 확인)
   ```
   git fetch origin claude/project-thread-2n71ha && git switch claude/project-thread-2n71ha
   ```
2. 터미널 1 — 가상 로봇
   ```
   export ROS_DOMAIN_ID=70
   source ~/ws_cobot_pjt/ws_dsr/install/setup.bash
   ros2 launch m0609_rg2_bringup bringup.launch.py mode:=virtual host:=127.0.0.1 port:=12345 model:=m0609
   ```
3. 터미널 2 — 배치만 확인(로봇 안 움직임) → 가상 로봇으로 허공 시험
   ```
   export ROS_DOMAIN_ID=70
   source ~/ws_cobot_pjt/ws_dsr/install/setup.bash
   python3 ros2_ws/tools/write_text.py "사랑해 대한민국" --align center --plan
   python3 ros2_ws/tools/write_text.py "사랑해 대한민국" --align center --hover-mm 30
   ```
4. 실제 로봇: 터미널 1을 Ctrl+C로 끄고 `mode:=real host:=192.168.1.100`으로 다시 브링업.
   작업 영역·붓 0점(workspace.json)은 지금 종이 위치로 보정된 값이어야 한다(바뀌었으면 ros2_ws/README "작업 영역 보정").
   ```
   ros2 launch m0609_rg2_bringup bringup.launch.py mode:=real host:=192.168.1.100 port:=12345 model:=m0609
   ```
5. 터미널 2에서 높이를 단계적으로 낮춘다: `--hover-mm 30`(허공, 글자 위치 확인) → `--hover-mm 5`(종이 바로 위) → 옵션 빼고 실제 쓰기.
   `--hover-mm 5`의 붓 끝 최저 높이는 종이 위 약 3.9 mm다(가장 깊이 누르는 점이 평면 기준 1.1 mm 아래, workspace.json이 맞을 때).
6. 18자 시험 문구는 `무궁화삼천리화려강산대한사람대한으로`(모든 글자 데이터 있음). 데이터에 없는 글자는 `--plan`에서
   "글자 데이터에 없음: 닳"처럼 한 줄로 알리고 멈춘다. 빈 문구도 거절한다.
