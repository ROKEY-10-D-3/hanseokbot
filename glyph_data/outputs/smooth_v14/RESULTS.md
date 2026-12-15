# smooth_v14 (후보, 2026-12-14)

입력 `outputs/smooth_v13/glyphData_best.json` → `scripts/fix_manual_v14.py` (원래 점만 자르기·잇기·순서 변경). 바뀐 글자 1자: **웃**(`fixes.json`).

웃의 받침 ㅅ을 것의 받침 ㅅ처럼 다시 놓았다.
- v13: 파임(5획)이 삐침보다 높은 왼쪽 위 혹(472,−236)에서 시작, ㅜ 세로 끝이 삐침 시작에 닿아 R7 검토.
- v14: [ㅜ 세로] [혹 = 삐침 머리 → 삐침 ↙] [삐침 중간 이음점(532,−173)에서 파임 ↘]. 버린 점은 ㅜ 세로 끝과 같은 점 1개.

| 지표 (12/14 검사기) | smooth_v13 | **smooth_v14** |
|---|---|---|
| 통과 / 검토 / 오류 (672자) | 670 / 1 / 1 | **671 / 0 / 1** |
| 표준 획순 일치 (653자, compare_standard) | 653 | 653 (웃은 표준에 없음) |
| 자모 정답 모두 맞음 (jamo_answer) | 671 | 671 |
| IoU | 0.959899 | 0.959902 |
| 웃 한 글자 IoU | 0.9617 | 0.9638 |

남은 것: 오류 벤(폰트 ㅂ 가운데 가로 −32°, X1 — 그대로 두기로 함), 자모 불일치 퇴(폰트 ㅗ 모양). 웃은 v13·v14·것을 나란히 그려 확인(`before_after.png`). **실제 로봇 확인 전.**

다시 만들기:
```
python3 scripts/fix_manual_v14.py outputs/smooth_v13/glyphData_best.json outputs/smooth_v14
python3 scripts/evaluate.py smooth_v14 outputs/smooth_v14/glyphData_best_hangul.json --iou --out outputs/smooth_v14/scores
python3 scripts/compare_standard.py /tmp/cmp v13=outputs/smooth_v13/glyphData_best.json v14=outputs/smooth_v14/glyphData_best.json
python3 scripts/jamo_answer.py /tmp/ja outputs/smooth_v14/glyphData_best_hangul.json   # docs/JAMO_ANSWER.md를 다시 씀 — 커밋하지 않을 땐 되돌림
```
