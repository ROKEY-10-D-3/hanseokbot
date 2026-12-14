# 성능 기록 (버전별)

측정값이 바뀐 변경만 한 줄씩 추가한다. 맨 아래가 최신. 고쳐 쓰지 말고 추가만 한다.
- 남길 때: 채택안 교체, 실험 후보 비교 결과(악화 포함), 측정표(LUT)·로봇 실측(시간·굵기·성공률) 변경
- 남기지 않을 때: 문서·리팩터링·설정 정리처럼 숫자가 안 바뀌는 변경
- 지표 이름은 고정: `err`(자동검사 오류 글자 수/650), `pass`, `iou`, `time_s`(작품 1개), `w_mae_mm`, `rmse_mm`, `succ`(성공률)
- 상세 근거는 링크한 폴더에. 여기에는 숫자 요약만.
- **현재 쓰는 버전 = 구역별로 가장 아래의 '채택' 줄.** 같은 기준에서 더 좋은 후보가 나오면 새 '채택' 줄을 추가해 교체한다(이전 줄은 고치지 않음).

| 날짜 | 커밋 | 구역 | 바꾼 것 | 지표 (전→후) | 판정 | 근거 |
|---|---|---|---|---|---|---|
| 2026-12-11 | 36ef57e | glyph | 기준선: Tegaki 기본값 | err 429, pass 184, iou 0.9651 | 기준 | glyph_data/outputs/tegaki_regen_v1 |
| 2026-12-11 | 36ef57e | glyph | Studio 설정(spur 0.45, junction 0.7) | err 429→394, iou 0.9651→0.9666 (보정 레퍼런스와 결합 시 err 309→312) | 기각 | glyph_data/outputs/ref_eval_v1/RESULTS.md |
| 2026-12-11 | 36ef57e | glyph | 팀원 레퍼런스만(rokey_refonly) | err 429→402, iou →0.9681 | 기각 | 같음 |
| 2026-12-11 | 36ef57e | glyph | gungseo-fix2 레퍼런스 + 되짚기 자르기(--no-drop) | err 429→299, pass 184→326, iou 0.9651→0.9633 | **채택** | 같음 |
| 2026-12-11 | 458a62a | glyph | sujung(팀 수동 수정) + 같은 규칙 보정 2회 + 자르기 → gungseo-sujung-fix2 | err 299→291, pass 326→334, iou 0.9633→0.9633, 나빠진 글자 0 | **채택** | glyph_data/outputs/sujung_eval_v1/RESULTS.md |
| 2026-12-11 | 458a62a | glyph | sujung 그대로 + 자르기 (보정 없음) | err 299→335 (채택안 대비) | 기각 | 같음 |
| 2026-12-11 | 4867501 | glyph | 검사기 변경: ㅈ3·ㅊ4, R4 예외(쌍자음·겹받침, ㅓㅔㅕㅖ 가로획), X1·X2 — 작업 후보로 측정 | 작업 후보 err 306, pass 308, iou 0.9669 (이전 기준 채택안과 직접 비교 불가) | 기준 | glyph_data/docs/STROKE_FIX_NOTES.md |
| 2026-12-11 | be6a415 | glyph | stroke_fix_v1: 수정 137자 + 글자별 선택(오류 최소→IoU) → glyphData_best (653자) | err 306→191, pass 308→422, iou 0.9669→0.9678, 시연 45자 오류 0 | 후보 (채택안 같은 기준 비교 전) | glyph_data/outputs/stroke_fix_v1/RESULTS.md |
| 2026-12-11 | be6a415 | glyph | 채택 교체: stroke_fix_v1 best (글자별 선택 + 수정 137자, 653자) | err 191, pass 422, iou 0.9678 (현재 검사기). 이전 채택 fixsujung2+cut은 이전 검사기 err 291·iou 0.9633, 같은 기준 재채점 못 함 | **채택** | glyph_data/outputs/stroke_fix_v1/RESULTS.md |
| 2026-12-11 | 334916b | glyph | 채택 비교: stroke_fix_v1 best vs 이전 채택 fixsujung2+cut | iou 0.9633→0.9678 (글자별 +209/=407/−34), 이전 검사기 err 291 vs 300 (best 중 85자 ㅈ·ㅊ R1만) | 기록 | glyph_data/outputs/stroke_fix_v1/RESULTS.md |
| 2026-12-11 | 2cb311b | glyph | 채택 교체: hangul_ext_v1 = stroke_fix_v1 best + 653자 밖 19자(조합 레퍼런스→Tegaki→자동·수동 수정, 그림 확인) | 653→672자, err 191→191, pass 422→440, iou 0.9678→0.9676 (새 19자: err 0, pass 18, iou 0.9585) | **채택** | glyph_data/outputs/hangul_ext_v1/RESULTS.md |
| 2026-12-11 | 0404084 | glyph | 검사기 X3(기둥 가로지르기) 추가 + stroke_order_v1: fix_pillar_crossing.py로 22자 획 나누기 (자음 → 기둥 → 곁획) | 현재 검사기 기준 hangul_ext_v1 err 203, pass 429, iou 0.967555 → err 191, pass 441, iou 0.967556 (X3 23→1 탈, 나빠진 글자 0) | 후보 (실기 확인 후 채택 제안) | glyph_data/outputs/stroke_order_v1/RESULTS.md |
| 2026-12-12 | ae85b55 | glyph | 검사기 X4(ㄷㅌㄹ 가로획 거꾸로 꺾기) 추가 + stroke_order_v2: fix_hook_stroke.py로 10자 나누기 (가로획 왼→오른 → ㄴ) | X4 포함 검사기 기준 hangul_ext_v1 err 203, pass 429 / stroke_order_v1 err 191, pass 441 → v2 err 183, pass 449, iou 0.96756 동일 (X4 13→3, 나빠진 글자 0) | 후보 (실기 확인 후 채택 제안) | glyph_data/outputs/stroke_order_v2/RESULTS.md |
| 2026-12-12 | ae85b55 | glyph | 채택 교체: stroke_order_v2 (hangul_ext_v1 + X3 22자 + X4 10자, 672자). 현재 검사기로 다시 채점 | err 203→183, pass 429→449, iou 0.967555→0.967556, 나빠진 글자 0, 시연 45자 오류 0 | 채택 | glyph_data/outputs/adopt_stroke_order_v2/RUN.txt |
| 2026-12-13 | 296e90b | brush_lut | 새 붓펜 깊이↔굵기 측정표 (한 장 42개, 0점 −1.1, 40 mm/s 가로선, 실제 34~37 mm/s). 글씨에 적용: 굵기 배율 = 가장 굵은 획 110 단위 → 2.14 mm | 직선 비례 → 측정표. 굵기 0.44~2.14 mm, 반복 std 최대 0.20 mm, 열 차이 3열−1열 0.2~0.35 mm. 염창식 최대 깊이에 붙는 점 141/231 → 2/231 | **채택** | brush_lut/data/2026-12-13/ |
| 2026-12-13 | 868c825 | ros2 | 재분할 구간 1.05 mm 이상(1 mm 미만이면 로봇이 등속 거부), --resample 기본 1.5 | 획 평균 속도(목표 40) 9~10 → 중앙 26.5, 20 mm 이상 획 30 mm/s. 등속 거부 경고 획마다 → 33획 중 1 | **채택** | docs/2026-12-13/TROUBLESHOOTING.md ⑤ |
| 2026-12-13 | da1a91b | brush_lut | 속도 20 mm/s·가속 100 + 그 속도 측정표(깊이 0~2.2, 둘째·셋째 바퀴), 최대 깊이 2.2 | 측정표 굵기 0.52~2.01 mm(40 mm/s 표 0.44~2.14), 반복 std 최대 0.20 → 0.10 mm. 글씨 획 평균 속도 중앙 15.0(90% 20.8), 떨림 줄어듦(사진) | **채택** | brush_lut/data/2026-12-13_v20/ |
| 2026-12-13 | 21067c4 | ros2_ws | 끌림 보상 --drag-k 1.0 ("첫사랑 봄날" 3줄 비교, 15 mm/s) | "랑" ㅇ 구멍/바깥 지름 0.42(1줄)·0.46(2줄 보정 없음) → 0.55, 구멍 중심 어긋남 0.14·0.11 → 0.08 ×지름. 꺾임 바깥 작은 뿔 | 후보 (기본 꺼짐) | brush_lut/data/2026-12-13/raw/12078.jpg (git 제외) |
| 2026-12-13 | 1be0998 | glyph | 검사기 R1 변경: 획 수 부족(이어 쓴 획)도 오류 (기준 = 교과서 획순 + 궁서체 모양). 채택안 stroke_order_v2 재채점 | err 183→207, pass 449→449, 검토 40→16, iou 0.96756 동일. 바뀐 24자 모두 실제로 획을 이어 쓴 것(그림 확인 8자), 시연 45자 오류 0 유지 | 기준 | glyph_data/outputs/checker_r1_v1/RESULTS.md |
| 2026-12-13 | 2455357 | ros2_ws | 채택 교체: 시작 깊이 경사 --start-slope 0.5(진입 = 첫 먹 높이 위 0.5 mm) + 획 속도 6 mm/s ("고운 마음" 3줄, 사진 12081, 사용자 결정: 느린 쪽이 더 고움) | 깊이 오차 획 가운데 중앙 +0.22→+0.03 mm(95% +0.53→+0.24), 최대 깊이 2.47→2.14(한계 2.2), 닿을 때 하강 19.0→5.5 mm/s, xy 이탈 95% 0.35→0.34, 획 평균 속도 15.4→5.9, 쓰는 시간 22→50 s. 시험 때 6 mm/s는 등속 거부로 생긴 속도(경사·속도 효과 혼입, 2455357에서 진입 고침 → --speed 6 등속은 실기 확인 전). 측정표는 20 mm/s로 잼 | **채택** | docs/2026-12-13/TROUBLESHOOTING.md ⑧ 시험 3 |
| 2026-12-13 | 7d9189b | glyph | 후보 smooth_v7: 채택안 획 다듬기(머리·꼬리 되짚기 자름, 중간 짧은 되짚기·폭 0 돌기 자름, 폭 기울기 ≤1.0, 기둥→받침 ㄱ 나눔 10자). 획 수 그대로 | err 207→125, pass 449→542, iou 0.9676→0.9604, 되돌아가는 획 203→41, 자모 정답 일치 437→493 | 후보 (실기 확인 전) | glyph_data/outputs/smooth_v7/RESULTS.md |
| 2026-12-13 | 37dfbe1 | glyph | 후보 smooth_v8: smooth_v7 + ㄷ(ㅡ·ㄴ)·ㄹ(ㄱ·ㅡ·ㄴ)·ㅌ(ㅡ·ㅡ·ㄴ)을 정답 획으로 다시 자름 43자 (fix_jamo_bars.py) | err 125→107, pass 542→561, iou 0.9604→0.9602, ㄷ·ㄹ·ㅌ 정답 일치 35/39·102/142·24/37 → 38/39·137/142·34/37, 자모 정답 일치 493→521 | 후보 (실기 확인 전) | glyph_data/outputs/smooth_v8/RESULTS.md |
| 2026-12-13 | 61f7ed4 | glyph | 후보 smooth_v9: smooth_v8 + 남은 ㄷㄹㅌ 8자(됐 롭 룡 륙 릉 탈 퇴 티) 다시 자름 — 먹 밖 점 빼기, 모음 곁획·ㅏ 기둥 떼기 (fix_jamo_bars.py) | err 107→103, pass 561→566, iou 0.9602→0.9602, ㄷ·ㄹ·ㅌ 정답 일치 38/39·137/142·34/37 → 39/39·141/142·37/37, 자모 정답 일치 521→526, 나빠진 글자 0 | 후보 (실기 확인 전, v8 대체) | glyph_data/outputs/smooth_v9/RESULTS.md |
| 2026-12-13 | 504b659 | glyph | 후보 smooth_v10: smooth_v9 + ㅂ(왼 세로·오른 세로·가운데 가로·아래 가로) 다시 자르기 28자 + 됐 수동 편집 (fix_jamo_bars.py) | err 103→84, pass 566→585, iou 0.9602→0.96006(형상 기준 0.96008에 0.00002 미달), ㅂ 정답 일치 24/72→52/72, 자모 정답 일치 526→543, 나빠진 글자 0 | 후보 (실기 확인 전, v9 대체, 사용자 결정: 획 순서·방향·개수 우선) | glyph_data/outputs/smooth_v10/RESULTS.md |
| 2026-12-13 | 1edb93a | ros2_ws | 사진 채점 기준값(score_photo.py, 사진 12083 "가을 노래", 6 mm/s + 경사 0.5, 칸 25 mm, 표식 없어 길들이기 선 닮음 변환) | 1줄 stroke_order_v2: iou 0.653, 넘친 먹 0.04, 빠진 먹 0.32, 굵기 비(먹/폰트) 0.74 / 2줄 smooth_v6: iou 0.658, 0.05, 0.31, 0.78 | 기준 | ros2_ws/tools/score_photo.py, 트러블슈팅 12/13 ⑬ |
| 2026-12-13 | 1c28fe8 | glyph | 후보 smooth_v11: smooth_v10 + 자모 단위 자르기·뒤집기·다시 놓기 108자(ㅂ ㅁ ㅎ ㅅㅈㅊ 쌍자음·겹받침, 모음·후처리 단계) + 검사기 오판 4종·자모 대조 짧은 점 수정 (fix_jamo_bars.py, checker.py, jamo_answer.py) | 새 검사기 기준 err 88→15, pass 581→653, iou 0.96006→0.95983(형상 기준 0.96008에 0.00025 미달), 자모 정답 548→635. 검사기 변경만으로 smooth_v10 err 84→88, stroke_order_v2 err 207→213 | 후보 (실기 확인 전) | glyph_data/outputs/smooth_v11 |
| 2026-12-14 | 1485b95 | glyph | 후보 smooth_v12: smooth_v11 + 표준 획순(hangul-writer) 순서·방향 31자(그림 확인한 것만) + ㅈ·ㅊ 삐침을 가로에 닿게 19자 + 손 편집 14자(ㅇ 한 획 엔 웠 헬 혈 홉, 텔 쇄 솔 꾸 늄 분 벤 째 쪽) + 검사기 R3 받침 영역 보정 (fix_order_by_standard.py, unify_jieut_touch.py, fix_manual_v11.py, checker.py) | 12/14 검사기 기준 err 17→14, pass 651→654, iou 0.95983→0.95985, 표준 획순 일치 603→641/653, 자모 정답 635→645. 검사기 변경만으로 smooth_v11 err 15→17(많 및 빛 않: 받침 점 순서 오류를 새로 잡음), stroke_order_v2 err 213→215. 나빠진 글자: 벤 X1(폰트 ㅂ 가운데 가로가 −32°라 왼→오른으로 그으면 ↗) | 후보 (실기 확인 전) | glyph_data/outputs/smooth_v12/RESULTS.md |
