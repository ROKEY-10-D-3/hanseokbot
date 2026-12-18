# 프로젝트 맥락 (진행 상태·결정·수치)

glyph_data(글자 데이터)의 현재 상태 요약. LLM은 glyph_data 작업 때만 필요한 절을 읽는다. 방식·단계는 `DEVELOPMENT_PLAN.md`, 평가 기준은 `EVALUATION.md`.
경로는 `glyph_data/` 기준. 저장소: https://github.com/ROKEY-10-D-3/hanseokbot (공개, 프로젝트명 한석봇/HANSEOKBOT)
마지막 갱신: 2026-12-18 (채택안 smooth_v18로 교체 — ㄹ 받침 61자 기둥 끝·ㅌ 모양 통일, 바뀐 글자 실기 전). 저장소 전체 상태는 `docs/STATUS.md`.

## 범위
- 상위 프로젝트: 한석봇(HANSEOKBOT). 두산 M0609 + RG2 + 카트리지 붓펜으로 조선궁서체 한글 쓰기 (ROS 2, 1주, Notion 제출).
- `glyph_data/`: **오프라인 획 데이터 생성·검증**까지. 로봇 실행·mm 변환은 `ros2_ws/`, 누름 깊이 LUT는 `brush_lut/`(둘 다 범위 밖).
- 측정하지 않은 Z·힘·자세를 만들지 않는다. width는 잉크 폭이지 압력이 아니다.

## 현재 채택안 (2026-12-15 교체)
- **`smooth_v18`** (2026-12-18, 사용자 결정, `data/adopted.json`): v17에서 ㄹ 받침 61자의 모음 기둥 끝을 ㄹ 윗선에 맞추고(목부터 목 굵기, 기둥끝−ㄹ윗선 −32~+59 → 0), 탈·텔 ㅌ 가운데 가로와 ㅌ 15자의 셋째 획 시작(가운데 가로 위로)을 고침. 바뀐 글자 74, IoU 0.986766→0.986714, 판정 변화 0, 실기 전. 교훈: 같은 자모가 글자마다 다르게 그려지는지 보는 검사기 규칙이 없어 사용자가 눈으로 찾음. `outputs/smooth_v18/RESULTS.md`.
- `smooth_v17` (2026-12-17, 이전 채택): v16에서 율·윌·월·률·될·달·활·훨의 모음 기둥이 ㄹ 안까지 내려가던 것만 고침. IoU 0.986799→0.986766, 판정 변화 0, 고친 글자 실기 전. 교훈: 기둥이 받침과 겹치는지 보는 검사기 규칙이 아직 없다. `outputs/smooth_v17/RESULTS.md`.
- `smooth_v16` (2026-12-15~17, 이전 채택안): v15 획 개수·순서·방향 그대로, 위치·폭만 v3 내접원 중심선과 점 조정으로 폰트에 맞춤(`scripts/fit_shape_v3.py`). IoU 0.959679→0.986799(내려간 글자 0), 판정 변화 0. 교훈: v15에는 검사기·표준 획순·자모 정답이 못 잡는 획 경계 오류(급의 ㅂ 머리, 됩의 ㅗ 세로, 협·봇·궁·최 등)가 남아 있다 → v16에서 772자를 모두 그려 보고 고침(`scripts/fix_stroke_joins.py`). 12/15 채택(사용자 결정, 실기 전). 짧은 획이 v15보다 얕게 눌릴 수 있어 실기에서 빨·묻·됩·욕·폭을 먼저 확인. `outputs/smooth_v16/RESULTS.md`.
- 바탕 **`smooth_v15`** (2026-12-15, 이전 채택): smooth_v14 + 자주 쓰는 글자 100자(일상 단어 = 드라마·영화 대사 음절 빈도 상위, KS X 1001 안) → 772자, 로봇 입력 `outputs/smooth_v15/glyphData_best.json`(902항목). 만든 방법 `outputs/ext_v2/`(smooth_v14 획순 조합 레퍼런스 → Tegaki → 채택안과 같은 후처리 → 82자 자동·18자 손 편집 → ㅅ 머리 규칙 7자). 새 100자 검사기·표준 획순·자모 정답 모두 맞음, 그림 확인. 772자 오류 1(벤) / 통과 771, IoU 0.959679. 쓸 수 있는 일상 단어 88.2→97.6%, 사람 이름 99.0→99.2%. `outputs/smooth_v15/RESULTS.md`.
  - 교훈: 고르기(pick.py)가 IoU가 조금 높은 ㅅ 머리 규칙 전 단계를 고르면 머리가 파임에 붙는다(셨, 사용자 지적). 검사기·표준·자모가 못 잡으므로 글자를 추가할 때는 마지막에 siot_heads를 다시 건다(`ext_v2/tools/assemble.py`).
- 바탕 **`smooth_v14`** (2026-12-14, 이전 채택): smooth_v13 + 웃 받침 ㅅ을 것처럼(혹 = 삐침 머리, 파임은 삐침 중간에서, `scripts/fix_manual_v14.py`) → 로봇 입력 `outputs/smooth_v14/glyphData_best.json`. 오류 1(벤) / 검토 0 / 통과 671, IoU 0.959902. `outputs/smooth_v14/RESULTS.md`.
- 바탕 **`smooth_v13`** (2026-12-14, 이전 채택): smooth_v12 + ㅅ·ㅈ·ㅊ 머리를 삐침 앞으로(규칙 20자: 쓰 갔 있 갖 찾 …) + 손 편집 28자(기둥/받침 ㄱ 나누기 렉 젝 텍 학 확 획 먹, 겹받침 값 없 않 밖, 룹 품 홈, 면 보 캠 웹 됨, 료 또 욕 용 졌 쳐 준 쪽 탑) → 로봇 입력 `outputs/smooth_v13/glyphData_best.json`(802항목, 한글 672). `scripts/fix_manual_v13.py`.
  - 12/14 검사기: 오류 1(벤: 폰트 ㅂ 가로 −32°, 획순은 표준과 같음) / 검토 1(웃 R7, v14에서 고침) / 통과 670, IoU 0.95990, 표준 획순 일치 653/653, 자모 정답 671/672(퇴: 폰트 ㅗ 모양). 표준 없는 19자는 그림으로 확인. 실기 전. `outputs/smooth_v13/RESULTS.md`, 정리 `../docs/2026-12-14/V13_SUMMARY.html`.
  - 남은 것: ㄱ 모서리 떨림(데이터 모서리 지그재그 86자, 로봇 경로 쪽에서 다듬기 — 확인 필요), 실기 확인.

## 이전 채택안 (2026-12-14, 반나절)
- **`smooth_v12`** (2026-12-14, 사용자 결정): smooth_v11 + 표준 획순(hangul-writer) 31자 + 초성 ㅈ·ㅊ 삐침을 가로에서 시작 19자 + ㅇ 한 획·손 편집 14자 → 로봇 입력 `outputs/smooth_v12/glyphData_best.json`(802항목, 한글 672).
  - 12/14 검사기: 오류 14 / 검토 4 / 통과 654, IoU 0.95985(형상 기준 0.96008에 0.00023 미달 — 사용자 결정: 획 순서·방향 우선), 표준 획순 일치 641/653, 자모 정답 645/672. 시연 45자 전부 자동 통과(육안 확인 기록 전). 실기 전. `outputs/smooth_v12/RESULTS.md`, 정리 `../docs/2026-12-14/V12_SUMMARY.html`.

## 그 전 채택안 (2026-12-12 ~ 12-14)
- **`stroke_order_v2`** (2026-12-12, `data/adopted.json`): 아래 hangul_ext_v1에 X3(기둥 가로지르기, 22자: 자음 → 기둥 → 곁획)·X4(ㄷㅌㄹ 가로획 거꾸로 꺾기, 10자) 고침 → 로봇 입력 `outputs/stroke_order_v2/glyphData_best.json`(802항목, 한글 672), 레퍼런스 그대로.
  - 현재 검사기 다시 채점(`outputs/adopt_stroke_order_v2/`): 오류 203→183, 통과 429→449, IoU 0.967555→0.967556, 나빠진 글자 0, 좋아진 20자. 시연 45자 오류 0 / 검토 3.
  - 2026-12-13 검사기 R1(획 수 부족 = 오류) 뒤: 오류 207 / 검토 16 / 통과 449 (`outputs/checker_r1_v1/RESULTS.md`). 시연 45자 오류 0.
  - 교체 이유: 채택안이 X3 전 데이터라 `write_text.py` 기본(--glyphs 없이)으로 쓰면 '나'·'다'의 ㅏ가 '+'처럼 나옴(사용자 실기, 12/12). X4는 자모 통일(jamo_v1) 전까지의 임시 수정, 태·투·퇴·러·따 실기 미확인(사례 ⑤).

## 그 이전 채택안 (2026-12-11)
- **`stroke_fix_v1 best + hangul_ext_v1`** (2026-12-11, `data/adopted.json`): 아래 653자에 HMI 이름·자유 입력용 19자(곽샘톰잭셉븐첼슐꽃봄웃쁨믿팽솜엽흠싶녕) 추가 → 로봇 입력 `outputs/hangul_ext_v1/glyphData_best.json`(802항목, 한글 672), 레퍼런스 `data/references/hanseokbot-best-ext.strokes.json`.
  - 19자: 자동 오류 0(통과 18, 검토 1 웃 R7), 전부 그림 확인(수동 수정 8자). 전체 오류 191 / 검토 41 / 통과 440, IoU 0.9676 (X3·X4 추가 후 검사기로는 오류 203 / 통과 429). 방법: 채택 레퍼런스에서 초성+중성·받침을 가져와 조합한 레퍼런스가 hangul-writer보다 나음(오류 11→6자, 자동·수동 수정 전). `outputs/hangul_ext_v1/RESULTS.md`.
  - HMI는 `hmi/static/available_chars.json`(= `scripts/export_available_chars.py`, 채택안 바꿀 때마다 다시 실행)에 없는 글자를 막는다.
- 기반: **`stroke_fix_v1 best`**: 로봇 입력 `outputs/stroke_fix_v1/glyphData_best.json`(783항목, 한글 653 = 650 + 꿈뷔홉), 채점용 한글만 `glyphData_best_hangul.json`.
  - 글자별로 Tegaki 원본·Studio·작업 후보·수정본 중 오류 최소 → IoU 최고, 그림으로 확인한 수정 137자(시연 45, ㅈ·ㅊ 55, 세로모음·ㄹ받침 46)는 고정.
  - 결과(현재 검사기: ㅈ3·ㅊ4, R4 예외, X1·X2): 오류 191 / 검토 40 / 통과 422, IoU 0.9678, 넘침 0.45%, 부족 2.78%. 시연 45자 오류 0.
  - 이전 채택 대비 IoU +0.0045(나빠진 글자 34, 0.01 넘게 7). 이전 검사기로는 오류 300 vs 291(best 중 85자는 ㅈ·ㅊ 3·4획 R1만). `outputs/stroke_fix_v1/RESULTS.md`.
  - 짝 레퍼런스(Tegaki 재생성용): `data/references/hanseokbot-best.strokes.json`. Tegaki로 다시 만들면 수정 137자를 `tools/apply_patch.py`로 덮는다.
  - 과정: `docs/STROKE_FIX_NOTES.md`, 수치·파일: `outputs/stroke_fix_v1/RESULTS.md`.
- 이전 채택 `fixsujung2+cut`(gungseo-sujung-fix2 + `postprocess.py --no-drop`): 이전 검사기로 오류 291 / 통과 334, IoU 0.9633. **glyph 파일이 저장소에 없어 현재 검사기로 다시 채점하지 못한 채 사용자 결정으로 교체**(2026-12-11). 채택안 비교가 필요하면 그 파일에 수정본을 덮어 같은 기준으로 채점.
- 레퍼런스 계보: rokey(팀) → sujung(팀 수동 수정) → gungseo-sujung-fix2 → (이번) 글자별 선택 + 수정 137자 = hanseokbot-best.

## 입력 (검증 완료)
- `data/chosun_gs/chosun.ttf`: 조선궁서체/ChosunGs, unitsPerEm 1000, sha256 `4e191bc3…7bea`. 2026-12-13부터 저장소에 포함(원본 그대로, 무료 재배포 허용, `data/chosun_gs/LICENSE.md`).
- `data/chosun_gs/glyphData.json`: 팀이 처음 받은 Tegaki Raster 출력 650자(3,577경로/29,534점). 기준선 비교용.
- 원본 ZIP: `.archive/originals/tegaki_hangeul.zip`(git 제외). 해시·통계 `data/chosun_gs/manifest.json`.
- 레퍼런스: `data/references/` (README에 출처·해시). 후보 `sujung.strokes.json`(팀 수동 수정본 변환, 평가 전).
- glyphData 필드: 점 `[x, y, width]`(1000/em, y 아래), 경로 `d·a·t·r`은 애니메이션 값이라 무시.

## 측정 결과 (출력 폴더별)
- `outputs/baseline_v2`: Raster 원형 모델 IoU 0.888111(4 fu), 기하 테스트 통과. 단일점 경로 322개/256자.
- `outputs/check_review_v1`: 같은 TTF·2 fu에서 Raster 0.888103 vs Geometry 0.965080(nib 포함 0.974466). 넘침 5.17%→0.69%.
- `outputs/tegaki_regen_v1`: 기본 설정 재생성 = 받은 Geometry 데이터 바이트 동일. Studio 캡처 값(spur 0.45/junction 0.7)은 IoU +0.0015로 미미.
- `outputs/sujung_eval_v1`: sujung 평가, 당시(12/11 전) 채택안 결정(RESULTS.md, 개선 8자 그림 improved.png).
- `outputs/ref_eval_v1`: 후보 11개 순위, 이전 채택안 결정(RESULTS.md). 비교 페이지는 삭제(12/13), 획 레퍼런스 뷰어(`scripts/make_viewer.py`로 만듦, 지금 페이지 https://claude.ai/artifact/YQAX5ZEAUkcZt7BqTNwooQ)로 대체
- 검사기 신뢰도: 각·갈·수 검출. 통과 표본 8자 중 2자(숭·대) 미검출 → 시연 글자는 육안 확인.

## 팀 결정 대기
- ~~궁서체 이어 쓴 획 인정 여부~~ → 결정(2026-12-13): 인정 안 함, 획 수 부족도 오류(R1). 기준 = 교과서 획순 + 궁서체 모양, 자모별 확정은 `JAMO_UNIFY_DESIGN.md` §3.2.
- ㅈ·ㅊ 획수 관례: 3·4획으로 결정(2026-12-11), R4 예외 2개·X1·X2와 함께 검사기 반영(`docs/STROKE_FIX_NOTES.md` §2).
- 시연 글자: HMI 3모드(내 이름 / 원하는 글자 / K-스타 이름). 고정 목록은 추천 문구 8개 + K-스타 이름(Notion "UI 초기 디자인"). 이름·자유 입력은 임의 글자.
- 결정됨(2026-12-11): 영어 이름 음역은 HMI에 포함, 낙관 날인은 기본 기능 완료 후.

## Notion에 남은 갱신 (2026-12-11 공개 페이지 확인)
- 핵심 기술·테가키 레퍼런스 페이지는 이 저장소 기준으로 교체됨. 남은 것: 테가키 레퍼런스의 GitHub 링크(경로가 `glyph_data/data/references`로 바뀜), 핵심 기술 §6 결정 항목(음역 포함·낙관 후순위·시연 3모드).
- BRD 요약본은 미반영: 낙관을 확장으로, 붓 자세 제어·"실제 붓" 표현, B2D→B2C, 120초 근거 표시.

## 다음 작업
1. smooth_v18 실기 확인: 탈·텔·토·팅·특·갈·달(v18), 고친 월·활·율·윌·률·될·훨(v17), 그리고 빨·묻·됩·욕·폭(v15보다 얕아진 짧은 획) 먼저, v15와 나란히. 결과를 PERF_LOG에. (로봇은 팀원)
2. 시연 글자 육안 확인: `docs/DEMO_GLYPHS.md` 기준 45자 자동 통과(오류 0·검토 0, smooth_v18), `data/demo/confirmed.txt`는 비어 있음 → 그림 확인 후 사용자가 적음.
3. 자모 정답 불일치(복·봉, v16에서 새로 걸림) 판단. (벤은 2026-12-16 검사기 예외로 해결: 3획만 −40°까지 허용, 채택안 오류 0 / 통과 772, `outputs/smooth_v16_ben/RESULTS.md`.) ㄱ 모서리 떨림은 로봇 경로 쪽(확인 필요).
- ~~팀 결정 반영(이어 쓴 획·ㅈ·ㅊ 획수) 후 기준·검사기 갱신~~ → 12/11·12/13 결정, 검사기 반영 끝.
- 아래는 이력(12/11~12/14, smooth_v13~v16에서 대부분 해결):
   - ~~2026-12-11: 45자 중 650자 밖 3(꿈뷔홉), 오류 14, 검토 1, ㅈ·ㅊ 관례 결정~~ → ㅈ 3·ㅊ 4획 결정, v13부터 시연 45자 오류 0·검토 0.
   - 이름·자유 입력 대응(2026-12-11): HMI가 채택 glyphData에 없는 글자를 빨간색·확인 비활성으로 막음(`hmi/static/available_chars.json`). 19자 추가(hangul_ext_v1). 더 넣을 글자는 같은 절차(`outputs/hangul_ext_v1/RESULTS.md`)로.
   - 2026-12-11 `outputs/stroke_fix_v1`: 수정 137자(시연 45 오류 0, 꿈뷔홉 외곽선 추적 추가, ㅈ·ㅊ 55, 세로모음·ㄹ받침 46) + 글자별 선택 → **로봇용 `glyphData_best.json`**(653자, 새 검사기 오류 191, IoU 0.9678). 채택안과 같은 기준 비교·Tegaki 재생성 확인은 남음. 과정 `docs/STROKE_FIX_NOTES.md`.
   - 획 순서를 실제 쓰는 순서로(2026-12-11, `outputs/stroke_order_v1`, 채택 전 후보): 실기에서 '나'의 ㄴ이 끊기고 ㅏ가 '+'로 써져 검사기 X3(기둥 가로지르기) 추가, `scripts/fix_pillar_crossing.py`로 23자 중 22자 고침 → 오류 203→191, 통과 429→441, IoU 동일. 남은 것: 탈(손), 획 안 되돌아가는 가시 278자, 실기 재확인 후 채택 교체.
   - 2026-12-12 `outputs/stroke_order_v2`(v1 위, **12/12 채택**): 실기 '트'에서 검사기 X4(ㄷㅌㄹ 가로획 거꾸로 꺾기) 추가, `scripts/fix_hook_stroke.py`로 13자 중 10자 → 오류 191→183, 통과 441→449, IoU 동일. 륙·통·특은 손. 자모 표준 획순(hangul-writer) 전체 대조는 오탐 78%라 보류 — 자모 단위 방향 규칙 표가 다음 후보.
   - 2026-12-13 후보 smooth_v7 (`scripts/smooth_strokes.py --slope 1.0`, 채택 전): 채택안을 획 수 그대로 다듬고 기둥→받침 ㄱ(각 악 식 …) 10자를 나눔 → 통과 449→542, 오류 207→125, 자모 정답 일치 437→493, IoU 0.9676→0.9604, 되돌아가는 획 203→41. 남은 ㄷㄹㅌ 불일치(ㄹ 흘림·↑ 갈고리 등)는 RESULTS.md. 실기 전후 비교 후 채택 결정. `outputs/smooth_v7/RESULTS.md`.
   - 2026-12-13 후보 smooth_v8 (`scripts/fix_jamo_bars.py`, smooth_v7 + ㄷㄹㅌ 다시 자름 43자): 통과 561, 오류 107, 자모 정답 일치 521, ㄷ 38/39·ㄹ 137/142·ㅌ 34/37, IoU 0.9602. 남은 8자(됐 룡 롭 륙 릉 탈 티 퇴)는 RESULTS.md. 채택 판단은 smooth_v7 실기와 같이.
   - 2026-12-13 후보 smooth_v9 (smooth_v8 + 남은 ㄷㄹㅌ 8자: 폰트 먹 밖 점 빼기, 모음 곁획·기둥 떼기): 통과 566, 오류 103, 자모 정답 일치 526, ㄷ 39/39·ㄹ 141/142·ㅌ 37/37, IoU 0.9602. 실기 시험 후보는 smooth_v9(v8은 실기 안 함).
   - 2026-12-13 후보 smooth_v10 (smooth_v9 + ㅂ 다시 자르기 28자 + 됐 수동 편집): 통과 585, 오류 84, 자모 정답 일치 543, ㅂ 52/72, ㄹ 142/142, IoU 0.96006(형상 기준 0.96008에 0.00002 미달, 사용자 결정: 획 순서·방향·개수 우선). 실기 시험 후보는 smooth_v10.
   - 2026-12-13 후보 smooth_v11 (smooth_v10 + 자모 단위 자르기·뒤집기·다시 놓기 108자: ㅂ ㅁ ㅎ ㅅㅈㅊ 쌍자음·겹받침, 모음 단계, 후처리 — 자모가 맞아질 때만): 새 검사기 기준 통과 581→653, 오류 88→15, 자모 정답 548→635, 둘 다 맞음 535→632, IoU 0.95983(형상 기준 0.00025 미달). 검사기 오판 4종(R3 ㅂ 세로, R4 ㅂ·ㅛ, R2b 누운 삐침, ㅋ 기둥)과 자모 대조의 짧은 사선 점 오판을 고침(outputs/smooth_v11/RESULTS.md). 검사기·정답 대조가 갈리는 글자는 그림으로 판단: 획순·방향·개수는 정답표가 기준, 검사기는 보조. 다음: 남은 오류 15·자모만 틀린 21자, 이전 데이터와 규칙 전면 재점검(사용자 의견), 실기 확인
   - 2026-12-14 후보 smooth_v12 (smooth_v11 → order_std_v11 → jieut_touch_v11 → fix_manual_v11.py): 표준 획순(hangul-writer, MIT) 대조로 순서·방향 31자(그림 확인), 초성 ㅈ·ㅊ 삐침이 가로에서 시작하게 19자(사용자 결정: 준처럼 파임이 가로에 닿던 것을 삐침이 닿게 통일), ㅇ을 한 획으로(엔 웠 헬 혈 홉) 등 손 편집 14자. 검사기 R3 받침 영역 보정(원 윈 환 오탐 제거, 받침 ㅊ·ㅎ 점 순서 새로 잡음). 12/14 검사기 기준 오류 17→14, 통과 651→654, 표준 일치 603→641, 자모 정답 635→645, IoU 0.95985. 남은 것: 벤 X1(폰트 ㅂ 가운데 가로 −32°), 먹(표준 대조 오탐, 그림상 맞음), 획 수 다름 11자. `outputs/smooth_v12/RESULTS.md`
   - 2026-12-13 자모 획순 정답표 `data/jamo/answer_table.json`(문서 `docs/JAMO_ANSWER.md`) + 대조 `scripts/jamo_answer.py` → 채택안 모든 자모 일치 437/672, 검사기 통과 449자 중 404. 낮은 자모: ㅂ 33%, ㅌ 35%, ㄹ 51%, ㄷ 56% (가시 ←→·흘림·ㅂ 순서). `outputs/jamo_answer_v1/RESULTS.md`.
   - 결정(2026-12-12): 다음 버전은 자모 분리 후 자모 단위 통일(같은 자모·위치 = 같은 획 순서·방향), 궁서체 고유 획형(ㅌ 등)은 따로 정의. 글자별 패치는 멈춤. ㄹ 오류 비율 초성 35/52, 받침 39/90.
- ~~glyph_db 출력 형식 정의·구현~~ → 2026-12-12 결정: 채택 glyphData(`data/adopted.json` `robot_glyphs`)를 그대로 glyph_db로 씀. 따로 형식을 만들지 않음.

## 주의
- 이전에 본 다른 Geometry 자료는 조선100년체였다. 다른 폰트 결과로 방식을 비교하지 않는다.
- 재샘플링·점 추가는 정확도 개선이 아니다. 시각화 clipping으로 넘침을 숨기지 않는다.
- 25 mm/em ≠ 글자 잉크 높이 25 mm. scale=L/unitsPerEm을 XY·width에 같이 적용.
- arXiv 2003.01565는 철회된 중복 제출 → 1911.08002로 인용.

## 출처
- Tegaki https://github.com/gkurt/tegaki , 생성 가이드 https://tegaki.ink/guides/generating/
- 폰트 배포 https://event.chosun.com/100/100font.html
- 획순 원칙(교육 자료) https://geulssibang.com/hangul/order/
