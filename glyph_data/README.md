# glyph_data — 조선궁서체 획 데이터 (한석봇 오프라인 부분)

[한석봇](../README.md)이 붓펜으로 조선궁서체 한글을 쓰도록, 글자별 **획 위치·굵기·순서·방향** 데이터를 만들고 검증하는 하위 프로젝트입니다.
로봇 제어, mm 변환, 누름 깊이 보정은 `../ros2_ws/`에서 합니다. 아래 경로는 모두 이 폴더(`glyph_data/`) 기준입니다.

- 현재 상태와 수치: [docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md)
- 방식과 단계: [docs/DEVELOPMENT_PLAN.md](docs/DEVELOPMENT_PLAN.md)
- 평가 기준: [docs/EVALUATION.md](docs/EVALUATION.md)

## 방식 요약
```
조선궁서체 TTF ──► Tegaki Geometry ──► 획 데이터 ──► 후처리 ──► 검사·채점 ──► glyph_db
                   (외곽선→중심선·폭)      ▲            (짧은 되짚기 자르기)   (획순 규칙 + IoU)
                                          │
                     획순 레퍼런스 (data/references/hanseokbot-best-ext.strokes.json)
```
| 속성 | 출처 |
|---|---|
| 획 위치·모양, 목표 굵기 | 폰트 — Tegaki가 외곽선에서 뽑은 중심선과 점별 잉크 폭 |
| 획 나누기·순서·방향 | 한글 획순 규칙 — 채택 레퍼런스 + 자동 검사 + 시연 글자 육안 확인 |
| 누름 깊이, 속도 | glyph_data 밖 — LUT는 brush_lut, 등속 실행은 ros2_ws |

현재 채택안은 [smooth_v18](outputs/smooth_v18/RESULTS.md)입니다. 2026-12-16 검사기 기준 한글 772자 모두 자동 검사 통과(오류 0, 검토 0, 벤은 폰트 모양 예외)이며 평균 IoU는 0.986714입니다. 시연 후보 45자는 자동 검사 오류·검토가 없으며 실기 확인은 남아 있습니다. 파일 경로는 [data/adopted.json](data/adopted.json), 수치는 [성능 기록](../docs/PERF_LOG.md)에서 확인합니다.
이전 획 수정 과정은 [docs/STROKE_FIX_NOTES.md](docs/STROKE_FIX_NOTES.md)에 정리했습니다.

### 최종으로 쓰는 파일 2개
| 용도 | 파일 | 내용 |
|---|---|---|
| **로봇에 넣는 파일** | [`outputs/smooth_v18/glyphData_best.json`](outputs/smooth_v18/RESULTS.md) | 글자마다 획 목록. 획 순서 = 쓰는 순서, 획 안의 점 `[x, y, 폭]` 순서 = 붓이 지나가는 순서(1000/em, y 아래). 로봇(`ros2_ws/`)이 mm로 바꾸고 폭을 누름 깊이(`brush_lut/`)로 바꿔 씁니다. 한글 772자 + 숫자·자모. 이 파일에 없는 글자는 HMI가 막습니다 |
| **Tegaki에 넣는 파일** | [`data/references/hanseokbot-best-ext.strokes.json`](data/references/README.md) | 기존 672자의 획 순서·경로만(폭 없음). Tegaki로 획 데이터를 **다시 만들 때만** `--reference-file`로 씁니다. 로봇은 읽지 않습니다 |

로봇은 첫 번째 파일을 읽습니다. 두 번째 파일에는 v15에서 추가한 100자가 포함되지 않습니다. 새 글자의 생성·보정 과정은 [ext_v2 결과](outputs/ext_v2/RESULTS.md)를 참고하세요.

## 폴더 구조
```
README.md               이 문서
docs/
  PROJECT_CONTEXT.md    진행 상태·결정·측정값
  DEVELOPMENT_PLAN.md   확정 방식, 단계, 검증 원칙
  EVALUATION.md         획순·형상 평가 기준
  STROKE_FIX_NOTES.md   ㅈ·ㅊ·시연 글자 수정 과정, 검사기 제안
  DEMO_GLYPHS.md        채택안 기준 시연 글자 상태 (scripts/demo_status.py가 만듦)
  JAMO_ANSWER.md        자모 획순 정답표 대조 결과 (scripts/jamo_answer.py가 만듦)
  JAMO_UNIFY_DESIGN.md  자모 단위 통일 설계
data/                   입력 (수정 금지)
  adopted.json          현재 채택안 이름·파일 경로 (채택안을 바꿀 때만 고침)
  jamo/                 자모 획순 정답표(answer_table.json)
  demo/                 시연 글자 목록
  chosun_gs/            조선궁서체 TTF(원본, 수정 금지·LICENSE.md), 처음 받은 Raster 출력, manifest(해시·통계)
  references/           Tegaki 획순 레퍼런스: 기준 파일(hanseokbot-best-ext), 이전 채택본(gungseo-sujung-fix2, gungseo-fix2), 수정본(stroke-fix), 외부(hangul-writer-650), 팀원 원본(rokey, sujung)
src/
  hangeul_audit/        형상 평가 (TTF 대비 원형 펜 이동 영역, IoU) — 1단계 기준선
  gungseo_strokes/      획순 검사기, 레퍼런스 규칙 보정, 후처리, 한글 자모 획 수
scripts/                실행 진입점 (아래 표)
tests/                  pytest
outputs/                실행 결과 (git에는 문서·점수, 로봇용 글자 데이터, 일부 스크립트·그림만)
  baseline_v2/          Raster 기준선 진단 650자
  check_review_v1/      Geometry 데이터 독립 재평가
  tegaki_regen_v1/      Tegaki 재생성·출처 재현
  ref_eval_v1/          레퍼런스·파라미터 초기 후보 비교
  sujung_eval_v1/       팀원 수동 수정본 평가
  stroke_fix_v1/        수정 137자 + 글자별 선택 (채택안의 653자 부분)
  hangul_ext_v1/        19자 추가 = 이전 채택안(12/12까지, 672자)
  stroke_order_v1/      X3 기둥 가로지르기 고침 (후보)
  stroke_order_v2/      v1 + X4 ㄷㅌㄹ 가로획 고침 = 이전 채택안(12/12)
  smooth_v6~v14/        획 다듬기·자모 단위 다시 자르기 및 획순 보정 이력
  smooth_v15/           이전 채택안 (한글 772자, v14에 100자 추가)
  smooth_v16/           이전 채택안 (v15 획순 그대로, 위치·폭을 폰트에 맞춤)
  smooth_v17/           이전 채택안 (v16 + ㄹ 받침 8자의 모음 기둥을 ㄹ 위에서 끊음)
  smooth_v18/           현재 채택안 (v17 + ㄹ 받침 61자 기둥 끝 통일 + ㅌ 모양 통일)
  jamo_v1/              자모 단위 통일 조사 (설계: docs/JAMO_UNIFY_DESIGN.md)
  ext_v2/               상용 빈도 상위 100자 생성·보정 (smooth_v15에 합침)
  checker_r1_v1/        검사기 규칙 R1 변경 전후 비교
  adopt_stroke_order_v2/, order_std_v11/, jieut_touch_v11/, smooth_v16_ben/  채택·단계별 보정 기록
  jamo_answer_v1/, jamo_answer_v2/  자모 정답표 대조 결과
  compare_page_v1/, compare_page_v6/  후보 비교 웹페이지 (12/11, v15→v16)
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
| `scripts/make_viewer.py outputs/<새 실행명> [이름=파일 …]` | 획 레퍼런스 뷰어(웹): 레퍼런스 전부 + 채택안 + 이전 채택안을 글자별로 비교, 모든 후보를 지금 검사기로 채점. 개발 도구(두 후보 판정 변화표·규칙별 증감, 판정·규칙·자모·획 수 필터, 획별 수치표, 명령 복사). 화면 틀은 `scripts/viewer_page.html` |
| `scripts/smooth_strokes.py IN_glyphData.json outputs/<새 실행명> [--slope 1.0]` | 로봇용 획 다듬기(머리·꼬리 되짚기, 폭 0 돌기, 굵기 급변 제한; 획 수·순서 그대로) + 동선 지표 motion.md |
| `scripts/fix_jamo_bars.py IN_glyphData.json outputs/<새 실행명>` | ㄷ·ㄹ·ㅌ을 정답 획(ㅡ·ㄴ / ㄱ·ㅡ·ㄴ / ㅡ·ㅡ·ㄴ)으로 다시 자름. 정답 일치·판정·IoU 관문을 통과한 글자만 바꿈(fixes.json) |
| `scripts/jamo_answer.py outputs/<새 실행명> [glyphData]` | 자모 획순 정답표(`data/jamo/answer_table.json`)와 데이터 대조 → RESULTS.md, `docs/JAMO_ANSWER.md` 다시 만듦 |
| `scripts/compare_standard.py OUT_DIR 이름=glyphData.json …` | 표준 획순(hangul-writer)과 획 순서·방향 비교 → '표준 획순 일치' 수치 |
| `scripts/fix_order_by_standard.py IN outputs/<새 실행명> [--only 글자들]` | 표준 획순(hangul-writer)에 맞춰 획 순서·방향 고치기 (v12) |
| `scripts/unify_jieut_touch.py IN outputs/<새 실행명>` | 초성 ㅈ·ㅊ의 삐침이 가로에 닿게 통일 (v12) |
| `scripts/fix_manual_v11.py`, `fix_manual_v13.py`, `fix_manual_v14.py` | 버전별 손 편집(원래 점만 자르기·뒤집기·잇기·순서 바꾸기) → smooth_v12·v13·v14 |
| `scripts/fit_shape_v3.py outputs/<새 실행명>` | v15 획 개수·순서·방향 그대로 위치·폭을 폰트 먹에 맞춤(v3 내접원 중심선 + 점 조정) = smooth_v16 (opencv-contrib 필요) |
| `scripts/fix_stroke_joins.py` | 획 경계 바로잡기(앞머리·꼬리 겹침, ㅇ 시작점 등; 획 개수·순서·방향 그대로). fit_shape_v3.py가 부름 |
| `scripts/export_blocked_chars.py [--check]` | 채택안에서 검사기 '오류' 글자 → `../hmi/static/blocked_chars.json` (HMI가 막음) |
| `scripts/make_compare_page_v16.py` | v15·v16 획순 + IoU 비교 페이지(`outputs/compare_page_v6/`). `make_compare_page.py`·`make_compare_page_v15.py`는 이전 판(v16이 v15를 불러 씀) |
| `scripts/make_eval_page.py` | (이전) 12/11 후보 비교 페이지 데이터 |
| `scripts/compare_variants.py`, `review_check.py`, `verify_report.py` | 이전 단계 비교·검증 (기록 재현용) |

## 준비
1. Python 3.10+ 와 의존성: `pip install -r requirements.txt`
2. 폰트: 조선궁서체 TTF는 저장소에 들어 있습니다(`data/chosun_gs/chosun.ttf`, 원본 그대로, 조건은 `data/chosun_gs/LICENSE.md`).
   SHA-256이 `data/chosun_gs/manifest.json`의 값과 같아야 합니다. **이 파일은 수정하지 않습니다**(라이선스: 배포 형태 그대로).
3. Tegaki (저장소 루트 옆 폴더, 예: 이 저장소 폴더와 나란히 `tegaki/`):
   ```bash
   curl -fsSL https://bun.sh/install | bash          # bun 1.4.x
   git clone https://github.com/gkurt/tegaki.git ../../tegaki   # glyph_data/ 기준
   git -C ../../tegaki checkout bf18556996d9683326e8f2130bd50e7632e9f187
   (cd ../../tegaki && ~/.bun/bin/bun install --filter tegaki-generator --filter tegaki)
   ```

## 실행
현재 채택안의 한글 전체를 다시 채점하려면 기존 결과와 겹치지 않는 새 실행명을 사용합니다.
```bash
python3 -m pytest -q
python3 scripts/evaluate.py v18_recheck outputs/smooth_v18/glyphData_best_hangul.json --iou --out outputs/v18_recheck/scores
```
다음은 이전 650자 생성 실험의 예시입니다. v16 전체를 재현하려면 추가 글자, 획 수정, 폰트 맞춤(`scripts/fit_shape_v3.py`) 단계도 필요합니다.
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

**채택안을 바꾸거나 glyphData_best에 글자를 추가하면** `data/adopted.json`을 고친 뒤 `python3 scripts/demo_status.py --plot`, `python3 scripts/export_available_chars.py`, `python3 scripts/export_blocked_chars.py`를 다시 실행합니다. 안 하면 HMI가 새 글자를 막거나, 없는 글자를 로봇에 보냅니다(`--check`로 최신인지 확인).

이전 채택안은 smooth_v17(`outputs/smooth_v17/`, 98aed33)입니다(그 전 v16·v15는 위 구조 표). 650자 실험 당시 채택안(gungseo-sujung-fix2)은 같은 명령에서 레퍼런스만 `gungseo-sujung-fix2.strokes.json`으로, 덮기 단계 없이 재현합니다.

## 개발·커밋 규칙
저장소 공통 규칙은 [docs/CONTRIBUTING.md](../docs/CONTRIBUTING.md)를 따릅니다. 이 폴더에서 추가로 지킬 것:
- 레퍼런스·파라미터·후처리를 바꾸면 후보와 비교 대상의 공통 글자를 `evaluate.py --iou`로 다시 채점하고 `score_all.py`로 이전 후보와 비교합니다.
- 자동 검사는 근사입니다. 시연 글자는 통과 판정이어도 그림으로 확인합니다.
- 사람이 고친 글자는 출력에 수동 표시를 남기고, 자동 처리 성능으로 보고하지 않습니다.

## 라이선스·자료 주의
- 조선궁서체: 무료·상업 사용 가능, 무료 재배포 가능(대가 요구·수정 판매 금지, 배포 형태 그대로). 원본 TTF 포함, 조건·출처는 `data/chosun_gs/LICENSE.md`. 폰트에서 뽑은 경로 데이터의 상업 사용 가능 여부는 확인 필요.
- Tegaki: MIT. Tegaki 코드는 포함하지 않고 저장소 옆 폴더에서 실행합니다.
