# smooth_v16 다시 채점 — 검사기 '벤' 예외 (2026-12-16)

글자 데이터는 [smooth_v16](../smooth_v16/RESULTS.md) 그대로이고 **검사기만 바꿔 다시 채점**했다. `data/adopted.json`의 `scores`가 이 결과를 가리킨다.

| | 이전 검사기 | 벤 예외 |
|---|---|---|
| 통과 / 검토 / 오류 | 771 / 0 / 1 | **772 / 0 / 0** |
| 평균 IoU | 0.986799 | 0.986799 |

- 벤의 3획(ㅂ 가운데 가로)은 조선궁서체에서 −33°로 기울어, 왼→오른으로 바르게 그어도 "거꾸로"(R2·X1)로 걸렸다. 획 순서·방향은 표준 획순과 같고 그림으로도 확인했다.
- 예외는 **벤의 3획, −40°까지**만이다(`checker.py`의 `SLANTED_BAR`). 다른 글자와 다른 획의 기준은 −30° 그대로다. 채점 결과에서 달라진 글자는 벤 하나다.
- HMI `blocked_chars.json`이 1자(벤) → 0자가 됐다. 로봇 실기에서 벤을 써 본 것은 아니다.

입력: `outputs/smooth_v16/glyphData_best_hangul.json` (sha256 2bf3cbb27ad96c60…)
```
cd glyph_data
python3 scripts/evaluate.py smooth_v16 outputs/smooth_v16/glyphData_best_hangul.json --iou --out outputs/smooth_v16_ben/scores
```
