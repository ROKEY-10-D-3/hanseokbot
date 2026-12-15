# ext_v2 — 새 100자 만들기 (2026-12-15)

결과 데이터는 `../smooth_v15/`(= smooth_v14 + 100자). 이 폴더는 만든 과정과 도구다.

## 고른 글자
일상 단어 빈도(드라마·영화 대사 = OpenSubtitles 2018 자막, hermitdave/FrequencyWords, CC BY-SA 4.0)를 음절로 쪼개 센 순위에서, 상용 2,350자(KS X 1001) 안이고 smooth_v14에 없는 글자 상위 100자 (`chars.txt`). 근거·범위 표는 `../smooth_v15/RESULTS.md`.

## 과정 (`glyph_data/`에서)
1. **획순 레퍼런스 조합** (`tools/compose.py`): smooth_v14의 획을 중심선으로 바꾼 레퍼런스에서
   - 윗부분(초성+중성)이 같은 글자 + 받침이 같은 글자를 이어 붙임: 74자 (`ref_composed.strokes.donors.json`)
   - 윗부분 재료가 없으면 초성이 같은 글자의 초성 + 중성이 같은 글자의 모음 획: 20자 (죠 뭐 봐 괜 줘 봤 뭔 뇨 꺼 찍 쩌 쉬 줬 쎄 춰 놔 뛰 빼 훨 쉽)
   - 재료가 없는 ㅒ·겹받침 ㅀ ㄵ 6자(얘 걔 싫 앉 잃 옳)는 hangul-writer(MIT, cb82afa) 획순
   - 기존 `hangul_ext_v1/tools/compose_reference.py`는 받침 ㅆ·ㄲ에서 멈춰서 새로 썼다(획 수를 표준 획 수의 차로 셈).
2. **Tegaki 생성** (bf18556): 조합 레퍼런스(`gen_composed`)와 비교용 hangul-writer 레퍼런스(`gen_hw`)로 100자씩.
3. **채택안과 같은 후처리** (`tools/stages.py`): postprocess --no-drop → smooth_strokes --slope 1.0 → fix_jamo_bars → unify_jieut_touch → ㅅ 머리(fix_manual_v13). 단계마다 검사기·표준 획순(hangul-writer 11172자)·자모 정답·IoU를 셈(`stages.json`).
   - 조합 레퍼런스 쪽이 훨씬 나음: 끝 단계에서 검사기 통과 + 표준 일치 82자(hangul-writer 쪽 61자).
4. **고르기** (`tools/pick.py`): 글자마다 모든 검사를 통과한 후보 중 IoU가 높은 것 → 82자 (`picked_log.json`).
5. **손 편집 18자** (`tools/hand.py`, 원래 점만 자르기·뒤집기·잇기·순서 바꾸기, 버린 점 = 이음점·되짚는 조각):
   돼 뭐 냥 봤 뭔 빨 싫 찍 쉬 잃 줬 쁘 뛰 빼 짝 쨌 섹 옳. 주로 두 ㅈ 가로가 한 획(찍 짝), ㅁ 아래 가로가 붙음(뭐 뭔), ㅎ 꼭지가 기둥 끝에 붙음(싫 잃), ㅅ 파임이 삐침을 거슬러 시작(쉬 쨌). 뛰는 hangul-writer 후보의 둘째 ㄷ 가로가 24° 올라가(X1) 조합 후보의 그 획과 합침.
6. **합치기 + ㅅ 머리 다시 걸기** (`tools/assemble.py`) → `../smooth_v15`. 4의 고르기가 IoU가 조금 높은 '규칙 전 단계'를 고른 7자(좀 셨 씀 잊 늦 춰 즐)는 ㅅ·ㅈ·ㅊ 머리가 파임에 붙어 있었다(사용자 지적: 셨). 검사기·표준·자모가 못 잡는 차이라, 합칠 때 마지막에 이 규칙을 다시 걸고 검사를 다시 한다. 다음에 글자를 추가할 때도 같다.
   100자 모두 검사기 통과·표준 획순 일치·자모 정답, 그림 확인(`../smooth_v15/new_100.png`, `../smooth_v15/siot_before_after.png`).

준비: Tegaki·bun은 glyph_data/README "준비" 절차. hangul-writer 11172자 표준은 `outputs/stroke_fix_v1/tools/hangul_writer/dump.ts`로 만들고(저장소의 650자 표준과 653/653 같음 확인) 크기 때문에 올리지 않음.
