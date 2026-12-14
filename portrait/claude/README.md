# portrait/claude — 웹캠 실시간 붓펜 인물화

## 상업 모드 (권장) — `brushpen.py --commercial`
```
.venv\Scripts\python brushpen.py --commercial      # 기본 카메라 1
```
- 라이브: 우리 증류 모델(`models/own_brush/netG.pth`, 없으면 XDoG) + 구조선 + 굵기 3단계 + 코 밑·옷 무늬 정리. 약 85 ms/프레임.
- `space` 저장: SD1.5 + ControlNet lineart + LCM로 다시 그려 1024px. 화면 위 `HQ ready`일 때. 그림만 저장(원본은 `--keep-camera`).
- 무엇을 왜 학습하는지: [docs/BRUSHPEN_MODEL.md](docs/BRUSHPEN_MODEL.md) · 라이선스: [LICENSES.md](LICENSES.md)


## 연구용 붓펜 선화 (QMUPD, 상업·전시 불가) — `brushpen.py`
```
.venv\Scripts\python brushpen.py          # 기본 카메라 1
```
키: `1` 굵은 붓 `2` 선 위주(기본) `3` 먹 면 많이 · `[` `]` 화풍 섞기 · `space` 1024px 저장 · `q` 종료

- 인물 선화 전용 모델 QMUPD(Yi 외, TPAMI 2022, [arXiv 2202.03678](https://arxiv.org/abs/2202.03678)) 사전학습 가중치 사용.
  `models/qmupd/200_net_G_A.pth` (공식 저장소 README의 Google Drive). 저장소에 라이선스 표기 없음 — 확인 필요.
- 얼굴 크롭·배경 제거·조명 보정은 engine.py, 선화는 qmupd.py. 512에서 그리고(학습 해상도) 저장은 1024로 키움.
- 속도: 프레임당 약 62 ms(저장 사진 반복 입력, RTX 5060).


## 고품질 버전 (로봇 제약 없음) — `studio.py`
```
.venv\Scripts\python studio.py          # 기본 카메라 1
```
키: `1` 펜선 `2` 만화 `3` 연필 `4` 혼합(기본) · `w` 담채 · `c` 과장 정도 · `b` 배경 제거 · `space` 1024px 저장 · `q` 종료

- 얼굴 추적 → 배경 제거 → 캐리커처 변형(머리·눈·입 키우고 몸 줄이기) → 신경망 선화 Informative Drawings(GPU) → 종이 질감 마감.
- 속도(RTX 5060, 512px): 펜선 42 ms, 혼합 55 ms/프레임 — 사진 반복 입력으로 잰 값.
- 준비: `python -m venv .venv` → torch(cu128)·opencv-contrib-python·mediapipe 설치 → 가중치 `models/informative/<style>/netG_A_latest.pth`
  (공식 저장소 README의 model.zip; 코드 MIT, 가중치 사용 조건 확인 필요).

---

## 로봇용 버전 (획 추출) — `live.py`

화면의 그림 = 로봇이 그릴 획(굵기 포함)을 그대로 그린 것. 미리보기와 결과물이 어긋나지 않게 한다.

## 실행
```
cd portrait/claude
python live.py            # 웹캠 (기본 카메라 1, --cam 0 으로 다른 카메라)
python snap.py 사진.jpg --out outputs/<실행명>   # 사진으로 모드 비교 + stats.csv
python -m pytest -q tests
```
모델(처음 한 번, `models/`에): MediaPipe `face_landmarker.task`, `selfie_segmenter.tflite` (Google 공개 배포본).

키: `1` 선 마스크 `2` 선화 획 `3` 혼합(기본) `4` 랜드마크만 · `[` `]` 선 양 · `-` `=` 굵기/단순화 · `b` 배경 제거 · `space` 저장(captures/) · `q` 종료

## 방식
- 얼굴 추적(FaceLandmarker) → 얼굴 중심 크롭(평활) → 배경 흰색(셀피 분할) → XDoG 선 응답을 프레임 평균(깜빡임 감소) → 세선화·획 추적·끝점 잇기 → 최근접 순서.
- 혼합: 눈·눈썹·입·눈동자·턱선·콧망울은 랜드마크 벡터, 머리·옷·실루엣은 선화.
- 통계의 예상 시간은 추정(그리기 6 mm/s, 이동 50 mm/s, 펜 오르내림 3 s/획 — 뒤 둘은 실측 필요).
- `informative` 백엔드(lineart.py)는 torch·가중치가 필요하고 아직 시험하지 않았다.
