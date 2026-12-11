# 조선궁서체 획 데이터 (협동로봇 붓펜 필기 — 오프라인 부분)

협동로봇(두산 M0609)이 붓펜으로 조선궁서체 한글을 쓰도록, 글자별 **획 위치·굵기·순서·방향** 데이터를 만들고 검증하는 저장소입니다.
로봇 제어, mm 변환, 누름 깊이 보정은 다른 저장소(ROS 2 쪽)에서 합니다.

- 현재 상태와 수치: [docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md)
- 방식과 단계: [docs/DEVELOPMENT_PLAN.md](docs/DEVELOPMENT_PLAN.md)
- 평가 기준: [docs/EVALUATION.md](docs/EVALUATION.md)

## 방식 요약
```
조선궁서체 TTF ──► Tegaki Geometry ──► 획 데이터 ──► 후처리 ──► 검사·채점 ──► (glyph_db, 예정)
                   (외곽선→중심선·폭)      ▲            (짧은 되짚기 자르기)   (획순 규칙 + IoU)
                                          │
                     획순 레퍼런스 (data/references/gungseo-fix2)
```
| 속성 | 출처 |
|---|---|
| 획 위치·모양, 목표 굵기 | 폰트 — Tegaki가 외곽선에서 뽑은 중심선과 점별 잉크 폭 |
| 획 나누기·순서·방향 | 한글 획순 규칙 — 채택 레퍼런스 + 자동 검사 + 시연 글자 육안 확인 |
| 누름 깊이, 속도 | 이 저장소 밖 (붓펜 실험 LUT, 등속) |

현재 채택안의 결과(650자): 자동 검사 오류 299 / 검토 25 / 통과 326, 원본 대비 IoU 0.963.
Tegaki 기본(오류 429)과 팀원 레퍼런스(오류 402)보다 오류가 적습니다. 비교 근거는 [outputs/ref_eval_v1/RESULTS.md](outputs/ref_eval_v1/RESULTS.md).

## 폴더 구조
```
README.md               이 문서 (사람용)
AGENTS.md               LLM 에이전트 작업 지침
docs/
  PROJECT_CONTEXT.md    진행 상태·결정·측정값
  DEVELOPMENT_PLAN.md   확정 방식, 단계, 검증 원칙
  EVALUATION.md         획순·형상 평가 기준
data/                   입력 (수정 금지)
  chosun_gs/            조선궁서체 TTF(git 제외), 처음 받은 Raster 출력, manifest(해시·통계)
  references/           Tegaki 획순 레퍼런스: 채택본(gungseo-fix2), 팀원 원본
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
.archive/               원본 ZIP 보관 (git 제외)
```

| 스크립트 | 하는 일 |
|---|---|
| `scripts/run_tegaki.sh OUT [옵션]` | 650자 Tegaki 생성 + 획순 보고서, 실행 정보(RUN.txt) 기록 |
| `scripts/postprocess.py IN OUT --no-drop` | 짧은 왕복 되짚기 자르기 (채택 설정) |
| `scripts/evaluate.py NAME glyphData.json [--iou]` | 획순 규칙 검사 + 형상 지표 → CSV/JSON |
| `scripts/score_all.py` | 채점한 후보들의 순위표 |
| `scripts/build_reference.py IN OUT NAME` | Tegaki 출력에서 규칙 보정 레퍼런스 만들기 |
| `scripts/plot_glyphs.py OUT.png 글자 이름=파일 …` | 후보별 획 순서·방향 그림 |
| `scripts/make_eval_page.py` | 비교 웹 페이지 데이터 |
| `scripts/compare_variants.py`, `review_check.py`, `verify_report.py` | 이전 단계 비교·검증 (기록 재현용) |

## 준비
1. Python 3.10+ 와 의존성: `pip install -r requirements.txt`
2. 폰트: 조선일보 배포처(https://event.chosun.com/100/100font.html)에서 조선궁서체 TTF를 받아 `data/chosun_gs/chosun.ttf`로 둡니다.
   SHA-256이 `data/chosun_gs/manifest.json`의 값과 같아야 합니다. **폰트는 git에 올리지 않습니다.**
3. Tegaki (이 저장소 옆 폴더):
   ```bash
   curl -fsSL https://bun.sh/install | bash          # bun 1.4.x
   git clone https://github.com/gkurt/tegaki.git ../tegaki
   git -C ../tegaki checkout bf18556996d9683326e8f2130bd50e7632e9f187
   (cd ../tegaki && ~/.bun/bin/bun install --filter tegaki-generator --filter tegaki)
   ```

## 실행 (채택안 재현)
```bash
python3 -m pytest -q
scripts/run_tegaki.sh outputs/my_run \
  --reference-datasets punctuation --reference-file data/references/gungseo-fix2.strokes.json   # 약 5분
python3 scripts/postprocess.py outputs/my_run/glyphData.json outputs/my_run/glyphData.post.json --no-drop
python3 scripts/evaluate.py my_run outputs/my_run/glyphData.post.json --iou --out outputs/my_run/scores
python3 scripts/plot_glyphs.py outputs/my_run/check.png 각갈수 mine=outputs/my_run/glyphData.post.json
```
`--reference-datasets punctuation`은 Tegaki 내장 한글 참조를 끄기 위한 값입니다(문장부호 참조는 한글에 영향 없음).

## 개발 규칙
- **원본 보존**: `data/`, `.archive/`는 수정하지 않습니다. 새 레퍼런스는 새 파일로 추가하고 `data/references/README.md`에 출처·해시를 적습니다.
- **결과 분리**: 실행 결과는 `outputs/<실행명>/`에 새로 만듭니다. 기존 실행 폴더를 덮어쓰지 않습니다.
- **같은 기준으로 비교**: 레퍼런스·파라미터·후처리를 바꾸면 650자를 `evaluate.py --iou`로 다시 채점하고 `score_all.py`로 이전 후보와 비교합니다. 나빠진 결과도 기록합니다.
- **기준 변경은 함께**: 평가 규칙을 바꾸면 `docs/EVALUATION.md`와 `src/gungseo_strokes/checker.py`를 같은 커밋에서 고치고 테스트를 추가합니다.
- **눈으로 확인**: 자동 검사는 근사입니다. 시연 글자는 통과 판정이어도 그림으로 확인합니다.
- **수동 작업 표시**: 사람이 고친 글자는 출력에 수동 표시를 남기고, 자동 처리 성능으로 보고하지 않습니다.
- **테스트**: 코드를 바꾸면 `python3 -m pytest -q`가 통과해야 합니다.
- **커밋 금지 파일**: 폰트(`*.ttf`, `*.otf`), 원본 ZIP, 대용량 생성물(glyphData, 그림, CSV).

## 커밋 메시지 규칙
```
type(scope): 한국어 요약 (50자 이내, 마침표 없음)

본문 (선택): 무엇을 왜 바꿨는지. exp·data는 아래 항목 필수
- 명령: scripts/run_tegaki.sh … / evaluate.py …
- 결과: 오류 429→299, 통과 184→326, IoU 0.9651→0.9633
```
| type | 쓰는 경우 |
|---|---|
| `feat` | 새 기능 (검사 규칙, 출력 형식, 스크립트) |
| `fix` | 버그 수정 |
| `exp` | 실험·후보 비교 결과 (수치 필수) |
| `data` | 레퍼런스·입력 메타데이터 추가·변경 (출처·해시 필수) |
| `docs` | 문서만 변경 |
| `test` | 테스트만 추가·변경 |
| `refactor` | 동작이 같은 구조 변경 |
| `chore` | 설정·의존성·정리 |

scope 예: `checker`, `reference`, `postprocess`, `tegaki`, `eval`, `audit`, `docs`.
예: `feat(checker): 가로획 부분 역방향 규칙 R2b 추가`, `data(reference): gungseo-fix2 레퍼런스 채택`.
한 커밋에는 한 가지 목적만 담고, 기준 변경과 그 기준으로 낸 결과는 나눠서 커밋합니다.

## 라이선스·자료 주의
- 조선궁서체: 무료·상업 사용 가능, 수정본 판매 금지·배포 형태 유지. 폰트에서 뽑은 경로 데이터의 상업 사용 가능 여부는 확인 필요.
- Tegaki: MIT. 이 저장소는 Tegaki 코드를 포함하지 않고 외부 폴더에서 실행합니다.
