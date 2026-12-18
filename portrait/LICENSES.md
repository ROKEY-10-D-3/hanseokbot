# portrait 사용 부품 라이선스

2026-12-15 모델 카드·라이선스 원문에서 확인한 내용을 12/18 정리 후 남은 부품만 추렸다. 법률 자문이 아니며, 전시·상업화 전에 원문을 다시 확인한다.

## 웹 선화(`xdog_*`)와 `print_ink.py`에 들어가는 것
| 부품 | 용도 | 라이선스 | 상업 | 출처 |
|---|---|---|---|---|
| MediaPipe Face Landmarker (`face_landmarker.task`) | 얼굴 자리 | Apache-2.0 | 가능. 모델 카드상 감시·신원 식별 용도는 범위 밖 | huggingface.co/litert-community/MediaPipe-FaceLandmarker 외 (원본 Google 모델 카드 PDF는 미확인) |
| MediaPipe Selfie Multiclass (`selfie_multiclass_256x256.tflite`) | 사람·머리카락·옷 분할 | Apache-2.0 | 가능 (위와 같은 조건) | storage.googleapis.com/mediapipe-models (원본 모델 카드 미확인) |
| mediapipe (파이썬 패키지) | 위 모델 실행 | Apache-2.0으로 알려짐, 확인 필요 | 확인 필요 | pypi.org/project/mediapipe |
| OpenCV (`cv2`, `ximgproc` 포함) | 영상 처리 | Apache-2.0(4.5 이후)으로 알려짐, 확인 필요 | 확인 필요 | opencv.org/license |
| NumPy·SciPy·Pillow | 계산·저장 | BSD 계열 / HPND로 알려짐, 확인 필요 | 확인 필요 | 각 패키지 저장소 |
| XDoG, 획 변환, `print_ink.c` 등 | 선화·획 | 이 저장소 코드 | 가능 | — |

신경망 선화 모델(가중치)은 쓰지 않는다.

## 선택 경로 (기본 사슬은 안 씀)
| 부품 | 쓰는 곳 | 상태 |
|---|---|---|
| Informative Drawings 가중치 + torch | `lineart.py`의 `informative` 백엔드(지정할 때만 torch를 불러옴) | 코드 MIT, 가중치 조건 명시 없음(확인 필요). 저장소에 없고 시험 안 함 |

## 관람객 사진
- 얼굴 사진은 개인정보(개인정보보호법). 원본을 남기거나 그림을 전시·게시하면 동의(초상권 포함)를 받는다.
- `captures/`, `photos/`는 저장소에 올리지 않는다(.gitignore).
