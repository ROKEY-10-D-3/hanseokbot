# stroke_fix_v1 — 획순 수정본과 로봇용 glyphData (2026-12-11)

과정 설명은 [docs/STROKE_FIX_NOTES.md](../../docs/STROKE_FIX_NOTES.md). 이 문서는 입력·결과·파일만 적는다.
판정은 `feat(checker)` 커밋 이후 검사기(ㅈ3·ㅊ4, R4 예외, X1·X2), IoU는 `hangeul_audit.geometry`(2 fu, 둥근 펜, TTF 외곽선) 기준.

## 입력
| 이름 | 내용 | SHA-256 |
|---|---|---|
| 폰트 | 조선궁서체 (`data/chosun_gs/chosun.ttf`와 같은 파일, git 제외) | `4e191bc30d23ce34797dcaf7a0965dedd67a2d85cc5dd87325ee96626cba7bea` |
| Tegaki 원본 (O) | 팀원 Tegaki export glyphData, 780항목(한글 650), 저장소에 없음 | `2c27397333b0b5e5adffcef5a7790156a51b7b34673721eb6540134b90e14f98` |
| Studio (S) | 같은 폰트, Studio에서 레퍼런스 적용 export, 저장소에 없음 | `65293a42b0a3d52b6cd77263558d6ea768ea0dceeb873731d2f1af4adf963bba` |
| 작업 후보 (F) | O에 규칙 재구성 + 먹 복원 + 글자별 선택, `work_candidate_glyphData.json` | `e6f2b173f620153d24a883a6f408db5b9f156d89a4ab9a390cb66cdbd25be869` |

채택안(`gungseo-sujung-fix2` + 자르기)의 glyph 파일은 저장소에 없어 후보로 넣지 못했다(아래 "채택안과 비교").

## 결과 파일
| 파일 | 용도 |
|---|---|
| `glyphData_best.json` | **로봇용 최종 glyphData** (783항목 = 한글 653 + 숫자·자모 130). SHA-256 `1be8d8d94263bd95cd3e806adaf5b2a37ddd0b98c54fd1a468a685600b01e6b7` |
| `glyphData_patch.json` | 그림으로 확인한 수정본 137자만. 다른 glyphData에 덮어쓰기용 (`tools/apply_patch.py`). SHA-256 `cf26a5cae92c394c991b0bc541eb618cb533fae93f26020ad64dad6955217a70` |
| `glyphData_best_hangul.json` | 위에서 한글 653자만 (채점·`data/adopted.json`용) |
| `scores/best.csv`, `scores/best.json` | `scripts/evaluate.py best glyphData_best_hangul.json --iou` 결과(글자별·요약) |
| `work_candidate_glyphData.json` | 입력 F (재현용) |
| `demo45.png` `jieut55.png` `rieul37.png` `rieul9.png` `kkum_bwi_hop.png` | 수정 글자 획순 그림(번호=획 순서, 점=시작, 화살표=끝) |
| `hw_preview.png` | hangul-writer 획을 글자 상자에만 맞춰 겹친 그림(자모 위치 어긋남 확인용) |
| 레퍼런스 | `data/references/hanseokbot-best.strokes.json`(653자), `stroke-fix.strokes.json`(137자), `hangul-writer-650.strokes.json` |

`.strokes.json`은 Tegaki 입력(획 순서·경로, 폭 없음), glyphData는 로봇 입력(획 순서·점 `[x, y, 폭]`, 1000/em, y 아래).

## 수치
### 수정본 137자 (시연 45 + ㅈ·ㅊ 55 + 세로모음·ㄹ받침 46, 겹침 제외)
| 묶음 | 결과 | IoU (전→후) |
|---|---|---|
| 시연 45자 | 통과 42 / 검토 3(가 기 카, ㄱ 꺾임 R6) / 오류 0 | 꿈뷔홉 신규 0.9693·0.9766·0.9743 |
| ㅈ·ㅊ 55자 | 55 통과 | 평균 0.9606 → 0.9630 |
| 세로모음·ㄹ받침 46자 | 46 통과 | 37자 평균 0.9634 → 0.9684 |
| 0.005 넘게 낮아진 글자 | 졸 0.968→0.958, 즌 0.968→0.961, 증 0.969→0.962, 착 0.958→0.951 | 되짚은 구간 제거 |

### 650자 전체 (+꿈뷔홉 653자)
| 데이터 | 평균 IoU | 통과 / 검토 / 오류 |
|---|---|---|
| Tegaki 원본 O | 0.9651 | — |
| 작업 후보 F | 0.9669 | 308 / 36 / 306 (650자) |
| F + 수정본 137자 | 0.9674 | 411 / 35 / 207 |
| 글자별 IoU 최고만 고름 | 0.9687 | 261 / 40 / 352 → 기각(수정 119자가 원래 오류로 돌아감) |
| **글자별 오류 최소 → IoU 최고, 수정 137자 고정 = glyphData_best (채택)** | **0.9678** (넘침 0.45%, 부족 2.78%) | **422 / 40 / 191** |

출처(같은 획이면 F로 셈): 작업 후보 428, 수정본 137, Studio 50, Tegaki 원본 38.

### 채택안과 비교
- **2026-12-11 사용자 결정으로 glyphData_best를 채택안으로 교체**(`data/adopted.json`). 아래 비교는 하지 못한 채 교체했다.
- 이전 채택안은 이전 검사기로 오류 291 / IoU 0.9633(PROJECT_CONTEXT). 검사기가 바뀌었고 채택안 glyph 파일이 없어 같은 기준 비교는 아직 못 했다.
- 비교하려면 채택안 glyphData(`outputs/sujung_eval_v1/post/fixsujung2_cut.json`, 로컬)에 `tools/apply_patch.py`로 수정본을 덮은 것과 glyphData_best를 `scripts/evaluate.py --iou`로 함께 채점한다.

## 재현 명령 (작업 환경 경로 기준, tools/README.md 참고)
```
python3 tools/fix/autofix.py <글자들> <태그>          # 자동 편집 탐색 (ㅈ·ㅊ)
python3 tools/fix/hand.py                              # 점 번호 수동 수정 + 외곽선 추적 결과 합치기
python3 tools/fix/trace_more.py; python3 tools/fix/trace_rieul.py   # 외곽선 추적
python3 tools/fix/run_rieul.py <글자들> <태그>; python3 tools/fix/tailtrim.py   # ㄹ 받침
python3 tools/fix/pick_best.py                         # 글자별 선택 → glyphData_best + 레퍼런스
python3 tools/apply_patch.py BASE.json glyphData_patch.json OUT.json
```

## Tegaki로 다시 만들 때
1. `--reference-datasets punctuation --reference-file data/references/hanseokbot-best.strokes.json` (꿈뷔홉은 글자 목록에 추가)
2. `scripts/postprocess.py --no-drop`
3. `tools/apply_patch.py`로 수정 137자 덮기 (Tegaki가 폭·획 분할을 다시 계산하므로)
4. `scripts/evaluate.py --iou`, 시연 글자는 `scripts/plot_glyphs.py`로 확인

미확인: 이 레퍼런스와 hangul-writer-650으로 Tegaki를 실제로 돌린 결과(작업 환경에서 Tegaki 실행 불가).
