# 획순 레퍼런스

Tegaki `--reference-file`(또는 Studio의 Pipeline → References)에 넣는 `tegaki-stroke-order` JSON.
좌표는 Tegaki glyphData와 같은 1000/em 단위, y 아래 증가. 글자마다 획 순서대로 점 목록.

| 파일 | 상태 | 출처 | SHA-256 |
|---|---|---|---|
| `gungseo-sujung-fix2.strokes.json` | **채택** (2026-12-11~) | sujung에 같은 규칙 보정 2회 (`outputs/sujung_eval_v1/RESULTS.md`) | `a4aadc87781829f7ea75749a487f80b79931a39547e23f284dda54fbc73ab339` |
| `gungseo-fix2.strokes.json` | 이전 채택 | 아래 절차로 생성 | `e57e21a2ea9d5638784dfb497c510e296bf90b7eb0412f06fb1df1d052685d5d` |
| `rokey-gungseo-autofix.strokes.json` | 원본 보존 (수정 금지) | 팀원 제공 (2026-12-11, "책" 수동 수정 규칙 기반 재구성) | `42e76051ac08af40eb221f3d81248456d38e4752d5cd1187c516c9fe7f13b715` |
| `sujung.strokes.json` | 원본 보존 (채택본의 입력) | 팀 수동 수정본 `glyphData_sujung.json`(2026-12-11)을 아래 절차로 변환 | `5f4ba755dbd3ce410bf62ce4e12418e18e0b5a6bd5411ce263e54f39df418fe0` |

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
