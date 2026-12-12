# brush_lut — 붓펜 깊이 ↔ 굵기 측정

붓펜을 단 로봇으로 깊이별 직선을 긋고 굵기를 재서 측정표(LUT)를 만드는 구역입니다.
결과 `lut.json`은 로봇 쪽(ros2_ws)이 목표 굵기 → 누를 깊이를 계산할 때 씁니다.

```
config.yaml        선 길이·간격·속도·깊이 목록 (로봇·종이 설정은 ../ros2_ws/config/robot.yaml)
draw_lines.py      깊이별 직선 긋기 (작업면 값은 ../ros2_ws/config/workspace.json)   --plan: 로봇 없이 계획만
measure_width.py   스캔·사진 → 선마다 굵기 CSV (+ 번호 확인용 그림)
plot_lut.py        굵기 CSV → lut.json, lut.png
lutlib.py          선 배치, 굵기 측정, LUT 역변환 (테스트: python3 -m pytest -q tests)
data/<날짜>/        실험별 결과 (원본 스캔은 data/<날짜>/raw/, git 제외)
```

## 실험 절차
0. **먼저 손으로**: 실제로 쓸 종이에 붓펜을 세워 눌러 보고 최소·최대 굵기, 번짐을 본다 → 종이·글자 크기 후보 결정.
1. **준비**: 붓펜을 그리퍼로 수직으로 잡고(거치대에서 `pen_station.py pick`), 붓펜 길이를 `calibrate.py pen --touch`로 잼(TCP는 `GripperDA_v1` 하나, `ros2_ws/README.md` "TCP는 하나").
   종이는 테이프로 고정(로봇 축과 나란하지 않아도 됨 — 보정에서 회전을 잰다).
2. **작업 영역 보정** (`ros2_ws/README.md` "작업 영역 보정"): `calibrate.py pen` → `workspace` → `check`(붓펜 없이) → 붓펜 집기 → `zero`.
   먼저 `sodvir`로 동작만 확인하고, 실제 값은 `sodreal`에서 잰다.
3. **깊이별 직선** `draw_lines.py --dir h`, `--dir v`: 깊이 0점 기준 0~2.6 mm(0.2 간격, 14개) × 3회, 길이 90 mm.
   **글씨와 같은 움직임**(2026-12-12): 공중 진입·이탈(0.5 mm 앞·3 mm 위), 1 mm 재분할 스플라인, 40 mm/s 등속·가속 400. 종이 위에서 멈추지 않음.
   선마다 손끝 위치를 기록해 CSV에 속도(평균, 10~90%)를 남김 → 등속이 아닌 선은 굵기 비교에서 빼거나 따로 봄.
   방향 확인: `--dir hr`/`vr`(같은 자리를 거꾸로 ← ↑)를 `--depths 0.4,1.2,2.0 --repeats 2`처럼 일부만. 차이가 크면 둥근 펜 가정(방향 무관)을 바꿈.
   A5(210×148, 여백 20) 기준 가로 4장(11개/장), 세로 3장(18개/장). 중간에 종이 교체 안내. 종이를 바꾸면 같은 자리에 붙이고, 판을 옮겼으면 `workspace`부터 다시.
6. **굵기 재기**: 자를 함께 놓고 600 dpi 스캔(또는 위에서 수직 촬영) → `measure_width.py`.
   `_check.png`에서 번호 순서가 계획(위→아래, 왼→오른)과 맞는지 꼭 확인한다.
7. **LUT**: `plot_lut.py` → 가로·세로 차이, 반복 편차, 굵기 범위 확인 → `docs/PERF_LOG.md`에 한 줄 기록.

```bash
cd brush_lut
python3 draw_lines.py --out data/2026-12-12 --dir h
python3 draw_lines.py --out data/2026-12-12 --dir v
python3 draw_lines.py --out data/2026-12-12 --dir hr --depths 0.4,1.2,2.0 --repeats 2   # 방향 확인
python3 measure_width.py data/2026-12-12/raw/h1.png data/2026-12-12/lines_h.csv --sheet 1 --dpi 600
python3 plot_lut.py data/2026-12-12/raw/*_widths.csv --out data/2026-12-12
```

## 판단 기준
- 굵기 범위: 글자 한 칸 40 mm에서 필요한 굵기는 중앙값 3.0, 상위 5% 4.0, 최대 5.1 mm → **지금 30 mm 칸이면 × 0.75 = 중앙값 2.3, 상위 5% 3.0, 최대 3.8 mm**. 붓펜 최대 굵기로 글자 크기를 정한다.
- 반복 편차가 크면(같은 깊이 std > 0.3 mm) 속도·종이·잉크 상태를 먼저 의심한다.
- 선을 그을수록 굵기가 줄면 잉크 소모 영향 → 붓펜 교체 기준(HMI 관리자 페이지의 X회) 근거로 쓴다.

## 확인 필요 (실기 전)
- 붓펜 사용 허용 여부(액상 재료 규정, 강사 확인).
- `orientation` 값: 교육 예제(`rokey/move.py`)는 `posx(…, 45, 180, 45)`, 우리는 `0 180 0`(2026-12-12 결정). TCP는 예제와 같은 `GripperDA_v1` 하나를 쓰고 붓펜 길이는 `pen_z()`가 더한다.
- 작업면은 붓펜 없이 그리퍼 손끝으로 힘 제어 접촉으로 잰다(`calibrate.py workspace`). 붓 끝은 부드러워 힘으로 접촉을 잡기 어렵다고 보고 먹이 묻는 선(`zero`)으로 맞춘다.
