# 개발·커밋 규칙 — 한석봇(HANSEOKBOT)

코드와 문서를 올리기 전에 지키는 규칙입니다. 이슈·브랜치·담당 나누기는 [TEAM_WORKFLOW.md](TEAM_WORKFLOW.md)에 있습니다.

## 개발 규칙
- **원본 보존**: `glyph_data/data/`와 `.archive/`의 입력은 수정하지 않습니다. 새 레퍼런스·입력은 새 파일로 추가하고 출처·해시를 기록합니다.
- **결과 분리**: 실행 결과는 새 폴더(`glyph_data/outputs/<실행명>/`)에 만들고 기존 결과를 덮어쓰지 않습니다.
- **같은 기준으로 비교**: 방식·파라미터를 바꾸면 같은 평가 기준으로 다시 측정하고, 나빠진 결과도 기록합니다.
- **성능 기록**: 숫자가 바뀐 변경은 [docs/PERF_LOG.md](PERF_LOG.md)에 한 줄(날짜·커밋·바꾼 것·전→후·판정)로 남깁니다.
- **시연 글자 상태**: [glyph_data/docs/DEMO_GLYPHS.md](../glyph_data/docs/DEMO_GLYPHS.md)는 채택안이 바뀔 때마다 `scripts/demo_status.py`로 다시 만듭니다(채택안 지정: `glyph_data/data/adopted.json`).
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
