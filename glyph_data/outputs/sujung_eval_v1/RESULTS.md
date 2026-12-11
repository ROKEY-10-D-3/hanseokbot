# sujung 레퍼런스 평가 (2026-12-11)

기준: docs/EVALUATION.md (변경 없음). 채점 `scripts/evaluate.py --iou`, 순위 `scripts/score_all.py --dir outputs/ref_eval_v1/scores --dir outputs/sujung_eval_v1/scores`.
입력: `data/references/sujung.strokes.json` (팀 수동 수정본, sha256 5f4ba755…8fe0). rokey 레퍼런스와 비교해 39자(주로 ㅜ·ㅠ·ㅝ·ㅟ 계열)가 다름.

## 명령
```
scripts/run_tegaki.sh outputs/sujung_eval_v1/gen/sujung --reference-datasets punctuation --reference-file data/references/sujung.strokes.json
python3 scripts/build_reference.py outputs/sujung_eval_v1/gen/sujung/glyphData.json outputs/sujung_eval_v1/refs/fix_sujung.strokes.json fix_sujung
scripts/run_tegaki.sh outputs/sujung_eval_v1/gen/fixsujung --reference-datasets punctuation --reference-file outputs/sujung_eval_v1/refs/fix_sujung.strokes.json
python3 scripts/build_reference.py outputs/sujung_eval_v1/gen/fixsujung/glyphData.json outputs/sujung_eval_v1/refs/fix_sujung2.strokes.json fix_sujung2
scripts/run_tegaki.sh outputs/sujung_eval_v1/gen/fixsujung2 --reference-datasets punctuation --reference-file outputs/sujung_eval_v1/refs/fix_sujung2.strokes.json
python3 scripts/postprocess.py outputs/sujung_eval_v1/gen/fixsujung2/glyphData.json outputs/sujung_eval_v1/post/fixsujung2_cut.json --no-drop
```

## 순위 (650자)
| 순위 | 후보 | 통과 | 검토 | 오류 | 획 수=기준 | IoU | 넘침 | 부족 | 형상 기준 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | **fixsujung2+cut (채택)** | 334 | 25 | 291 | 461 | 0.9633 | 0.46% | 3.23% | 통과 |
| 2 | fix2+cut (이전 채택) | 326 | 25 | 299 | 449 | 0.9633 | 0.46% | 3.23% | 통과 |
| 3 | sujung+cut | 292 | 23 | 335 | 443 | 0.9632 | 0.46% | 3.24% | 통과 |
| 4 | fixsujung2 | 271 | 25 | 354 | 461 | 0.9681 | 0.41% | 2.79% | 통과 |
| 5 | fix2 | 264 | 25 | 361 | 449 | 0.9681 | 0.41% | 2.79% | 통과 |
| 6 | default | 184 | 37 | 429 | 455 | 0.9651 | 0.69% | 2.83% | 통과 |

## 글자별 비교 (fixsujung2+cut vs fix2+cut)
- 오류 → 비오류 8자: 교 군 누 늄 두 우 짜 푸. 비오류 → 오류 0자. 레퍼런스가 다른 글자는 40자.
- 육안(improved.png): 7자는 획 순서·방향이 바르게 바뀜. **교는 ㅛ의 두 점 순서가 오른쪽→왼쪽으로 여전히 틀림**(검사기 미검출, ㅛ 점 순서 규칙 없음).
- sujung을 보정 없이 쓰면 이전 채택안보다 오류 36자 많음 → 수동 수정과 규칙 보정을 함께 써야 효과가 있음.
- 시연 고정 목록 42자 오류: 15 → 14자 (우 해결). 남은 오류: 랑로루벽복수장정제조족지진행.
