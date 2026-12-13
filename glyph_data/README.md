# glyph_data — 조선궁서체 획 데이터 (한석봇 오프라인 부분)

[한석봇](../README.md)이 붓펜으로 조선궁서체 한글을 쓰도록, 글자별 **획 위치·굵기·순서·방향** 데이터를 만들고 검증하는 하위 프로젝트입니다.
로봇 제어, mm 변환, 누름 깊이 보정은 `../ros2_ws/`에서 합니다. 아래 경로는 모두 이 폴더(`glyph_data/`) 기준입니다.

- 현재 상태와 수치: [docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md)
- 방식과 단계: [docs/DEVELOPMENT_PLAN.md](docs/DEVELOPMENT_PLAN.md)
- 평가 기준: [docs/EVALUATION.md](docs/EVALUATION.md)

## 방식 요약
```
조선궁서체 TTF ──► Tegaki Geometry ──► 획 데이터 ──► 후처리 ──► 검사·채점 ──► (glyph_db, 예정)
                   (외곽선→중심선·폭)      ▲            (짧은 되짚기 자르기)   (획순 규칙 + IoU)
                                          │
                     획순 레퍼런스 (data/references/hanseokbot-best)
```
| 속성 | 출처 |
|---|---|
| 획 위치·모양, 목표 굵기 | 폰트 — Tegaki가 외곽선에서 뽑은 중심선과 점별 잉크 폭 |
| 획 나누기·순서·방향 | 한글 획순 규칙 — 채택 레퍼런스 + 자동 검사 + 시연 글자 육안 확인 |
| 누름 깊이, 속도 | glyph_data 밖 — LUT는 brush_lut, 등속 실행은 ros2_ws |

현재 채택안(`stroke_order_v2` = hangul_ext_v1 + X3 22자 + X4 10자, 672자, 2026-12-12): R1 검사기 오류 207 / 통과 449(12/13 검사기 오판 수정 뒤 213), 최신 후보 smooth_v11(새 검사기 오류 15 / 통과 653, 실기 전, `docs/PERF_LOG.md`), 시연 45자 오류 0. 이전 채택안 hangul_ext_v1은 오류 203 / 통과 429. 채택안 지정은 [data/adopted.json](data/adopted.json).
로봇 입력은 [outputs/stroke_order_v2/glyphData_best.json](outputs/stroke_order_v2/RESULTS.md) (= glyph_db, 이것을 그대로 씀). 이전 채택안(오류 291, 이전 검사기)에서 바뀐 과정은 [docs/STROKE_FIX_NOTES.md](docs/STROKE_FIX_NOTES.md).

### 최종으로 쓰는 파일 2개
| 용도 | 파일 | 내용 |
|---|---|---|
| **로봇에 넣는 파일** | [`outputs/stroke_order_v2/glyphData_best.json`](outputs/stroke_order_v2/RESULTS.md) | 글자마다 획 목록. 획 순서 = 쓰는 순서, 획 안의 점 `[x, y, 폭]` 순서 = 붓이 지나가는 순서(1000/em, y 아래). 로봇(`ros2_ws/`)이 mm로 바꾸고 폭을 누름 깊이(`brush_lut/`)로 바꿔 씁니다. 한글 672자 + 숫자·자모. 이 파일에 없는 글자는 HMI가 막습니다 |
| **Tegaki에 넣는 파일** | [`data/references/hanseokbot-best-ext.strokes.json`](data/references/README.md) | 같은 672자의 획 순서·경로만(폭 없음). Tegaki로 획 데이터를 **다시 만들 때만** `--reference-file`로 씁니다. 로봇은 읽지 않습니다 |

평소에는 로봇용 파일만 쓰면 됩니다. Tegaki로 다시 만들면 폭·획 나누기가 새로 계산되므로, 만든 뒤 `outputs/stroke_fix_v1/tools/apply_patch.py`로 수정 137자를 덮고 채점합니다(아래 "실행").

## 폴더 구조
```
README.md               이 문서
docs/
  PROJECT_CONTEXT.md    진행 상태·결정·측정값
  DEVELOPMENT_PLAN.md   확정 방식, 단계, 검증 원칙
  EVALUATION.md         획순·형상 평가 기준
  STROKE_FIX_NOTES.md   ㅈ·ㅊ·시연 글자 수정 과정, 검사기 제안
data/                   입력 (수정 금지)
  chosun_gs/            조선궁서체 TTF(원본, 수정 금지·LICENSE.md), 처음 받은 Raster 출력, manifest(해시·통계)
  references/           Tegaki 획순 레퍼런스: 채택본(hanseokbot-best), 이전 채택본(gungseo-sujung-fix2, gungseo-fix2), 수정본(stroke-fix), 외부(hangul-writer-650), 팀원 원본(rokey, sujung)
src/
  hangeul_audit/        형상 평가 (TTF 대비 원형 펜 이동 영역, IoU) — 1단계 기준선
  gungseo_strokes/      획순 검사기, 레퍼런스 규칙 보정, 후처리, 한글 자모 획 수
scripts/                실행 진입점 (아래 표)
tests/                  pytest
outputs/                실행 결과 (git에는 .md 문서와 점수 요약만)
  baseline_v2/          Raster 기준선 진단 650자
  check_review_v1/      Geometry 데이터 독립 재평가
  tegaki_regen_v1/      Tegaki 재생성·출처 재현
  ref_eval_v1/          레퍼런스·파라미터 후보 비교, 채택안
  sujung_eval_v1/       팀원 수동 수정본 평가
  stroke_fix_v1/        수정 137자 + 글자별 선택 (채택안의 653자 부분)
  hangul_ext_v1/        19자 추가 = 이전 채택안(12/12까지, 672자)
  stroke_order_v1/      X3 기둥 가로지르기 고침 (후보)
  stroke_order_v2/      v1 + X4 ㄷㅌㄹ 가로획 고침 = 현재 채택안(12/12~)
  smooth_v6~v11/        채택안 획 다듬기·자모 단위 다시 자르기 후보 (v11 = 최신 후보, 실기 전, git 제외)
  jamo_v1/              자모 단위 통일 조사 (설계: docs/JAMO_UNIFY_DESIGN.md)
.archive/               원본 ZIP 보관 (git 제외)
```

| 스크립트 | 하는 일 |
|---|---|
| `scripts/run_tegaki.sh OUT [옵션]` | 650자 Tegaki 생성 + 획순 보고서, 실행 정보(RUN.txt) 기록 |
| `scripts/postprocess.py IN OUT --no-drop` | 짧은 왕복 되짚기 자르기 (채택 설정) |
| `scripts/fix_pillar_crossing.py IN OUT` | 자음 끝·ㅘ의 ㅡ가 ㅏ 곁획까지 이어져 기둥을 건너는 획(X3)을 실제 순서로 나누기 (자음 → 기둥 → 곁획) |
| `scripts/fix_hook_stroke.py IN OUT` | ㄷㅌㄹ 가로획을 오른→왼으로 긋고 꺾어 ㄴ까지 간 획(X4)을 '가로획 왼→오른' + 'ㄴ'으로 나누기 |
| `scripts/evaluate.py NAME glyphData.json [--iou]` | 획순 규칙 검사 + 형상 지표 → CSV/JSON |
| `scripts/score_all.py [--dir 점수폴더 …]` | 채점한 후보들의 순위표 |
| `scripts/demo_status.py [--plot]` | 채택안 기준 시연 글자 상태 → `docs/DEMO_GLYPHS.md` (+ 그림) |
| `scripts/export_available_chars.py [--check]` | 채택안(로봇 입력)의 한글 목록 → `../hmi/static/available_chars.json` (HMI가 없는 글자 입력을 막음) |
| `scripts/build_reference.py IN OUT NAME` | Tegaki 출력에서 규칙 보정 레퍼런스 만들기 |
| `scripts/plot_glyphs.py OUT.png 글자 이름=파일 …` | 후보별 획 순서·방향 그림 |
| `scripts/make_viewer.py outputs/<새 실행명> [이름=파일 …]` | 획 레퍼런스 뷰어(웹): 레퍼런스 전부 + 채택안 + 이전 채택안을 글자별로 비교, 모든 후보를 지금 검사기로 채점. 개발 도구(두 후보 판정 변화표·규칙별 증감, 판정·규칙·자모·획 수 필터, 획별 수치표, 명령 복사). 페이지는 올린 계정마다 따로: https://claude.ai/artifact/YQAX5ZEAUkcZt7BqTNwooQ (viewer_v10, 최신: smooth_v11·정답표), https://claude.ai/artifact/28WSF8KVDQRAkyw9dqwmRL (viewer_v1) |
| `scripts/smooth_strokes.py IN_glyphData.json outputs/<새 실행명> [--slope 1.0]` | 로봇용 획 다듬기(머리·꼬리 되짚기, 폭 0 돌기, 굵기 급변 제한; 획 수·순서 그대로) + 동선 지표 motion.md |
| `scripts/fix_jamo_bars.py IN_glyphData.json outputs/<새 실행명>` | ㄷ·ㄹ·ㅌ을 정답 획(ㅡ·ㄴ / ㄱ·ㅡ·ㄴ / ㅡ·ㅡ·ㄴ)으로 다시 자름. 정답 일치·판정·IoU 관문을 통과한 글자만 바꿈(fixes.json) |
| `scripts/jamo_answer.py outputs/<새 실행명> [glyphData]` | 자모 획순 정답표(`data/jamo/answer_table.json`)와 데이터 대조 → RESULTS.md, `docs/JAMO_ANSWER.md` 다시 만듦 |
| `scripts/make_eval_page.py` | (이전) 12/11 후보 비교 페이지 데이터 |
| `scripts/compare_variants.py`, `review_check.py`, `verify_report.py` | 이전 단계 비교·검증 (기록 재현용) |

## 준비
1. Python 3.10+ 와 의존성: `pip install -r requirements.txt`
2. 폰트: 조선궁서체 TTF는 저장소에 들어 있습니다(`data/chosun_gs/chosun.ttf`, 원본 그대로, 조건은 `data/chosun_gs/LICENSE.md`).
   SHA-256이 `data/chosun_gs/manifest.json`의 값과 같아야 합니다. **이 파일은 수정하지 않습니다**(라이선스: 배포 형태 그대로).
3. Tegaki (저장소 루트 옆 폴더, 예: `hanseokbot/`과 나란히 `tegaki/`):
   ```bash
   curl -fsSL https://bun.sh/install | bash          # bun 1.4.x
   git clone https://github.com/gkurt/tegaki.git ../../tegaki   # glyph_data/ 기준
   git -C ../../tegaki checkout bf18556996d9683326e8f2130bd50e7632e9f187
   (cd ../../tegaki && ~/.bun/bin/bun install --filter tegaki-generator --filter tegaki)
   ```

## 실행
채택안 glyphData는 생성 결과가 아니라 글자별 선택 + 수정본 파일입니다(`outputs/stroke_order_v2/glyphData_best.json` = hangul_ext_v1(stroke_fix_v1 653자 + 19자) + X3·X4 고침). 채점만 다시 하려면:
```bash
python3 -m pytest -q
python3 scripts/evaluate.py best_ext outputs/hangul_ext_v1/glyphData_best_hangul.json --iou --out outputs/hangul_ext_v1/scores
```
Tegaki로 다시 생성할 때(이 경로는 아직 결과 확인 전):
```bash
scripts/run_tegaki.sh outputs/my_run \
  --reference-datasets punctuation --reference-file data/references/hanseokbot-best.strokes.json   # 약 5분
python3 scripts/postprocess.py outputs/my_run/glyphData.json outputs/my_run/glyphData.post.json --no-drop
python3 outputs/stroke_fix_v1/tools/apply_patch.py outputs/my_run/glyphData.post.json \
  outputs/stroke_fix_v1/glyphData_patch.json outputs/my_run/glyphData.fixed.json   # 수정 137자 덮기
python3 scripts/evaluate.py my_run outputs/my_run/glyphData.fixed.json --iou --out outputs/my_run/scores
python3 scripts/plot_glyphs.py outputs/my_run/check.png 각갈수 mine=outputs/my_run/glyphData.fixed.json
```
`--reference-datasets punctuation`은 Tegaki 내장 한글 참조를 끄기 위한 값입니다(문장부호 참조는 한글에 영향 없음).
**목록 밖 글자를 추가할 때**는 `CHARS=곽샘… scripts/run_tegaki.sh`로 그 글자만 생성합니다. 레퍼런스 조합·자동/수동 수정·그림 확인 절차는 [outputs/hangul_ext_v1/RESULTS.md](outputs/hangul_ext_v1/RESULTS.md).

**채택안을 바꾸거나 glyphData_best에 글자를 추가하면** `data/adopted.json`을 고친 뒤 `python3 scripts/demo_status.py`와 `python3 scripts/export_available_chars.py`를 다시 실행합니다. 안 하면 HMI가 새 글자를 막거나, 없는 글자를 로봇에 보냅니다(`--check`로 최신인지 확인).

이전 채택안(gungseo-sujung-fix2)은 같은 명령에서 레퍼런스만 `gungseo-sujung-fix2.strokes.json`으로, 덮기 단계 없이 재현합니다.

## 개발·커밋 규칙
저장소 공통 규칙은 [루트 README](../README.md#개발-규칙)를 따릅니다. 이 폴더에서 추가로 지킬 것:
- 레퍼런스·파라미터·후처리를 바꾸면 650자를 `evaluate.py --iou`로 다시 채점하고 `score_all.py`로 이전 후보와 비교합니다.
- 자동 검사는 근사입니다. 시연 글자는 통과 판정이어도 그림으로 확인합니다.
- 사람이 고친 글자는 출력에 수동 표시를 남기고, 자동 처리 성능으로 보고하지 않습니다.

## 라이선스·자료 주의
- 조선궁서체: 무료·상업 사용 가능, 무료 재배포 가능(대가 요구·수정 판매 금지, 배포 형태 그대로). 원본 TTF 포함, 조건·출처는 `data/chosun_gs/LICENSE.md`. 폰트에서 뽑은 경로 데이터의 상업 사용 가능 여부는 확인 필요.
- Tegaki: MIT. Tegaki 코드는 포함하지 않고 저장소 옆 폴더에서 실행합니다.
