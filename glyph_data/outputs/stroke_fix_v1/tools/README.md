# stroke_fix_v1 작업 스크립트 (기록용)

작업 환경에서 쓴 그대로 보관한다. **경로가 절대경로로 박혀 있다**: 입력 glyphData(`/home/claude/check/out/glyphData_final.json` = `../work_candidate_glyphData.json`, Studio export, Tegaki 원본), 폰트(`/mnt/user-data/uploads/unknown/unknown.ttf` = `data/chosun_gs/chosun.ttf`), 검사기(`glyph_data/src`). 다시 쓰려면 파일 머리의 경로를 바꾼다. 팀 도구(`scripts/`)로 옮길 때는 경로를 인자로 받게 정리할 것.

| 폴더/파일 | 내용 |
|---|---|
| `apply_patch.py` | glyphData에 수정본을 글자 단위로 덮어쓰기 (경로 없음, 바로 사용 가능) |
| `fix/common.py` | 검사기·IoU 래퍼, 후보 F·S·O 로드 |
| `fix/autofix.py` | 자동 편집 빔 탐색: 꺾인 곳 나누기·되짚은 구간 자르기·합치기·뒤집기·순서 바꾸기·줄기 재배정 |
| `fix/hand.py` | 점 번호 기반 수동 수정 목록(몇 집 착 천 철 났 낮 좋 젝 숨 존) |
| `fix/trace_more.py`, `fix/trace_rieul.py` | 외곽선 추적 경유점(잡 접 짜 출 쳤 / 발 벌 벨 별 빌 멸 엘 헬) |
| `fix/rieul.py`, `fix/rieul_fix.py`, `fix/run_rieul.py`, `fix/tailtrim.py` | 세로모음+ㄹ받침: 기둥 자르기 → 자동 편집 → 가로획 끝 위쪽 꼬리 제거 |
| `fix/compile.py`, `fix/pick_best.py`, `fix/full_iou.py` | 묶음 정리, 글자별 선택, 650자 채점 |
| `trace/` | 외곽선 추적기: `tgt.py`(마스크·거리변환·골격선), `trace.py`(경유점 → 골격선 최단경로, 폭=거리×2), `refine.py`(끝 연장·IoU 다듬기), `gridview.py`(좌표 격자 그림) |
| `demo/` | 시연 글자 채점·수동 수정·그림(`show.py` 점 번호 그림) |
| `rebuild/` | 작업 후보 F를 만든 규칙 재구성(`rebuild.py`), 먹 복원(`recover_ink.py`), 선택(`select_best.py`), IoU(`measure_iou.py`), 그림(`sheet.py`) |
| `hangul_writer/` | hangul-writer → Tegaki 레퍼런스 변환 (`dump.ts`를 esbuild로 묶어 node 실행 → `convert_to_tegaki.py`) |
