# hangul_ext_v1 — 653자 밖 19자 추가 (2026-12-11)

HMI '내 이름 / 원하는 글자'에서 나올 가능성이 높은데 채택 glyphData(stroke_fix_v1 best, 653자)에 없던 글자.
- 대상: 곽 샘 톰 잭 셉 븐 첼 슐 꽃 봄 웃 쁨 믿 (우선) + 팽 솜 엽 흠 싶 녕 (다음)
- 결과: **19자 자동 검사 오류 0 (통과 18, 검토 1: 웃 R7), 19자 전부 그림으로 획순 확인.** 기존 653자는 바꾸지 않음(덮어쓴 글자 0).
- 채택 반영: `data/adopted.json` → `glyphData_best.json`(802항목, 한글 672), 레퍼런스 `data/references/hanseokbot-best-ext.strokes.json`, `hmi/static/available_chars.json` 672자.

## 지표 (현재 검사기, `scripts/evaluate.py --iou`)
| 대상 | 오류 | 검토 | 통과 | IoU | 넘침 | 부족 |
|---|---|---|---|---|---|---|
| stroke_fix_v1 best (653) | 191 | 40 | 422 | 0.9678 | 0.45% | 2.78% |
| **best_ext (672)** | 191 | 41 | 440 | 0.9676 | 0.45% | 2.81% |
| 추가 19자만 | 0 | 1 | 18 | 0.9585 | 0.39% | 3.77% |

평균 IoU가 0.0002 내려간 것은 새 19자 평균(0.9585)이 기존 평균보다 낮기 때문이다(기존 글자 값은 그대로).

## 과정
1. **hangul-writer 레퍼런스로 생성** (`reference.strokes.json` = hanseokbot-best + hangul-writer 19자 → `gen/`): 통과 7 / 검토 1 / 오류 11. 인쇄체 획이라 궁서체 ㅅ·ㅂ·ㅌ·ㅁ 갈림점이 틀림.
2. **채택 레퍼런스 조합** (`tools/compose_reference.py` → `reference_composed.strokes.json` → `gen_composed/`):
   새 글자 = (초성+중성이 같은 글자의 윗부분 획) + (받침이 같은 글자의 받침 획). 획 수가 표준과 같은 글자만 재료로 씀.
   16자 조합(곽←관+확, 샘←색+섬, 톰←톤+금, …), 븐·꽃·쁨은 재료가 없어 hangul-writer 그대로. → 통과 12 / 검토 1 / 오류 6, 획 수 일치 18/19.
3. **자동 편집** (`tools/run_autofix.py`: stroke_fix_v1의 `fix/autofix.py`를 `tools/common.py`로 경로만 바꿔 실행, 점 자르기·순서·방향만) → 글자별 선택(`tools/assemble.py`).
4. **그림 확인 후 수동 수정 8자** (`tools/hand.py`, 점 번호로 자르기·잇기·뒤집기만, 새 점 없음): 검사기는 통과했지만 그림에서 틀린 것 포함.
   - ㅅ·ㅊ 갈림점: 슐·솜(↙ 획이 왼아래에서 위로 거슬러 올라감), 꽃(↘ 획이 머리를 가져감)
   - ㅂ 순서(왼 | → 오른 | → 가운데 ─ → 아래 ─): 셉·븐·쁨·엽 (머리 꼬투리 분리, 왼 세로+아래가 ㄴ자 한 획)
   - 곽: ㄱ받침이 오른→왼, ㅏ 짧은 가로획이 기둥보다 먼저 → 6획으로 나눔
   - 웃: 자동 편집안은 ㅜ 세로를 가로보다 먼저 써서 조합안(검토 R7)을 씀. 샘·톰·첼·믿·봄도 그림 보고 조합안 지정(`--force`).

| 글자 | 1단계(hw) | 쓴 것 | 최종 | IoU |
|---|---|---|---|---|
| 곽 | 오류 5/6 | 수동 | 통과 6/6 | 0.971 |
| 샘 | 오류 8/8 | 조합 | 통과 8/8 | 0.958 |
| 톰 | 오류 6/8 | 조합 | 통과 8/8 | 0.945 |
| 잭 | 통과 7/7 | hw | 통과 7/7 | 0.966 |
| 셉 | 오류 7/9 | 수동 | 통과 9/9 | 0.935 |
| 븐 | 통과 6/6 | 수동 | 통과 6/6 | 0.955 |
| 첼 | 오류 8/10 | 조합 | 통과 10/10 | 0.946 |
| 슐 | 오류 8/8 | 수동 | 통과 8/8 | 0.970 |
| 꽃 | 통과 8/8 | 수동 | 통과 8/8 | 0.970 |
| 봄 | 오류 6/9 | 조합+자동(cut0@4b) | 통과 9/9 | 0.962 |
| 웃 | 검토 4/5 | 조합 | 검토 5/5 (R7 3-4획 들기) | 0.968 |
| 쁨 | 오류 12/12 | 수동 | 통과 12/12 | 0.941 |
| 믿 | 오류 6/6 | 조합 | 통과 6/6 | 0.937 |
| 팽 | 통과 8/8 | hw | 통과 8/8 | 0.973 |
| 솜 | 오류 6/7 | 수동 | 통과 7/7 | 0.969 |
| 엽 | 오류 8/8 | 수동 | 통과 8/8 | 0.942 |
| 흠 | 통과 7/7 | hw | 통과 7/7 | 0.972 |
| 싶 | 통과 7/7 | hw | 통과 7/7 | 0.956 |
| 녕 | 통과 5/5 | hw | 통과 5/5 | 0.976 |

그림: `final_19.png` (왼쪽 1단계 hw, 오른쪽 최종). 한계: 검사기·그림 확인은 획 순서·방향 기준이고, 로봇으로 써 본 것은 아니다.

## 재현 (`glyph_data/`에서)
도구: bun 1.4.5, Tegaki `bf18556`, mirodn/hangul-writer `cb82afa`(MIT), 폰트 sha256 `4e191bc3…7bea`. 실행 정보는 `gen*/RUN.txt`.
```bash
# hangul-writer 11,172자 중심선 (stroke_fix_v1/tools/hangul_writer, bun은 dump.ts를 바로 실행) → HW=hangul-writer.strokes.json
bun run dump.ts && python3 outputs/stroke_fix_v1/tools/hangul_writer/convert_to_tegaki.py hw_medians.json
C=곽샘톰잭셉븐첼슐꽃봄웃쁨믿팽솜엽흠싶녕; O=outputs/hangul_ext_v1
python3 $O/tools/merge_reference.py data/references/hanseokbot-best.strokes.json $HW $C $O/reference.strokes.json
python3 $O/tools/compose_reference.py data/references/hanseokbot-best.strokes.json $C $O/reference_composed.strokes.json
python3 $O/tools/merge_reference.py $O/reference_composed.strokes.json $HW 븐꽃쁨 $O/reference_composed.strokes.json
CHARS=$C scripts/run_tegaki.sh $O/gen          --reference-datasets punctuation --reference-file $O/reference.strokes.json
CHARS=$C scripts/run_tegaki.sh $O/gen_composed --reference-datasets punctuation --reference-file $O/reference_composed.strokes.json
python3 scripts/postprocess.py $O/gen/glyphData.json $O/glyphData.post.json --no-drop
python3 scripts/postprocess.py $O/gen_composed/glyphData.json $O/glyphData.composed.post.json --no-drop
cd $O
python3 tools/run_autofix.py 곽샘톰셉첼슐봄웃쁨믿솜엽 autofix_d4.json
python3 tools/run_autofix.py 곽톰셉첼슐봄웃믿솜 autofix_d7.json --depth 7 --beam 16
EXT_GLYPHS=$PWD/glyphData.composed.post.json python3 tools/run_autofix.py 곽셉슐봄쁨엽웃 autofix_composed_d7.json --depth 7 --beam 16
python3 tools/hand.py hand.json
python3 tools/assemble.py glyphData.ext.json hw=glyphData.post.json composed=glyphData.composed.post.json \
  auto:hwfix=autofix_d4.json auto:hwfix7=autofix_d7.json auto:compfix=autofix_composed_d7.json --hand hand.json \
  --force 웃=composed --force 샘=composed --force 톰=composed --force 첼=composed --force 믿=composed --force 봄=compfix
cd ../..
python3 outputs/stroke_fix_v1/tools/apply_patch.py outputs/stroke_fix_v1/glyphData_best.json $O/glyphData.ext.json $O/glyphData_best.json
python3 outputs/stroke_fix_v1/tools/apply_patch.py outputs/stroke_fix_v1/glyphData_best_hangul.json $O/glyphData.ext.json $O/glyphData_best_hangul.json
python3 scripts/evaluate.py best_ext $O/glyphData_best_hangul.json --iou --out $O/scores
```
레퍼런스 `hanseokbot-best-ext.strokes.json` = hanseokbot-best + 최종 19자 획(x, y 소수 1자리).

## 파일 SHA-256
| 파일 | SHA-256 |
|---|---|
| `glyphData_best.json` (로봇 입력, 802) | `b8d12fedd901883e88ca956062be5993aeeaae061b0f87c8a298f8c53b828b2a` |
| `glyphData_best_hangul.json` (672) | `c1d304974da8fbb50591a104fb4970a4876fc10ecd6b4de8e6725566437adf39` |
| `data/references/hanseokbot-best-ext.strokes.json` | `d37c94f1c48a8e851e8ab5df435dc384cfeec9c62818c100f6b0454878b9da85` |
| `reference.strokes.json` (hw 19자) | `9aae9500ce07a04b51a239cfda9d640dc97944b4eb4227b56c48f7a5ecea2fb8` |
| `reference_composed.strokes.json` | `60db1d87436f98c28d4569eb63063f824bd545655e5a086762beb3bf7170528c` |
