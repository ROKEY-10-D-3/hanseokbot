# LLM 작업 지침 — 한석봇 (HANSEOKBOT)

사람용 개요·실행·구조는 `README.md`, 설치는 `docs/SETUP.md`, 개발·커밋 규칙은 `docs/CONTRIBUTING.md`, 글자 데이터는 `glyph_data/README.md`. 이 파일은 LLM 에이전트가 따를 규칙만 담는다.

## 읽는 법
- 세션 시작 때 다른 문서를 미리 읽지 않는다. 요청에 필요한 문서의 필요한 절만 읽는다(`grep -n "^## "`로 절을 찾고 `sed -n`으로 그 절만).
- 현재 수치는 `docs/PERF_LOG.md`의 구역별 마지막 '채택' 줄이다. 필요할 때 `tail -n 15` 또는 `grep '채택'`으로만 읽는다.
- 큰 HTML·JSON은 통째로 읽지 않는다. 여러 문서를 훑는 점검은 하위 에이전트에 맡기고 결론만 받는다.
- `glyph_data/docs/`(PROJECT_CONTEXT·DEVELOPMENT_PLAN·EVALUATION)는 글자 데이터 작업·채점 때만 필요한 절을 본다.
- 날짜 폴더(`docs/<날짜>/`)의 기록은 해당 사례를 요청받았을 때만 읽는다.

## 범위
- `glyph_data/`: 조선궁서체 폰트 → 획 데이터 생성·검증(오프라인). 로봇 실행·mm 변환·누름 깊이는 다루지 않는다.
- `ros2_ws/`(로봇 실행), `brush_lut/`(붓펜 깊이↔굵기 측정), `portrait/`(붓 초상화), `hmi/`(관람객 웹앱·PyQt 관리자 앱), `docs/`(설계·기록): 작업 요청이 있을 때만 다룬다. 각 폴더 README가 범위다.
- 확정한 방식을 바꾸자고 할 때는 측정값이나 출처를 함께 제시한다.

## 데이터와 출력
- `glyph_data/data/`의 원본은 수정하지 않는다. 새 결과는 `glyph_data/outputs/<새 실행명>/`에 두고 기존 실행 폴더를 덮어쓰지 않는다. 실행마다 입력 해시·명령·설정을 결과 폴더에 남긴다.
- 글자 데이터(glyphData 772자) 같은 큰 JSON은 필요한 글자만 읽는다.
- 폰트는 `glyph_data/data/chosun_gs/chosun.ttf`(원본, 라이선스상 수정 금지)만 둔다. 이 파일을 고치거나 다른 폰트를 커밋하지 않는다.
- glyph_data의 스크립트·테스트는 `glyph_data/`에서 실행한다.

## 검증과 보고
- 레퍼런스·파라미터·후처리·검사기를 바꾸면 `scripts/evaluate.py --iou`로 다시 채점하고 `scripts/score_all.py`로 이전 후보와 비교한다. 악화도 그대로 보고한다.
- 자동 판정만으로 획순이 맞다고 말하지 않는다. 판단이 걸린 글자는 `scripts/plot_glyphs.py`로 그려 확인한다.
- 확인하지 않은 사실(라이선스, API 이름, 논문 내용, 수치)은 "확인 필요"로 표시한다. 측정값과 추정을, 실기·가상·계산을 구분한다.
- 확인되지 않은 성능 개선, 자동화, 로봇 적용 가능성을 완료 사실로 보고하지 않는다.
- 코드 변경 후 해당 폴더 테스트를 돌린다(`cd glyph_data && python3 -m pytest -q` 등).

## 로봇 코드
- 두산 로봇 함수를 쓰기 전에 공식 매뉴얼(https://v2-manual.scroll.site/ko/v2-programming-manual/2.12.1/publish)과 설치된 `DSR_ROBOT2.py`에서 시그니처·반환값을 확인한다. 둘이 다르면 설치된 래퍼를 따르고 주석에 적는다.
- 팀이 실기에서 검증한 패턴이 있으면 그것을 우선 재사용한다.
- 가상 모드(`sodvir`)에서는 힘·순응 제어가 실제 접촉을 만들지 않는다. 힘 관련 기능은 실제 로봇 검증 전까지 완료로 보고하지 않는다.

## 문서 갱신
- 측정값이 바뀐 변경(채택안 교체, 후보 비교, LUT·실측 변경)만 `docs/PERF_LOG.md` 표 끝에 한 줄 추가한다. 파일 전체를 고쳐 쓰지 않고, 지표 이름은 파일 머리의 고정 이름을 쓴다.
- 채택안을 바꾸면 `glyph_data/data/adopted.json`을 고치고 `cd glyph_data && python3 scripts/demo_status.py --plot`으로 `glyph_data/docs/DEMO_GLYPHS.md`를 다시 만든다.
- 평가 규칙을 바꾸면 `glyph_data/docs/EVALUATION.md`와 `glyph_data/src/gungseo_strokes/checker.py`를 함께 고친다.
- 사람이 읽는 개요·구조가 바뀌면 해당 README를 고친다. 문서에는 바뀔 숫자 대신 설정 파일 경로·키를 적는다.
- 명칭은 한석봇(HANSEOKBOT)으로 통일한다. 폰트 원본을 말할 때만 '조선궁서체', 그 밖에는 '궁서체'.

## git
- 커밋은 사용자가 요청할 때만 하고 `docs/CONTRIBUTING.md`의 커밋 규칙을 따른다. 저장소는 공개이므로 개인정보를 넣지 않는다.
- 충돌은 `docs/CONTRIBUTING.md` "충돌이 났을 때" 절차를 따른다. 남의 변경을 버리거나 force push·reset --hard를 하려면 먼저 사용자에게 묻는다.
- 막혔다가 해결한 문제는 커밋 본문에 `문제:/원인:/해결:/확인:` 네 줄로 남긴다. 원인이 추정이면 추정이라고 쓰고 확인 방법(실기·가상·테스트)을 구분한다.
