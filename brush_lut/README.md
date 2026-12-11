# brush_lut — 붓펜 깊이 ↔ 굵기 측정

붓펜을 단 로봇으로 깊이별 직선을 긋고 굵기를 재서 측정표(LUT)를 만드는 구역입니다.
결과 `lut.json`은 로봇 쪽(ros2_ws)이 목표 굵기 → 누를 깊이를 계산할 때 씁니다.

```
config.yaml        로봇 TCP·자세, 종이, 선 길이·속도·깊이 목록
draw_lines.py      로봇 동작: probe(작업면) → zero(0점) → lines(깊이별 직선)   --plan: 로봇 없이 계획만
measure_width.py   스캔·사진 → 선마다 굵기 CSV (+ 번호 확인용 그림)
plot_lut.py        굵기 CSV → lut.json, lut.png
lutlib.py          평면 맞춤, 선 배치, 굵기 측정, LUT 역변환 (테스트: python3 -m pytest -q tests)
data/<날짜>/        실험별 결과 (원본 스캔은 data/<날짜>/raw/, git 제외)
```

## 실험 절차
0. **먼저 손으로**: 실제로 쓸 종이에 붓펜을 세워 눌러 보고 최소·최대 굵기, 번짐을 본다 → 종이·글자 크기 후보 결정.
1. **준비**: 최종 홀더에 붓펜 수직 고정. 플랜지~붓 끝 길이를 재서 티치펜던트에 TCP(`config.yaml`의 `tcp` 이름)로 등록.
   종이는 로봇 x·y축에 맞춰 테이프로 고정. `config.yaml`의 `orientation`(붓 수직 자세)을 실제 로봇에서 확인.
2. **가상 확인**: `sod` → `sodvir` 후 각 단계를 실행해 동작 순서만 확인 (가상은 먹·접촉이 없음).
3. **작업면 측정** `probe`: 종이 네 모서리에서 붓 끝이 막 닿게 맞추고 Enter → `surface.json`(평면 z = ax + by + c).
   잔차 RMS가 0.3 mm보다 크면 다시 잰다.
4. **0점 찾기** `zero`: 평면 기준 −1.0 ~ +1.0 mm에서 짧은 선 11개 → 처음 먹이 묻은 offset을 입력.
5. **깊이별 직선** `lines --dir h`, `lines --dir v`: 깊이 0~4 mm(0.5 간격) × 3회, 길이 100 mm, 속도 20 mm/s.
   가로는 A4 한 장, 세로는 두 장(중간에 종이 교체 안내가 나옴).
6. **굵기 재기**: 자를 함께 놓고 600 dpi 스캔(또는 위에서 수직 촬영) → `measure_width.py`.
   `_check.png`에서 번호 순서가 계획(위→아래, 왼→오른)과 맞는지 꼭 확인한다.
7. **LUT**: `plot_lut.py` → 가로·세로 차이, 반복 편차, 굵기 범위 확인 → `docs/PERF_LOG.md`에 한 줄 기록.

```bash
cd brush_lut
python3 draw_lines.py probe --out data/2026-12-12
python3 draw_lines.py zero  --out data/2026-12-12
python3 draw_lines.py lines --out data/2026-12-12 --dir h
python3 draw_lines.py lines --out data/2026-12-12 --dir v
python3 measure_width.py data/2026-12-12/raw/h1.png data/2026-12-12/lines_h.csv --sheet 1 --dpi 600
python3 plot_lut.py data/2026-12-12/raw/*_widths.csv --out data/2026-12-12
```

## 판단 기준
- 굵기 범위: 글자 한 칸 40 mm에서 필요한 굵기는 중앙값 3.0, 상위 5% 4.0, 최대 5.1 mm. 붓펜 최대 굵기로 글자 크기를 정한다.
- 반복 편차가 크면(같은 깊이 std > 0.3 mm) 속도·종이·잉크 상태를 먼저 의심한다.
- 선을 그을수록 굵기가 줄면 잉크 소모 영향 → 붓펜 교체 기준(HMI 관리자 페이지의 X회) 근거로 쓴다.

## 확인 필요 (실기 전)
- 붓펜 사용 허용 여부(액상 재료 규정, 강사 확인).
- `orientation` 값과 TCP 등록 방식: 교육 예제(`rokey/move.py`)는 `posx(…, 45, 180, 45)`와 `set_tcp("GripperDA_v1")`을 쓴다. 붓펜 TCP는 새로 등록해야 한다.
- 붓의 부드러운 끝은 힘 센서로 접촉을 잡기 어려워 `probe`는 손으로 맞추는 방식으로 했다(`get_tool_force`는 있으나 미사용).
