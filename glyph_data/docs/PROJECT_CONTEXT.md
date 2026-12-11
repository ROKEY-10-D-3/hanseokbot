# 프로젝트 맥락 (진행 상태·결정·수치)

LLM과 팀이 함께 보는 현재 상태 요약. 방식·단계는 `DEVELOPMENT_PLAN.md`, 평가 기준은 `EVALUATION.md`.
경로는 `glyph_data/` 기준. 저장소: https://github.com/ROKEY-10-D-3/hanseokbot (공개, 프로젝트명 한석봇/HANSEOKBOT)
마지막 갱신: 2026-12-11.

## 범위
- 상위 프로젝트: 한석봇(HANSEOKBOT). 두산 M0609 + RG2 + 카트리지 붓펜으로 조선궁서체 한글 쓰기 (ROS 2, 1주, Notion 제출).
- `glyph_data/`: **오프라인 획 데이터 생성·검증**까지. 로봇 쪽은 `ros2_ws/`(작성 예정). 로봇 실행·mm 변환·누름 깊이 LUT는 범위 밖.
- 측정하지 않은 Z·힘·자세를 만들지 않는다. width는 잉크 폭이지 압력이 아니다.

## 현재 채택안 (2026-12-11)
1. Tegaki(gkurt/tegaki `bf18556`, generator 1.1.0) Geometry 파이프라인, 기본 파라미터.
2. `--reference-datasets punctuation --reference-file data/references/gungseo-fix2.strokes.json` (한글 내장 참조 끔).
3. `scripts/postprocess.py --no-drop` (짧은 되짚기만 자름).
- 결과: 오류 299 / 검토 25 / 통과 326, IoU 0.9633, 넘침 0.46%, 부족 3.23% (650자, docs/EVALUATION.md 기준).
- 비교 대상: Tegaki 기본 429/37/184, IoU 0.9651. 팀원 레퍼런스 그대로 402/25/223, IoU 0.9681.

## 입력 (검증 완료)
- `data/chosun_gs/chosun.ttf`: 조선궁서체/ChosunGs, unitsPerEm 1000, sha256 `4e191bc3…7bea`. **git 제외**(라이선스: 배포 형태 유지).
- `data/chosun_gs/glyphData.json`: 팀이 처음 받은 Tegaki Raster 출력 650자(3,577경로/29,534점). 기준선 비교용.
- 원본 ZIP: `.archive/originals/tegaki_hangeul.zip`(git 제외). 해시·통계 `data/chosun_gs/manifest.json`.
- 레퍼런스: `data/references/` (README에 출처·해시). 후보 `sujung.strokes.json`(팀 수동 수정본 변환, 평가 전).
- glyphData 필드: 점 `[x, y, width]`(1000/em, y 아래), 경로 `d·a·t·r`은 애니메이션 값이라 무시.

## 측정 결과 (출력 폴더별)
- `outputs/baseline_v2`: Raster 원형 모델 IoU 0.888111(4 fu), 기하 테스트 통과. 단일점 경로 322개/256자.
- `outputs/check_review_v1`: 같은 TTF·2 fu에서 Raster 0.888103 vs Geometry 0.965080(nib 포함 0.974466). 넘침 5.17%→0.69%.
- `outputs/tegaki_regen_v1`: 기본 설정 재생성 = 받은 Geometry 데이터 바이트 동일. Studio 캡처 값(spur 0.45/junction 0.7)은 IoU +0.0015로 미미.
- `outputs/ref_eval_v1`: 후보 11개 순위, 채택안 결정(RESULTS.md). 비교 페이지 https://claude.ai/artifact/5XwEVD1Cx1zFGazJXumT2z
- 검사기 신뢰도: 각·갈·수 검출. 통과 표본 8자 중 2자(숭·대) 미검출 → 시연 글자는 육안 확인.

## 팀 결정 대기
- 궁서체 이어 쓴 획(ㄹ·ㅁ)을 한 획으로 인정할지 (현재: 적으면 '검토')
- ㅈ·ㅊ 획수 관례 (현재: Tegaki 2·3획)
- 시연 문구·글자 목록

## 팀 공용 문서와 다른 점 (Notion 등 갱신 필요)
- Geometry IoU: 팀 문서 0.955/넘침 0.73% ↔ 여기 0.9651/0.69%(2 fu 연속 원형). 측정 조건을 명시해 통일.
- 획순 출처: 팀 문서 "Tegaki 내장 한글 참조 → 검증 통과분" ↔ 현재 채택은 gungseo-fix2 레퍼런스(내장 참조 끔).
- 검사기: 팀 문서 8규칙 결과(통과 240/검토 186/오류 224)는 이 저장소에 코드가 없어 재현 불가. 현재 기준은 EVALUATION.md.

## 다음 작업
1. 팀 결정 반영 후 기준·검사기 갱신, 재채점.
2. 시연 글자 확정(자동 오류 0 + 육안). 필요하면 Studio에서 그려 레퍼런스에 추가.
3. glyph_db 출력 형식 정의·구현(글자/획/순서/XY/폭/펜 들기/단위/출처·수동 표시).

## 주의
- 이전에 본 다른 Geometry 자료는 조선100년체였다. 다른 폰트 결과로 방식을 비교하지 않는다.
- 재샘플링·점 추가는 정확도 개선이 아니다. 시각화 clipping으로 넘침을 숨기지 않는다.
- 25 mm/em ≠ 글자 잉크 높이 25 mm. scale=L/unitsPerEm을 XY·width에 같이 적용.
- arXiv 2003.01565는 철회된 중복 제출 → 1911.08002로 인용.

## 출처
- Tegaki https://github.com/gkurt/tegaki , 생성 가이드 https://tegaki.ink/guides/generating/
- 폰트 배포 https://event.chosun.com/100/100font.html
- 획순 원칙(교육 자료) https://geulssibang.com/hangul/order/
