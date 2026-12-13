# 자료 조사 — 획 시작·끝, 역입, 끌림 보상, 꺾임 (2026-12-13)

## 왜 조사했나
12/13 실기에서 글씨 품질을 막는 문제가 여럿 남았고, 우리 방식(닿기를 획 스플라인 안에서, 끌림 보상 K 추정값, 역입 없음)이 맞는지 근거가 없었다.

| 문제 | 사례 | 조사로 알고 싶었던 것 |
|---|---|---|
| 획 시작 혹·먹 방울, 명령보다 깊이 눌림 | [⑧](TROUBLESHOOTING.md) ⑥ ⑨ | 다른 연구는 붓을 어떻게 종이에 내리나 |
| 역입·기필이 없음, 짧은 곁획이 점처럼 | 12/12 ⑰, ⑨ | 역입의 기준(방향·거리·누름)과 로봇 구현 |
| ㅇ이 6자, 획 끝 튐, 꺾임 뿔 | ⑦ | 붓끝 처짐(끌림)을 어떻게 재고 보정하나, 꺾임·획 끝에서는 |
| 꺾임에서 경로가 바깥으로 넘침 | ⑧ | 두산 `movesx`·`moveb`의 꺾임 동작 |

방법: 웹 검색(영어·한국어·중국어) + 관련 논문 두 편 본문 읽기. **한계:** 두 논문은 본문 앞부분(약 40k자)만 원문 그대로, 뒷부분은 요약으로 읽음 → **(요약)** 표시 수치는 쓰기 전에 원문 확인 필요. 서예 기법 출처는 블로그·카페 글(교재로 교차 확인 필요). 한글 서예 로봇의 붓 궤적을 다룬 국내 논문은 찾지 못함.

## 찾은 것

### 1. 역입 — 서예 기준 (블로그·카페, 확인 필요)
| 획 | 기필 (역입) | 수필 |
|---|---|---|
| 가로획 → | 붓을 댄 뒤 **왼쪽으로 잠깐** → 오른쪽 | 오른쪽 끝에서 꺾어 **왼쪽으로 되돌림** |
| 세로획 ↓ | 붓을 댄 뒤 **위로** → 아래 | 아래 끝에서 꺾어 **위로 거둠** |
| 원칙 | 가려는 방향의 **반대쪽으로 먼저 대어** 붓끝이 드러나지 않게(장봉) | — |
- 궁체 세로획: 붓을 45°로 대고 시작해 점점 가늘게(카페 글)

### 2. 역입·수필 — 로봇 구현 (Guo 외 2025, Electronics 14(15):3000)
- **역봉 입필(逆锋入笔):** 붓대가 진입선을 따라 d만큼 나가며 누름 0 → **최소값 w_min**, 다시 시작점으로 돌아오며 w_min → 0, 그 뒤 획. 역입 구간은 **아주 얕게**. 순봉 입필은 시작점에서 바로
- **장봉 수필(藏锋收笔):** 획 끝에서 붓대가 d만큼 더 나가며 들어 올려 붓끝이 종이 바로 위에서 끝남. 노봉 수필은 바로 듦
- 획 종류별 규칙표는 없음. 세로획은 "내려가려면 먼저 위로"를 지켜야 기준과 맞았다고 함
- d·w_min 수치 없음. 실험 획 속도 약 20~23 mm/s (요약), 로봇 Aubo-i5

### 3. 획 시작 누름 제한 (Zingrebe·Gülzow·Deussen 2023, Robotics 12(3):72)
- 원문: **붓을 수직으로 바로 내리면 먹 방울이 생겨 시작 압력을 제한한다** — ⑧과 같은 결론
- (요약) 깊이 = min(원래 깊이, 첫 먹 깊이 + a × 시작점에서 거리). 기울기 a = 0.5, 1.0 비교(mm/mm). 작을수록 방울↓, 굵기 덜 나옴. 붓은 첫 점 위에서 수직으로 내림
- **우리 `--land-mm` 실패(⑧ 시험 1)와의 차이:** 우리는 경사를 시작점 **앞**(공중→종이)에 둬서 꼬리. 이 논문은 시작점에서 깊이 0으로 닿고 **획 안에서** 점점 누름 → 꼬리 없음
- (요약) 들 때 붓털이 앞으로 넘어가 **획이 길어짐**(모델 밖, 향후 과제) — 우리의 획 끝 튐·꼬리와 같은 현상

### 4. 끌림(처짐) 보상
- **Zingrebe 2023:** 점마다 진행 방향으로 L 앞당김, **첫 점 L = 0** (우리 `--drag-k`와 같은 구조). L은 깊이·곡률(1/r)의 선형 회귀(계수는 그림에만). **측정: 여러 반지름의 반원을 여러 고정 깊이로** 긋고 사진에서 접촉원 접선으로 처짐을 잼. (요약) 곡률이 크면 처짐을 과소평가 → 작은 ㅇ은 K가 더 커야 할 수 있음
- **Guo 2025:** 붓대-붓끝 거리 d 고정. 호: 붓대 반지름 √(r²+d²) (우리 `drag_comp`과 같음). **꺾임(折): 붓대가 꺾임점을 중심으로 반지름 d 호를 돌며 방향을 바꿈** → 꺾임 뿔 대책 후보
- **Lin 2020 (Applied Sciences 10(23):8694):** 붓 자국을 물방울 모양(베지어 4개)으로, 붓대 이동·높이 → 폭·처짐·각도 표(높이 1·2·3 mm). 시작은 수직 하강, 끝은 수직 상승만(역입 없음)

### 5. 두산 로봇 동작 (매뉴얼)
- `moveb`: 직선·원호 구간을 **블렌딩 반지름**으로 이어 등속. 반지름 0은 에러, SW 2.8 이상은 구간 절반을 넘으면 자동 축소. 반지름이 작고 빠르면 꺾임 구심 가속 큼(경고)
- `movesx`: 경유점을 지나는 스플라인, `vel_opt`로 등속. **경유점 근처 넘침(overshoot)에 대한 설명은 없음** → 우리 로그(xy 이탈 0.4~0.7 mm)가 유일한 근거. 설치된 `DSR_ROBOT2.py`의 `moveb` 시그니처는 확인 필요

## 우리 작업에 적용 (제안, 실기 확인 전)
1. **시작 깊이 경사** (Zingrebe): 시작점에서 첫 먹 깊이로 닿고 a = 0.5~1.0으로 점점 누름. 진입은 시작점 바로 위(첫 먹 높이 + 0.5 mm 이하, lead 0.5)로 낮춰 스플라인 안의 수직 낙차를 작게
2. **역입은 얕게** (Guo): 역입 구간 누름을 최소(시작 깊이 × 0.1~0.2)로. 12/13 시험 2(시작 깊이 × 0.5)는 깊이 오차가 커짐(⑧)
3. **획 끝**: 끝 2 mm에서 끌림 보상·깊이를 0으로(획 길어짐 대응), 가로획은 왼쪽·세로획은 위로 되돌리는 수필 후보
4. **꺾임**: 끌림 보상에 "꺾임점 중심 반지름 d 호" 규칙, 또는 작은 반경으로 둥글리기 / `moveb` 시험
5. **K 측정**: `brush_lut`에 반원 패턴(반지름 3·5·10 mm × 깊이 3단계) 추가

## 출처
- Zingrebe, Gülzow, Deussen (2023) Robotic Writing of Arbitrary Unicode Characters Using Paintbrushes. Robotics 12(3):72 — https://www.mdpi.com/2218-6581/12/3/72
- Guo 외 (2025) Brush Stroke-Based Writing Trajectory Control Model for Robotic Chinese Calligraphy. Electronics 14(15):3000 — https://doi.org/10.3390/electronics14153000
- Lin, Chen, Lin (2020) Calligraphy Brush Trajectory Control by a Robotic Arm. Applied Sciences 10(23):8694 — https://doi.org/10.3390/app10238694
- Wang 외, Robot Calligraphy using Pseudospectral Optimal Control with a Dynamic Brush Model — https://arxiv.org/pdf/2003.01565
- Lam & Yam (IROS 2009) Stroke Trajectory Generation with a Geometric Brush Footprint Model — http://vigir.missouri.edu/~gdesouza/Research/Conference_CDs/IEEE_IROS_2009/papers/0672.pdf
- Three-Dimensional Trajectory Planning for Robotic Chinese Calligraphy (Springer 2026) — https://link.springer.com/article/10.1007/s44196-026-01222-1
- Fang 외 (CHI 2024) Three-Axis Plotter for Calligraphy Learning — https://dl.acm.org/doi/10.1145/3613904.3642792
- 基于毛笔建模的机器人书法系统 (智能系统学报) — https://html.rhhz.net/tis/html/202006033.htm
- Doosan 매뉴얼 moveb — https://manual.doosanrobotics.com/en/programming-manual/3.2.1/publish/moveb , movesx — https://manual.doosanrobotics.com/en/programming/2.9/Publish/movesx
- 서예 기법(블로그·카페): https://blog.daum.net/cko1023/15806068 , https://m.cafe.daum.net/callipia/RwT/108 , http://blog.daum.net/chamsaemmul/18283999
