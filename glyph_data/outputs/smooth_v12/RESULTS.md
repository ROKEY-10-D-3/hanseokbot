# smooth_v12 — v11 획순 표준 맞춤·ㅈㅊ 통일·ㅇ 한 획·손 편집 (2026-12-14, 후보, 실기 전)

## 만든 순서 (각 단계 폴더에 RUN.txt)
| 단계 | 폴더 | 스크립트 | 고친 글자 |
|---|---|---|---|
| 0 | smooth_v11 | (공식 v11, a0e364c) | — |
| 1 | order_std_v11 | `fix_order_by_standard.py --only …` | 31자: 끝 많 며 명 및 바 반 배 베 벤 본 빛 속 손 송 숙 순 술 숭 슈 슨 승 욕 용 원 윈 졌 준 쳐 혈 환 (표준과 다른 38자 중 그림으로 맞게 고쳐진 것만. 뺀 것: 꾸 늄 먹 솔 엔 텔 → 손 편집, 먹은 원래가 맞음) |
| 2 | jieut_touch_v11 | `unify_jieut_touch.py` | 19자: 초성 ㅈ·ㅊ 삐침(가로 다음 획)이 가로에서 시작하게. (A) 파임이 가로에서 시작하던 것 → 가로~이음점 조각을 삐침 앞으로(졸 종 좋 죽 준 줄 중 즉 촌 추 춘 취) (B) 삐침이 가로 아래에서 시작 → 사이가 폰트 먹 안일 때 가로 위 점 1개 추가(촉 총 축 충 측 층 주) |
| 3 | smooth_v12 | `fix_manual_v11.py` | 14자: ㅇ 한 획(엔 웠 혈: 두 획에 나뉨·곁획과 이어짐 / 헬 홉: 위쪽 다시 긋기 뺌), 텔(ㅌ 가운데와 ㅔ 곁획 나눔), 쇄 솔(ㅅ 머리를 삐침에), 꾸(ㄱ과 ㅜ 세로 나눔), 늄(ㅠ·ㅁ 나눔), 분(ㅂ 왼 세로 먼저), 벤(ㅂ 다시 짜기), 째 쪽(ㅉ 두 가로 나눔) |

원래 점만 쓴다(자르기·뒤집기·잇기·순서). 뺀 점은 겹치는 이음점·다시 긋는 조각뿐, 더한 점은 (B)의 7자에 1개씩(폰트 먹 안 확인).

## 측정 (12/14 검사기 = R3 받침 영역 보정, EVALUATION.md R3)
| | smooth_v11 | smooth_v12 |
|---|---|---|
| 검사기 통과 / 검토 / 오류 | 651 / 4 / 17 | **654 / 4 / 14** |
| IoU | 0.95983 | 0.95985 |
| 표준 획순(hangul-writer) 일치 / 획 수 다름 / 순서·방향 다름 (653자) | 603 / 12 / 38 | **641 / 11 / 1** (먹: 표준 대조 오탐, 그림상 맞음) |
| 자모 정답 모두 맞음 (jamo_answer.py) | 635 | **645** |
| ㅈ·ㅊ 삐침 시작이 가로에서 30 fu 넘게 떨어진 글자 | 19 | 0 |
| ㅇ이 한 획이 아닌 글자 | 5 | 0 |

검사기 변경만의 효과: smooth_v11 오류 15→17(많 및 빛 않 — 받침 ㅊ·ㅎ 점이 모음보다 먼저 오던 것을 새로 잡음), stroke_order_v2 213→215. 원 윈 환의 R3 오탐(ㅜ 세로·ㅗ 가로가 받침 높이까지 내려옴)은 없어짐.

## 나빠진 것·남은 것
- 벤: 오류 X1·R2. 폰트의 ㅂ 가운데 가로가 왼 세로에서 −32°로 올라가는 사선이라(형제 글자 베 배 −11°), 표준대로 왼→오른으로 그으면 ↗ 규칙(−30° 한계)에 걸림. v11은 이 획을 오른→왼으로 그어 왼 세로·아래 가로와 이었음.
- 쪽: 획 수 8 < 9 (ㅗ 세로가 데이터에 없음, v11부터).
- 실기 확인 전. 채택하려면 adopted.json·DEMO_GLYPHS.md·PERF_LOG 채택 줄.

## 다시 만들기 (glyph_data/에서)
```
python3 scripts/fix_order_by_standard.py outputs/smooth_v11/glyphData_best.json outputs/order_std_v11 --only 끝많며명및바반배베벤본빛속손송숙순술숭슈슨승욕용원윈졌준쳐혈환
python3 scripts/unify_jieut_touch.py outputs/order_std_v11/glyphData_best.json outputs/jieut_touch_v11
python3 scripts/fix_manual_v11.py outputs/jieut_touch_v11/glyphData_best.json outputs/smooth_v12   # 작업 때 이름 manual_v11
python3 scripts/evaluate.py smooth_v12 outputs/smooth_v12/glyphData_best_hangul.json --iou --out outputs/smooth_v12/scores
python3 scripts/compare_standard.py /tmp/cmp v11=outputs/smooth_v11/glyphData_best.json v12=outputs/smooth_v12/glyphData_best.json
python3 scripts/jamo_answer.py /tmp/ja outputs/smooth_v12/glyphData_best_hangul.json   # docs/JAMO_ANSWER.md를 다시 씀 — 커밋하지 않을 땐 되돌림
```
중간 단계 glyphData는 커밋하지 않음(위 명령으로 다시 만듦, RUN.txt에 입력 해시).

그림: `before_after.png` (위 표준, 가운데 v11 공식, 아래 smooth_v12).
