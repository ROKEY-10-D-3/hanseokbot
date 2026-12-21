# portrait — 붓 초상화 (사진 → 로봇 획)

사진 한 장을 붓펜으로 그릴 획(점 열 + 굵기, mm)으로 바꾼다. 웹앱(`hmi/portrait.py`)이 이 폴더를 `sys.path`에 넣고 불러 쓴다.
로봇 실행·mm 배치·누름 깊이는 `hmi/`·`ros2_ws/`가 맡는다. 웹에서의 흐름은 [hmi/README](../hmi/README.md) 「붓 초상화」.

## 준비 (PC마다 한 번)
```bash
bash hmi/tools/setup_portrait.sh           # mediapipe(--no-deps, 고정 버전) + 모델 → portrait/models/
bash hmi/tools/setup_portrait.sh --check   # 설치 없이 상태만
```
- 그냥 `pip install mediapipe` 하면 numpy 2가 같이 깔려 ROS 2·PyQt5가 깨질 수 있다. 위 스크립트를 쓴다.
- OpenCV는 Ubuntu 기본(`python3-opencv`, `cv2.ximgproc` 필요). 그 밖에 numpy·scipy·Pillow.
- 필요한 모델 2개 (`portrait/models/`, 저장소에 안 올림):

| 파일 | 용도 | 받는 곳 |
|---|---|---|
| `face_landmarker.task` | 얼굴 자리 찾기 | https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task |
| `selfie_multiclass_256x256.tflite` | 사람·머리카락·옷 분할(배경 지우기) | https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/latest/selfie_multiclass_256x256.tflite |


## 웹이 쓰는 선화 (먹 그대로, v22 계열)
기본 모드의 선은 모두 사진에서 딴다(XDoG 먹 + 결을 따르는 머리카락). 얼굴 인식은 자리를 찾는 데만 쓴다.
각 버전은 앞 버전을 감싸서 덧붙인 구조라 **사슬 전체가 필요하다**:
`xdog_v22_10` → `xdog_v22_9` → `xdog_default`(v22.8) → `xdog_v22_8` → `v22_7` → `v22_6` → `v22_5` → `xdog_portrait`(v22).
서로 다른 버전을 한 프로세스에서 같이 쓰지 않는다.

| `HANSEOK_PORTRAIT` | 모듈 | 내용 |
|---|---|---|
| `ink` (기본) | `xdog_v22_10.py` | v22.10: 눈동자를 사진에 보이는 영역만큼 채우고, 안광은 사진의 실제 밝은 점만 비움 |
| `v22.9` | `xdog_v22_9.py` | v22.9: 눈만 큰 사진(1440 px)에서 다시 따고 더 가는 선으로 |
| `v22.8` | `xdog_default.py` | v22.8: 앞머리·이마선·턱선·머릿결 정리, 사이트 미리보기 크기에 맞춤 |
| `v22` | `xdog_portrait.py` | v22: XDoG 먹 + 머릿결, 배경 지움 |

버전 기록 (사이트에서는 직접 고를 수 없는 중간 단계 포함):
- v22 (12/16): 얼굴 선을 모두 사진에서 딴 먹 모양 그대로.
- v22.5: 시스루 뱅 — 앞머리 가닥 대표 몇 개만, 사이로 보이는 눈썹 한 획.
- v22.6: 머릿결을 덩어리 단위로(덩어리 경계 + 안쪽 흐름선).
- v22.7: 이마 경계선을 사진에서 보이는 곳만 한 줄로.
- v22.8 (12/17 기본 → 지금 되돌리기용): 시스루 앞머리를 정수리부터 잇기, 턱선 한 줄, 겹선·토막 정리.
- v22.9: 눈만 원본에서 다시 계산, 가는 선, 안광.
- v22.10 (12/17 기본): 눈동자 영역 채우기, 실제 밝은 점만 안광.

옵션 (`ros2_ws/config/options.json`, 관리자 앱에서 고침, 처리는 `hmi/portrait.py`):
- `portrait_thin` — 붓보다 가는 선도 그릴지.
- `portrait_outline` — 맨 바깥선을 한 번에 두껍게 그릴지.
- `portrait_min_mm`·`portrait_speed`·`portrait_limit_s` — 가장 가는 획, 그림 획 속도, 한 장 목표 시간.

손으로 돌리기: `python3 xdog_portrait.py 사진 ... --out <새 폴더> [--scope face|…]` (v22.5~v22.8 파일은 `--scope` 없이 `사진 ... --out <새 폴더>`만). v22.9·v22.10·`xdog_default`는 명령줄 입구가 없고 사이트에서만 쓴다.

**정밀 모드 실험** (`fidelity.py`, 기본 모드는 유지)

- **원본 선화**(`lineart`)는 밝은 배경에 검은 선이 있는 PNG에 맞췄다. 전체 캔버스를 비율대로 넣고 먹 영역의 중심선을 따라간다. 넓은 면은 안쪽으로 여러 번 채운다. 흰 틈을 가로질러 획을 합치지 않는다. 검은 면이 45%를 넘거나 지나치게 복잡하면 거절한다. 두 사람을 함께 그리려면 두 얼굴이 들어간 선화를 쓴다.
- **인물 정밀**(`detail`, 기본 `ink`에서 사용)은 한 사람용이다. v22.10 얼굴 그림에서 눈·눈썹·코·입의 일부를 얼굴 인식 좌표와 그 주변 명암을 따라 다시 그린다. 머리카락이나 안경으로 가려진 부분이 잘못 그려질 수 있다. 촬영 전에는 기존 얼굴 미리보기가 뜬다.
- 두 모드의 확인 화면은 재표본화·시작 경사·현재 붓펜 측정표를 반영한다. `portrait_thin`이 켜져도 측정표보다 가는 요청 폭을 그대로 보여주지 않는다. 실제 종이의 번짐·붓 마모는 반영하지 않는다. 설정한 시간 목표를 넘으면 획을 임의로 생략하지 않고 변환을 거절한다.

저장소 루트에서 아래처럼 로봇 없이 비교할 수 있다. 출력은 새 폴더에만 쓴다. 그림도 개인 정보이므로 결과 폴더는 공유하지 않는다.

```bash
python3 portrait/compare_ink.py 사진.jpg portrait/captures/face01 --scope detail
python3 portrait/compare_ink.py 선화.png portrait/captures/art01 --scope lineart
```

`comparison.png`는 사진 모드에서 기존 얼굴·인물 정밀 순서, 선화 모드에서 원본·캐릭터 그림·원본 선화 순서다. 기존 변환이 실패하면 비교 그림을 생략한다. `planned.png`는 로봇 계획 기준 예상 먹, `requested.png`는 요청한 획이다. 선화의 `overlay.png`는 일치 검정, 누락 빨강, 초과 파랑이다. `report.json`의 `iou`는 밝기 128 미만을 원본 먹으로 보고 종이 위치까지 비교한다. `bbox_iou`는 두 먹 영역의 외접 사각형을 각각 긴 변 기준으로 맞추고 중앙에 놓은 뒤 비교한다. 두 값 모두 사람의 닮은 정도를 측정하지 않는다.

**사진이나 선화 한 장을 종이 여백 안에 최대한 크게 배치하기** (아래는 명령줄 사용법. 웹에서는 「인물 사진 · 최대」·「선화 · 최대」 단추)

```bash
python3 portrait/fit_art.py "/경로/선화.png" --compare-pen
python3 portrait/fit_art.py "/경로/사진.jpg" --photo --compare-pen
```

- 저장소 루트에서 실행한다. 기본 입력은 흰 배경의 선화다. 확장자 없는 이미지도 읽는다.
- 일반 사진은 `--photo`를 붙인다. `group_photo.py`가 한 화면에서 최대 6명의 얼굴을 찾고 배경을 제외한다. 눈·코·입은 별도로 경로를 만들어 합친다. `lineart.png`는 경로 배치 전 그림이며 `report.json`의 `faces`는 검출 수다. 가림이나 어두운 옷 경계에 따라 선이 빠질 수 있다.
- 웹 화면의 정사각형 칸과 글자 자리는 사용하지 않는다. 현재 보정된 종이 방향을 유지하고 획이 차지하는 영역을 기준으로 0°와 시계 방향 90° 중 더 크게 들어가는 쪽을 고른다. 획 폭, 진입·이탈 끝점, 예상 먹을 포함해 여백을 검사한다.
- `portrait/captures/paper_날짜_시각/` 또는 `--out 새폴더`에 종이 방향 `paper.png`, 감상 방향 `upright.png`, 현재 붓펜용 `job.json`, 예상 시간과 여백 `report.json`이 생긴다. 원본 폴더에도 감상 방향으로 `파일명_예상.png`를 저장한다. 이미 있으면 `파일명_예상_2.png`부터 번호를 붙인다. 기본값은 미리보기만 만든다. `--compare-pen`은 다른 붓펜의 보정값이 있을 때 예상도만 추가한다. 실제 붓펜 설정은 바꾸지 않는다.

- **실제 그리기**는 로봇 연결 후 설정과 일치하는 보정된 붓펜을 쥔 상태에서 `python3 portrait/fit_art.py "/경로/선화.png" --draw`로 실행한다. 변환과 여백 검사 후 바로 이번 작업을 실행한다. 자동 집기·반납은 하지 않는다. `--compare-pen`과 함께 쓸 수 없다.

## 돕는 모듈
| 파일 | 하는 일 |
|---|---|
| `vectorize.py` | 선 마스크 → 획(세선화·추적·끝점 잇기·단순화·순서)과 통계. `RobotModel`, `Stroke`, `stats` |
| `photoline.py` | 사진 → 선화 획(흐름 DoG + Lab 경계). v22가 흐름·매끈하게 하는 함수를 가져다 씀 |
| `lineart.py` | XDoG 선 응답·정리. `informative` 백엔드(torch + 가중치)는 선택 경로이고 위 사슬은 쓰지 않음, 시험 안 함 |
| `hairflow.py` | 머릿결 방향을 재고 고른 간격의 긴 획을 긋기 |
| `headwear.py` | 머리띠·토끼 귀처럼 머리 위 장식 찾기(GrabCut) |
| `fidelity.py` | 정밀 모드(선택): 완성된 선화·한 사람 초상화용 경로 |
| `fit_art.py` | 흰 바탕 검은 그림을 보정된 종이에 맞춤. `--draw`일 때만 로봇 실행 |
| `group_photo.py` | 단체 사진 → 선화 (오프라인) |
| `compare_ink.py` | 요청 경로와 오프라인 계획 비교 (로봇 명령 안 함) |

## 인쇄물처럼 — `print_ink.py` (12/17 시안, 로봇 제약 없음)
- 윤곽선 대신 **사진의 명암을 가는 획과 점으로 쌓는다.** 머리카락·옷은 결을 따라가는 획(`print_ink.c`, 처음 실행할 때 gcc로 빌드), 살의 옅은 음영은 점, 속눈썹·눈썹 털은 사진에 보이는 것만 한 올씩.
- `python3 print_ink.py 사진.jpg --out captures/이름 [--crop x0,y0,x1,y1] [--mask 사람.png] [--erase "x,y …"] [--denoise 9]` → `print.png`(예상), `compare.png`(사진과 나란히), `strokes.json`(세로 98×160 mm 획, 그리는 순서).
- 사진은 얼굴 폭이 400 px 이상이면 좋다. 속눈썹은 사진에 찍혀 있어야 나온다.
- **실기 전.** 가장 가는 획 0.12 mm, 점 0.15 mm로 계산한 그림이다. 지금 붓펜 측정표의 가장 가는 선은 약 0.52 mm라 그대로 그리면 뭉친다. 더 가는 붓펜과 새 측정표가 필요하다. 한 장에 획·점 6천~1만 개로 약 3시간(어림)이다. 웹(hmi)에는 아직 연결 안 함.

## 시험
```bash
cd portrait && python3 -m pytest -q tests
```
`test_print_ink.py`는 조건이 안 맞으면 일부를 건너뛴다. 나머지 시험이 모델 없이 도는지는 확인 필요.

## 개인정보
- 얼굴 사진은 개인정보다. `captures/`, `photos/`, `models/`는 저장소에 올리지 않는다(.gitignore).
- 원본을 남기거나 그림을 전시·게시하면 동의(초상권 포함)를 받는다. 라이선스는 [LICENSES.md](LICENSES.md).
