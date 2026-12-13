# checker_r1_v1 — 이어 쓴 획(획 수 부족)을 오류로 (2026-12-13)

결정: 획순 기준 = 교과서 획순 + 조선궁서체 모양. 이어 쓴 획은 인정하지 않음 → `checker.py` R1에서 획 수가 기준보다 적어도 오류.
자모별 확정(ㅎ·ㅊ 점 →, ㅍ, ㅋ, ㅇ, ㅓㅕ, ㅗㅛ): `docs/JAMO_UNIFY_DESIGN.md` §3.2.

## 명령
```
python3 scripts/evaluate.py before outputs/stroke_order_v2/glyphData_best_hangul.json --out outputs/checker_r1_v1/scores        # 변경 전 검사기
python3 scripts/evaluate.py after  outputs/stroke_order_v2/glyphData_best_hangul.json --iou --out outputs/checker_r1_v1/scores  # 변경 후
```
입력: 채택안 stroke_order_v2 (`data/adopted.json`), 커밋 64d23f0 + 작업 트리의 checker 변경.

## 결과 (채택안 672자)
| | 통과 | 검토 | 오류 | IoU |
|---|---|---|---|---|
| 변경 전 | 449 | 40 | 183 | 0.96756 |
| 변경 후 | 449 | 16 | 207 | 0.96756 |

- 검토 → 오류 24자 (모두 R1 획 수 부족): 값 에 예 옛 웠 졌 좌 죄 째 쪽 쳐 촉 총 최 축 충 측 층 품 혜 혼 홈 화 회
- 그림 확인 8자(`changed.png`: 에 예 최 혼 화 품 값 좌): 모두 실제로 획을 이어 씀 — ㅇ+곁획(에·예), ㅈ·ㅊ 삐침+파임을 ∧ 한 획(최·좌), ㅇ+ㅗ 세로(혼·화), ㅁ·ㅅ 안 획 이음(품·값). 나머지 16자는 그리지 않음.
- 시연 45자: 판정 변화 없음, 오류 0.
- 이 24자는 자모 통일 버전(JAMO_UNIFY)에서 템플릿으로 고칠 대상.
