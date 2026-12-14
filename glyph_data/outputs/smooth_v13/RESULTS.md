# smooth_v13 (후보, 2026-12-14)

입력 `outputs/smooth_v12/glyphData_best.json` → `scripts/fix_manual_v13.py` (원래 점만 자르기·뒤집기·잇기·순서 변경). 바뀐 글자 48자(`fixes.json`).

| 묶음 | 글자 | 고친 것 |
|---|---|---|
| ㅅ 머리 규칙 (20자) | 갔 갖 겠 겼 냈 렸 롯 몇 및 빛 쓰 았 었 였 왔 웠 있 찾 켰 했 | ㅅ·ㅈ·ㅊ 머리가 파임에 붙어 삐침이 이음점에서 시작 → [머리+삐침][이음점에서 파임] |
| 기둥 → 받침 ㄱ | 렉 젝 텍 학 확 획 먹 | 기둥을 ㄱ 가로 높이에서 잘라 아래를 ㄱ 세로로 |
| ㅜ·ㅗ 세로 | 룹 품 홈 | ㅜ 세로와 받침 분리, 되짚기 뺌, 홈은 ㅇ 한 바퀴 + ㅗ 세로 위→아래 |
| 겹받침 | 값 없 않 밖 | 왼쪽 자음 다 쓰고 오른쪽 자음(ㅂ = 왼·오른·가운데·아래), 않의 ㅎ: 꼭지 위치·ㅇ 한 획 |
| ㅁ·ㅂ | 면 보 캠 웹 됨 | ㅁ = 왼·ㄱ·아래, ㅂ 4획, 면의 ㅁ 오른 세로와 ㅕ 곁획 분리 |
| 기타 | 료 또 욕 용 졌 쳐 | 되짚기 뺌(료), ㄸ 6획(또), ㅇ 반시계(욕 용), 파임은 가장 낮은 점까지, ㅕ 아래 곁획으로 올라가는 V자 이음 조각은 뺌(졌 쳐 — 글자 IoU 오히려 올라감: 졌 0.940→0.948, 쳐 0.954→0.959) |
| 남은 것 | 준 쪽 탑 | ㅡ 한 획 뒤 ㅜ 세로(준), 첫 ㅈ 파임 끝에 붙은 ㅗ 세로를 잘라 ㅈㅈ 다음으로 — 점 추가 없음(쪽), ㅂ 오른 세로 지그재그 뺌(탑) |

| 지표 (12/14 검사기) | smooth_v12 | **smooth_v13** |
|---|---|---|
| 통과 / 검토 / 오류 (672자) | 654 / 4 / 14 | **670 / 1 / 1** |
| 표준 획순 일치 (653자, compare_standard) | 641 | **653** |
| 자모 정답 모두 맞음 (jamo_answer) | 645 | **671** |
| IoU | 0.95985 | 0.95990 |

남은 것: 오류 벤(폰트 ㅂ 가운데 가로가 −32°라 왼→오른으로 그으면 X1, 획순은 표준과 같음), 검토 웃(R7: ㅜ 세로 끝과 ㅅ 삐침 시작이 폰트에서 이어짐, 획순은 맞음).
자모 불일치 퇴(폰트의 ㅗ 세로가 ㅌ 아래에서 비스듬히 내려오는 모양 — 획순은 맞음).
바꾼 48자는 모두 표준·v12와 나란히 그려 확인함. **실제 로봇 확인 전.**

다시 만들기:
```
python3 scripts/fix_manual_v13.py outputs/smooth_v12/glyphData_best.json outputs/smooth_v13
python3 scripts/evaluate.py smooth_v13 outputs/smooth_v13/glyphData_best_hangul.json --iou --out outputs/smooth_v13/scores
python3 scripts/compare_standard.py /tmp/cmp v12=outputs/smooth_v12/glyphData_best.json v13=outputs/smooth_v13/glyphData_best.json
python3 scripts/jamo_answer.py /tmp/ja outputs/smooth_v13/glyphData_best_hangul.json   # docs/JAMO_ANSWER.md를 다시 씀 — 커밋하지 않을 땐 되돌림
```
