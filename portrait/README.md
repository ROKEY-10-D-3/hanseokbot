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
선은 모두 사진에서 딴다(XDoG 먹 + 결을 따르는 머리카락). 얼굴 인식은 자리를 찾는 데만 쓴다.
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

손으로 돌리기: `python3 xdog_portrait.py 사진 ... --out <새 폴더> [--scope face|…]` (v22.5~v22.8 파일도 같은 형식). v22.9·v22.10·`xdog_default`는 명령줄 입구가 없고 사이트에서만 쓴다.

## 돕는 모듈
| 파일 | 하는 일 |
|---|---|
| `vectorize.py` | 선 마스크 → 획(세선화·추적·끝점 잇기·단순화·순서)과 통계. `RobotModel`, `Stroke`, `stats` |
| `photoline.py` | 사진 → 선화 획(흐름 DoG + Lab 경계). v22가 흐름·매끈하게 하는 함수를 가져다 씀 |
| `lineart.py` | XDoG 선 응답·정리. `informative` 백엔드(torch + 가중치)는 선택 경로이고 위 사슬은 쓰지 않음, 시험 안 함 |
| `hairflow.py` | 머릿결 방향을 재고 고른 간격의 긴 획을 긋기 |
| `headwear.py` | 머리띠·토끼 귀처럼 머리 위 장식 찾기(GrabCut) |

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
