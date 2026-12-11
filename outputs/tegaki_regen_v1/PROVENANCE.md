# Tegaki 재생성 출처 (2026-12-11)

- Tegaki: https://github.com/gkurt/tegaki @ `bf18556996d9683326e8f2130bd50e7632e9f187` (tegaki-generator 1.1.0), 로컬 `/home/jung/ws_cobot_pjt/tegaki`
- 실행기: bun 1.4.5 (`~/.bun/bin/bun`), 의존성 `bun install --filter tegaki-generator --filter tegaki`
- 입력 TTF: `data/chosun_gs/chosun.ttf` sha256 `4e191bc30d23ce34797dcaf7a0965dedd67a2d85cc5dd87325ee96626cba7bea`
- 글자: `data/chosun_gs/glyphData.json`의 키 650자 (순서 동일)

## default/
```
cd /home/jung/ws_cobot_pjt/tegaki
bun start generate --font-file <chosun.ttf> -c "<650자>" -o <out>/default
```
- 모든 옵션 기본값 (pipeline=geometry, extraction=ink-graph, stroke-order=auto, han-locale=ja,
  reference-datasets=전체, ink-sample-ratio=0.006, ink-spur-tolerance=0.5, ink-junction-reach=0.6,
  ink-serifs=true, continuation-max-bend-deg=75, line-cap=auto, bezier-tolerance=0.5)
- 결과 glyphData.json sha256 `cb4808c1…d20f` = check.zip 제공 `geometry_glyphData_650.json`과 **바이트 동일**.
  → 제공 Geometry 데이터는 이 커밋·이 TTF·기본 설정으로 생성된 것으로 재현 확인.
- stroke_order_report.{txt,json}: `bun start stroke-order-report` 같은 TTF·650자 (기본 옵션만 지원)

## studio_s045_j07/
- Studio 캡처 값: `--ink-spur-tolerance 0.45 --ink-junction-reach 0.7`, 나머지 기본.
- 결과 (scripts/compare_variants.py, 2 fu 원형 이동 영역, nib 제외 → iou_default_vs_studio.csv):

| 변형 | IoU 평균 | 넘침 | 부족 | 최종 획 수=참조 |
|---|---|---|---|---|
| default | 0.965080 | 0.6925% | 2.8344% | 455 |
| studio (s0.45/j0.7) | 0.966576 | 0.6419% | 2.7307% | 469 (+32/−18) |

- 597자 경로가 달라짐, 62자 획 수 변화. IoU 개선 345자/악화 245자. 최대 개선 추 +0.063, 최대 악화 급 −0.021.
- 획 수 일치는 획순·방향 정답을 뜻하지 않음. 8규칙 검사기·육안 확인 전에는 채택 판단 보류.
