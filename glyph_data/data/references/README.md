# 획순 레퍼런스

Tegaki `--reference-file`(또는 Studio의 Pipeline → References)에 넣는 `tegaki-stroke-order` JSON.
좌표는 Tegaki glyphData와 같은 1000/em 단위, y 아래 증가. 글자마다 획 순서대로 점 목록.

| 파일 | 상태 | 출처 | SHA-256 |
|---|---|---|---|
| `gungseo-sujung-fix2.strokes.json` | 이전 채택 (~2026-12-11) | sujung에 같은 규칙 보정 2회 (`outputs/sujung_eval_v1/RESULTS.md`) | `a4aadc87781829f7ea75749a487f80b79931a39547e23f284dda54fbc73ab339` |
| `gungseo-fix2.strokes.json` | 이전 채택 | 아래 절차로 생성 | `e57e21a2ea9d5638784dfb497c510e296bf90b7eb0412f06fb1df1d052685d5d` |
| `rokey-gungseo-autofix.strokes.json` | 원본 보존 (수정 금지) | 팀원 제공 (2026-12-11, "책" 수동 수정 규칙 기반 재구성) | `42e76051ac08af40eb221f3d81248456d38e4752d5cd1187c516c9fe7f13b715` |
| `sujung.strokes.json` | 원본 보존 (채택본의 입력) | 팀 수동 수정본 `glyphData_sujung.json`(2026-12-11)을 아래 절차로 변환 | `5f4ba755dbd3ce410bf62ce4e12418e18e0b5a6bd5411ce263e54f39df418fe0` |
| `hanseokbot-best-ext.strokes.json` | **채택** (2026-12-11~, 짝 glyphData `outputs/hangul_ext_v1/glyphData_best.json`. 현재 채택안 smooth_v18도 이 레퍼런스(`data/adopted.json`), v15에서 더한 100자는 이 파일에 없음) | hanseokbot-best + 653자 밖 19자(곽샘톰잭셉븐첼슐꽃봄웃쁨믿팽솜엽흠싶녕, 자동 오류 0·그림 확인, `outputs/hangul_ext_v1/RESULTS.md`). 672자 | `d37c94f1c48a8e851e8ab5df435dc384cfeec9c62818c100f6b0454878b9da85` |
| `hanseokbot-best.strokes.json` | 이전 채택 (2026-12-11, 짝 glyphData `outputs/stroke_fix_v1/glyphData_best.json`. Tegaki 재생성 미평가) | 글자별로 Tegaki 원본·Studio·작업 후보·수정본 중 오류 최소→IoU 최고, 수정 137자 고정 (`outputs/stroke_fix_v1/RESULTS.md`). 653자(+꿈뷔홉) | `77fb0ce0b593814a455191abb6a9cd8c919ec393376c351b3b3a268c6f8411d9` |
| `stroke-fix.strokes.json` | 수정본만 (137자) | 시연 45 + ㅈ·ㅊ 55 + 세로모음·ㄹ받침 46, 그림 확인 (`docs/STROKE_FIX_NOTES.md`) | `513ed6f62dc1fd7e322bc4d0ad507b2d01e51165f96eaa34625a2cf6702a3d42` |
| `hangul-writer-650.strokes.json` | 외부 후보 (미평가) | mirodn/hangul-writer `cb82afa`(MIT, `hangul-writer.LICENSE`) 자모 중심선을 그 저장소 조합 규칙으로 합성, 653자. 인쇄체 모양 | `4647f35baf69c70e88ebf1ab2b5fe566421f92eb56198ff7714398aa3710d592` |

## sujung 변환 절차
- 입력: `glyphData_sujung.json` (Tegaki glyphData 형식, 780자 = 한글 650 + 숫자·자모 130, SHA-256 `4a95e04fae4018ae1c0c2c0c131dc3cda222ccb2d997d04472d1e6601772d267`). 저장소에는 넣지 않음.
- `data/chosun_gs/glyphData.json`의 한글 650자 순서대로 각 점의 x, y만 소수 1자리로 남김. 폭·숫자·자모는 버림, **규칙 보정 없음**.
- 결과: 650자, 3,826획, 44,188점.

## gungseo-fix2 생성 절차
1. rokey 레퍼런스만 켜고(`--reference-datasets punctuation`) 650자 생성 → `outputs/tegaki_regen_v1/rokey_refonly/`
2. `scripts/build_reference.py`로 규칙 보정 → `fix_rokey` → 그 레퍼런스로 다시 생성 → `outputs/ref_eval_v1/gen/fixrokey/`
3. 같은 보정을 한 번 더 → `fix2` (2회째 개선은 오류 10자로 수렴)

보정 규칙과 결과 수치는 `outputs/ref_eval_v1/RESULTS.md`, 평가 기준은 `docs/EVALUATION.md`.

## gungseo-sujung-fix2 생성 절차
1. sujung만 켜고 650자 생성 → `outputs/sujung_eval_v1/gen/sujung/`
2. `scripts/build_reference.py`로 규칙 보정 → `fix_sujung` → 다시 생성 → 보정 한 번 더 → `fix_sujung2` (파일 안 name 값도 `fix_sujung2`)
3. 결과·순위: `outputs/sujung_eval_v1/RESULTS.md`

## hanseokbot-best · stroke-fix 생성 절차 (2026-12-11)
- 획 데이터 수정 과정과 수치: `docs/STROKE_FIX_NOTES.md`, 결과·명령: `outputs/stroke_fix_v1/RESULTS.md`.
- `.strokes.json`은 Tegaki 입력(획 순서·경로만, 폭 없음)이다. 로봇이 읽는 것은 glyphData(`outputs/stroke_fix_v1/glyphData_best.json`).
- 이 레퍼런스로 Tegaki를 다시 돌리면 폭·획 분할이 다시 계산되므로, 생성 후 `outputs/stroke_fix_v1/tools/apply_patch.py`로 수정 137자를 덮고 `scripts/evaluate.py --iou`로 채점한다.

## hangul-writer-650 변환 절차
1. `git clone --depth 1 https://github.com/mirodn/hangul-writer` (커밋 `cb82afa`)
2. `outputs/stroke_fix_v1/tools/hangul_writer/dump.ts`를 esbuild로 묶어 실행 → 11,172자 중심선 (`composeSyllable`)
3. `convert_to_tegaki.py`: 1024 상자·y 위 → 1000/em·y 아래 (x·1000/1024, −y·1000/1024), 팀 650자 + 꿈뷔홉만 남김
- 획 수는 11,172자 모두 `hangul.standard_strokes`(ㅈ3·ㅊ4)와 일치. 모양은 조선궁서체가 아니라서 글자 상자만 맞추면 자모 위치가 크게 어긋난다(`outputs/stroke_fix_v1/hw_preview.png`). Tegaki 결과로 평가 전.
