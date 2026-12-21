# brush_lut — 붓펜 깊이 ↔ 굵기 측정

붓펜을 단 로봇으로 깊이별 직선을 긋고 굵기를 재서 측정표(LUT)를 만드는 구역입니다.
결과 `lut.json`은 로봇 쪽(ros2_ws)이 목표 굵기 → 누를 깊이를 계산할 때 씁니다.

```
config.yaml        선 길이·간격·속도·깊이 목록 (로봇·종이 설정은 ../ros2_ws/config/robot.yaml)
draw_lines.py      깊이별 직선 긋기 (작업면 값은 ../ros2_ws/config/workspace.json)   --plan: 로봇 없이 계획만
measure_width.py   스캔·사진 → 선마다 굵기 CSV (+ 번호 확인용 그림)
plot_lut.py        굵기 CSV → lut.json, lut.png
lutlib.py          선 배치, 굵기 측정, LUT 역변환 (테스트: python3 -m pytest -q tests)
data/<날짜>/        실험별 결과 (원본 스캔은 data/<날짜>/raw/, git 제외 — 팀 드라이브 보관, 12/13 사진은 archive/pre-refactor-1218 브랜치에도 있음)
```

## 실험 절차
0. **먼저 손으로**: 실제로 쓸 종이에 붓펜을 세워 눌러 보고 최소·최대 굵기, 번짐을 본다 → 종이·글자 크기 후보 결정.
1. **준비**: 붓펜을 거치대에서 집고(`pen_station.py pick`, 늘 기울여 깊게 잡기 — `ros2_ws/config/robot.yaml` `tilt_grip`), 붓펜 길이를 `calibrate.py pen --touch`로 잼(TCP는 `GripperDA_v1` 하나, `ros2_ws/README.md` "TCP는 하나").
   종이는 테이프로 고정(로봇 축과 나란하지 않아도 됨 — 보정에서 회전을 잰다).
2. **작업 영역 보정** (`ros2_ws/README.md` "작업 영역 보정"): `calibrate.py pen` → `workspace` → `check`(붓펜 없이) → 붓펜 집기 → `zero`.
   먼저 `sodvir`로 동작만 확인하고, 실제 값은 `sodreal`에서 잰다.
3. **깊이별 직선** `draw_lines.py --dir h`: 깊이 0점 기준 0~2.2 mm(0.2 간격, 12개, 12/13 2.6→2.2) × 3회, 길이 50 mm, **종이 한 장**(2026-12-13).
   줄 = 깊이(위 0 → 아래 끝, 8 mm 간격), 열 = 반복. 긋는 순서는 열마다 깊이 한 바퀴씩(시간 변화와 깊이 효과를 나누려고).
   **글씨와 같은 움직임**(2026-12-12): 공중 진입·이탈(0.5 mm 앞·3 mm 위), 1 mm 재분할 스플라인, 20 mm/s 등속·가속 100(12/13 40·400 → 20·100, 그때 `write_text.py` 기본과 같게. 지금 글씨 속도는 `ros2_ws/config/options.json` `write_text.speed`라 표를 다시 잴 때 맞출지 확인). 종이 위에서 멈추지 않음.
   선마다 손끝 위치를 기록해 CSV에 속도(평균, 10~90%)를 남김 → 등속이 아닌 선은 굵기 비교에서 빼거나 따로 봄.
   방향 확인: `--dir hr`/`vr`(같은 자리를 거꾸로 ← ↑)를 `--depths 0.4,1.2,2.0 --repeats 2`처럼 일부만. 차이가 크면 둥근 펜 가정(방향 무관)을 바꿈.
   한 장 배치는 `config.yaml`의 `order: sweep`. 빼면 예전 여러 장 배치(줄마다 선 하나, 장 사이 종이 교체 안내).
4. **굵기 재기**: 위에서 수직으로 찍은 사진(그림자 없이) → `measure_width.py 사진 lines_h.csv`. 자는 없어도 됨:
   8 mm 줄 간격으로 축척을 잡고(위치마다 따로, 비스듬한 사진 보정), 사진 회전은 위 줄이 가는 쪽으로 자동.
   끊긴 선은 `coverage`(먹이 덮인 비율)로 남고 `plot_lut.py`가 90% 미만은 뺀다. `_check.png`로 칸이 맞는지 확인한다.
5. **LUT**: `plot_lut.py` → 가로·세로 차이, 반복 편차, 굵기 범위 확인 → `docs/PERF_LOG.md`에 한 줄 기록.

```bash
cd brush_lut
python3 draw_lines.py --out data/2026-12-13_v20 --dir h --cols-reverse  # 한 장 36개, 3열부터 (--plan: 계획만)
python3 measure_width.py data/2026-12-13/raw/<사진>.jpg data/2026-12-13_v20/lines_h.csv   # 그림자 평탄화 기본
mv data/2026-12-13/raw/<사진>_widths.csv data/2026-12-13_v20/widths_h.csv  # raw/는 git 제외
python3 plot_lut.py data/2026-12-13_v20/widths_h.csv --out data/2026-12-13_v20 --repeats 2,3   # 첫 바퀴 제외
```

## 판단 기준
- **2026-12-18 얇은 붓펜 (`data/2026-12-18_thin`, 임시):** 깊이 0.1~1.9 → 굵기 0.44~1.27 mm(7단계). 휴대폰 사진으로 잰 값이라 오차 ±0.3 mm로 추정하고, 가까이 찍어 다시 재야 함(`lut.json` `note`). 같은 깊이에서 굵은 붓펜보다 가늚.
- **2026-12-13 20 mm/s (`data/2026-12-13_v20`):** 깊이 0~2.2 → 굵기 0.52~2.01 mm, 반복 편차 최대 0.10 mm. 깊은 쪽이 40 mm/s보다 0.15~0.2 mm 굵음. **처음 그은 열이 얕은 깊이에서 가늚**(두 번 다 첫 열, 열 순서를 뒤집어 확인) → 위치가 아니라 붓이 덜 풀린 시간 효과, 표는 둘째·셋째 바퀴로(`--repeats 2,3`).
- **2026-12-13 40 mm/s (이전):** 굵기 0.44~2.14 mm, 깊이에 거의 직선. 같은 깊이에서 3열이 1열보다 0.2~0.35 mm 굵음(위치·시간 원인 미확인). 글씨가 어느 표를 쓰는지는 `ros2_ws/config/workspace.json` `pens.<종류>.lut`(없으면 `robot.yaml` `writing.lut`)에서 확인.
- 굵기 범위: 글자 한 칸 40 mm에서 필요한 굵기는 중앙값 3.0, 상위 5% 4.0, 최대 5.1 mm → 30 mm 칸이면 × 0.75 = 중앙값 2.3, 상위 5% 3.0, 최대 3.8 mm, **지금 기본 25 mm 칸이면 × 0.625 = 중앙값 1.9, 상위 5% 2.5, 최대 3.2 mm(계산값)**. 붓펜 최대 굵기로 글자 크기를 정한다.
- 반복 편차가 크면(같은 깊이 std > 0.3 mm) 속도·종이·잉크 상태를 먼저 의심한다.
- 선을 그을수록 굵기가 줄면 잉크 소모 영향 → 붓펜 교체 기준(HMI 관리자 페이지의 X회) 근거로 쓴다.

## 확인 필요 (실기 전)
- 붓펜 사용 허용 여부(액상 재료 규정, 강사 확인).
- `orientation` 값: 교육 예제(`rokey/move.py`, 교육 자료·저장소 밖)는 `posx(…, 45, 180, 45)`, 우리는 `0 180 0`(2026-12-12 결정). TCP는 예제와 같은 `GripperDA_v1` 하나를 쓰고 붓펜 길이는 `pen_z()`가 더한다.
- 작업면은 붓펜 없이 그리퍼 손끝으로 힘 제어 접촉으로 잰다(`calibrate.py workspace`). 붓 끝은 부드러워 힘으로 접촉을 잡기 어렵다고 보고 먹이 묻는 선(`zero`)으로 맞춘다.
