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

채택안(`gungseo-sujung-fix2` + 자르기)의 glyph 파일은 저장소에 없어 후보로 넣지 못했다(아래 "이전 채택안·다른 후보와 비교").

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

### 이전 채택안·다른 후보와 비교 (2026-12-11)
IoU는 검사기와 무관하므로 저장소에 남은 모든 채점 결과(`outputs/*/scores/*.csv`, 650자)와 바로 비교할 수 있다. glyphData_best는 650자만 셈(꿈뷔홉 제외).

| 후보 | 평균 IoU | 넘침 | 부족 | 비고 |
|---|---|---|---|---|
| ref_eval_v1 / fixrokey_s045j07 | 0.9691 | 0.40% | 2.70% | Studio 설정 + 보정 레퍼런스, 자르기 전 (오류 381, 이전 검사기) |
| ref_eval_v1 / fix2, sujung_eval_v1 / fixsujung2, rokey_refonly, fixrokey | 0.9681 | 0.41~0.42% | 2.79% | 자르기 전 |
| sujung_eval_v1 / sujung | 0.9680 | 0.42% | 2.79% | 자르기 전 |
| **stroke_fix_v1 / best (현재 채택)** | **0.9678** | 0.45% | 2.79% | |
| ref_eval_v1 / studio_s045_j07 | 0.9666 | 0.64% | 2.73% | |
| ref_eval_v1 / default (Tegaki 기본) | 0.9651 | 0.69% | 2.83% | 기준선 |
| ref_eval_v1 / fixrokey_s045j07+cut | 0.9646 | 0.44% | 3.12% | |
| sujung_eval_v1 / **fixsujung2+cut (이전 채택)** | **0.9633** | 0.46% | 3.23% | |
| ref_eval_v1 / fix2+cut, fixrokey+cut, sujung+cut, rokey_refonly+cut | 0.9631~0.9633 | 0.46% | 3.23~3.25% | |
| ref_eval_v1 / default+cut | 0.9568 | 0.75% | 3.61% | |

- **이전 채택안 대비 IoU +0.0045** (0.9633 → 0.9678). 글자별(`scores/iou_vs_prev.csv`): 좋아짐 209 / 같음(±0.001) 407 / 나빠짐 34. 0.01 넘게 좋아짐 100자, 0.01 넘게 나빠짐 7자.
  - 크게 좋아진 글자: 붙 0.895→0.966, 품 0.907→0.967, 접 0.917→0.975, 름 0.915→0.971, 잡 0.922→0.975, 블 0.912→0.965, 발 0.928→0.977, 단 0.911→0.959
  - 크게 나빠진 글자: 룹 0.972→0.951, 벤 0.956→0.939, 닉 0.976→0.959, 륙 0.974→0.958, 주 0.959→0.944, 렸 0.966→0.953, 릉 0.954→0.942, 졸 0.967→0.958
  - 시연 42자(650자 안): 0.9675 → 0.9699
- 자르기 전 후보들(0.968~0.969)은 IoU가 더 높지만 이전 검사기로도 오류 354~402자라 쓰지 않았다(자르기 `--no-drop`이 먹을 조금 깎는 대신 되짚기 오류를 줄인다).

### 획순 판정: 같은 검사기로 비교
- 이전 채택안 glyph 파일이 저장소에 없어 **현재 검사기**로는 이전 채택안을 채점할 수 없다.
- 대신 glyphData_best를 **이전 검사기**(main의 `checker.py`, ㅈ2·ㅊ3, X1·X2 없음)로 채점하면 650자 오류 300 / 검토 27 / 통과 323. 이전 채택안 오류 291 / 검토 25 / 통과 334.
  - 이 300자 중 85자는 R1(획 수)만 걸림 = 대부분 ㅈ·ㅊ을 3·4획으로 쓴 글자(이전 검사기는 2·3획이 기준). 반대로 이전 채택안의 X1·X2 유형(거꾸로 삐침, 파임 먼저)은 이전 검사기가 못 잡는다.
  - 즉 어느 한 검사기로만 보면 두 후보가 공정하게 비교되지 않는다. 이전 채택안 glyph 파일로 현재 검사기 채점을 하면 결론이 난다:
    `scripts/evaluate.py prev outputs/sujung_eval_v1/post/fixsujung2_cut.json --iou --out outputs/stroke_fix_v1/scores` (그 파일이 있는 로컬에서).
- 2026-12-11 사용자 결정으로 glyphData_best를 채택안으로 교체(`data/adopted.json`).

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
