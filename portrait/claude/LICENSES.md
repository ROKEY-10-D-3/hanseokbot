# portrait/claude 사용 부품 라이선스

2026-12-15 각 모델 카드·라이선스 원문에서 확인. 법률 자문이 아니며, 전시·상업화 전에 원문을 다시 확인한다.

## 상업 모드(`brushpen.py --commercial`)에 들어가는 것
| 부품 | 용도 | 라이선스 | 상업 | 출처 |
|---|---|---|---|---|
| MediaPipe Face Landmarker, Selfie Segmenter, Selfie Multiclass | 얼굴 위치, 배경 제거, 부위 분할 | Apache-2.0 | 가능. 모델 카드상 감시·신원 식별 용도는 범위 밖 | huggingface.co/litert-community/MediaPipe-FaceLandmarker 외 (원본 Google 모델 카드 PDF는 미확인) |
| Stable Diffusion v1.5 | 저장용 고화질, 학습 데이터 생성 | CreativeML OpenRAIL-M | 가능 + 사용 제한 조항 | huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5, 원문 huggingface.co/spaces/CompVis/stable-diffusion-license |
| ControlNet v1.1 lineart (lllyasviel) | 저장용 고화질 | CreativeML OpenRAIL-M (모델 카드 표기) | 가능 + 사용 제한 조항 | huggingface.co/lllyasviel/control_v11p_sd15_lineart |
| LCM-LoRA sdv1-5 | 저장용 고속화 | openrail++ | **확인 필요** (원문 미확인) | huggingface.co/latent-consistency/lcm-lora-sdv1-5 |
| 우리 증류 모델 `models/own_brush` | 라이브 | **SD1.5의 파생 모델** (아래) | 가능 + 의무 승계 | — |
| XDoG, 후처리, 엔진 | 라이브 | 이 저장소 코드 | 가능 | — |

상업 모드는 QMUPD·Informative Drawings 가중치를 불러오지 않는다(엔진에 빈 선화 함수를 넣음, 코드로 확인).

## 붓펜 초상화(`portrait_ink.py`)에 들어가는 것 (2026-12-16 확인)
| 부품 | 용도 | 라이선스 | 상업 | 출처 |
|---|---|---|---|---|
| U²-Net portrait (LiteRT 변환본) | 사진 → 먹 그림 | Apache-2.0 (원 저장소 LICENSE 원문, 변환본은 모델 카드 표기) | **확인 필요**: 학습 자료 APDrawing 데이터셋의 이용 조건을 찾지 못함 | github.com/xuebinqin/U-2-Net, huggingface.co/litert-community/U2Net-Portrait-Sketch-LiteRT |
| ai-edge-litert | 모델 실행기 | Apache-2.0으로 알려짐, 확인 필요 | 확인 필요 | pypi.org/project/ai-edge-litert |

## 우리 모델이 지켜야 할 것 (OpenRAIL-M)
라이선스는 "모델 출력으로 만든 합성 데이터로 다른 모델을 학습"(증류)을 **파생 모델**로 정의한다. 배포·서비스할 때:
1. 사용 제한 조항(Attachment A)을 이용 조건에 포함하고 사용자에게 알린다.
2. 라이선스 사본을 함께 준다.
3. 수정·파생했다는 사실을 표시하고 기존 고지를 유지한다.

Attachment A 요지: 위법 이용, 미성년자 착취·위해, 타인을 해칠 허위 정보, 개인을 해칠 수 있는 개인정보 생성, 명예훼손·괴롭힘,
권리에 불리한 완전 자동 결정, 차별, 취약 집단 착취, 의료 조언, 사법·치안·출입국 용도 금지.
SD1.5 모델 카드는 "연구 목적"과 "안전 장치 없이 제품에 쓰지 말 것"을 권고한다(라이선스 조항은 아님). 현재 안전 필터는 꺼져 있다.
생성물에 대해 라이선스 제공자는 권리를 주장하지 않는다(생성물 책임은 사용자).

## 상업 모드 밖 (연구·데모 전용)
| 부품 | 쓰는 곳 | 상태 |
|---|---|---|
| QMUPD 가중치 | `brushpen.py`(기본), `qmupd.py` | 저장소에 라이선스 없음 → 상업·전시 불가, 연구용 |
| Informative Drawings 가중치 | `studio.py`, `live.py`, `engine.py` 기본 선화 | 코드 MIT, 가중치 조건 명시 없음 (확인 필요) |
| ControlNet LineartAnnotator `sk_model.pth` | `diffusion/render_hq.py` | Informative Drawings 계열로 추정, 확인 필요 |
| SD-Turbo | `realtime/stylizer.py` | 비상업 라이선스로 알려짐, 확인 필요 |

## 관람객 사진
- 얼굴 사진은 개인정보(개인정보보호법). 기본 저장은 그림만, 카메라 원본은 `--keep-camera`일 때만.
- 원본을 남기거나 그림을 전시·게시하면 동의(초상권 포함)를 받는다.
- `captures/`, `photos/`는 저장소에 올리지 않는다(.gitignore).
