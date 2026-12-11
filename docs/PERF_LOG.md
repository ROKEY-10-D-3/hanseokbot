# 성능 기록 (버전별)

측정값이 바뀐 변경만 한 줄씩 추가한다. 맨 아래가 최신. 고쳐 쓰지 말고 추가만 한다.
- 남길 때: 채택안 교체, 실험 후보 비교 결과(악화 포함), 측정표(LUT)·로봇 실측(시간·굵기·성공률) 변경
- 남기지 않을 때: 문서·리팩터링·설정 정리처럼 숫자가 안 바뀌는 변경
- 지표 이름은 고정: `err`(자동검사 오류 글자 수/650), `pass`, `iou`, `time_s`(작품 1개), `w_mae_mm`, `rmse_mm`, `succ`(성공률)
- 상세 근거는 링크한 폴더에. 여기에는 숫자 요약만.

| 날짜 | 커밋 | 구역 | 바꾼 것 | 지표 (전→후) | 판정 | 근거 |
|---|---|---|---|---|---|---|
| 2026-12-11 | 36ef57e | glyph | 기준선: Tegaki 기본값 | err 429, pass 184, iou 0.9651 | 기준 | glyph_data/outputs/tegaki_regen_v1 |
| 2026-12-11 | 36ef57e | glyph | Studio 설정(spur 0.45, junction 0.7) | err 429→394, iou 0.9651→0.9666 (보정 레퍼런스와 결합 시 err 309→312) | 기각 | glyph_data/outputs/ref_eval_v1/RESULTS.md |
| 2026-12-11 | 36ef57e | glyph | 팀원 레퍼런스만(rokey_refonly) | err 429→402, iou →0.9681 | 기각 | 같음 |
| 2026-12-11 | 36ef57e | glyph | gungseo-fix2 레퍼런스 + 되짚기 자르기(--no-drop) | err 429→299, pass 184→326, iou 0.9651→0.9633 | **채택** | 같음 |
| 2026-12-11 | (이번 커밋) | glyph | sujung(팀 수동 수정) + 같은 규칙 보정 2회 + 자르기 → gungseo-sujung-fix2 | err 299→291, pass 326→334, iou 0.9633→0.9633, 나빠진 글자 0 | **채택** | glyph_data/outputs/sujung_eval_v1/RESULTS.md |
| 2026-12-11 | (이번 커밋) | glyph | sujung 그대로 + 자르기 (보정 없음) | err 299→335 (채택안 대비) | 기각 | 같음 |
