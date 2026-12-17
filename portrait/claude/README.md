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

## 붓펜 초상화 — `portrait_ink.py` (12/16, `draw_photo.py` 기본 모드 `brush`)
실시간이 아니라 사진 한 장의 결과물에 맞춤(12/16 사용자 결정).
- 준비(한 번): `bash get_model.sh` — 모델 176 MB는 `models/`, 실행기는 `vendor/`(둘 다 저장소에 안 올림). 그냥 `pip install ai-edge-litert` 하면 numpy 2가 같이 깔릴 수 있어 쓰지 않는다.
- 사진: `python3 draw_photo.py 사진 --out outputs/<새 실행명> [--fill 1|2|3] [--eye 1~5]`. 머리 1 테두리만 · 2 결이 보이게(기본) · 3 촘촘히.
- 이미 그려진 선화(생성 AI 그림 등, 흰 바탕): 위 명령에 `--mode art`. 회색 음영은 붓펜으로 못 그리므로 선 위주 그림이 좋다.
- 방식: U²-Net portrait(사람이 그린 펜 초상화로 학습)가 사진을 선화로 → 선의 세기와 흐름 → 가장 또렷한 곳부터 흐름을 따라 긴 획을 하나씩. 그은 선 옆을 비우는 폭으로 명암을 냄. 머리는 사진의 머릿결 방향, 옷은 테두리만, 눈동자만 얼굴 랜드마크.
- 참고: U²-Net(github.com/xuebinqin/U-2-Net), APDrawingGAN(CVPR 2019), Coherent Line Drawing(NPAR 2007), evenly-spaced streamlines(Jobard & Lefer 1997), AiSketcher(arXiv 2005.05526). 라이선스는 `LICENSES.md`.
- 한계: 안경 반사가 심하면 눈가에 잔선, 붙어 앉은 뒷사람 어깨는 남음, 작은 장식은 뭉개짐. 시간은 추정, 종이·실기 확인 전. 웹(hmi)에는 아직 연결 안 함.

## 사진 윤곽 선화 — `photoline.py` (12/16, `live.py` 모드 `ink`·`lineart`)
```
python3 live.py                                       # 웹캠. 얼굴이 없으면 화면 가운데를 그림. [ ] 자세함 1~3, m 방식 바꾸기
python3 draw_photo.py 사진.jpg --out outputs/<실행명>   # 사진 파일 (물건·풍경도 됨)
```
- 사진의 어두운 선과 색 경계를 흐름을 따라 이어 따고, 또렷하고 긴 획부터 정해진 길이까지만 그린다. 신경망은 쓰지 않음.
- `ink`: 뼈대(턱·머리 윤곽·귀·안경·코·콧대)는 부위 획을 가늘게, 눈꺼풀은 사진선(XDoG) 굵기 그대로, 입은 `lineart` 선, 빠진 곳은 서로 채움. 얼굴이 없으면 사진선만.
- 눈 크기 `1`~`5`(기본 3).
- `lineart`: 얼굴이 있으면 눈·눈썹만 랜드마크 획(`parts.py`), 나머지는 사진선. 웹(hmi)에는 쓰지 않는다.
- **웹이 쓰는 선화(12/17):** `xdog_v22_10.py` → `xdog_v22_9.py` → `xdog_default.py`(v22.8) → `xdog_v22_8`~`5.py` → `xdog_portrait.py`(v22) 순서로 앞 버전 위에 덧붙인 구조라 모두 필요하다. 설명은 [hmi/README](../../hmi/README.md) 「붓 초상화」.

## 인쇄물처럼 — `print_ink.py` (12/17 시안, 로봇 제약 없음)

- 윤곽선 대신 **사진의 명암을 가는 획과 점으로 쌓는다.** 머리카락·옷은 결을 따라가는 획(`print_ink.c`, 처음 실행할 때 gcc로 빌드), 살의 옅은 음영은 점, 속눈썹·눈썹 털은 사진에 보이는 것만 한 올씩.
- `python3 print_ink.py 사진.jpg --out captures/이름 [--crop x0,y0,x1,y1] [--mask 사람.png] [--erase "x,y …"] [--denoise 9]` → `print.png`(예상), `compare.png`(사진과 나란히), `strokes.json`(세로 98×160 mm 획, 그리는 순서).
- 사진은 얼굴 폭이 400 px 이상이면 좋다. 속눈썹은 사진에 찍혀 있어야 나온다.
- **실기 전.** 가장 가는 획 0.12 mm, 점 0.15 mm로 계산한 그림이다. 지금 붓펜 측정표의 가장 가는 선은 약 0.52 mm라 그대로 그리면 뭉친다. 더 가는 붓펜과 새 측정표가 필요하다. 한 장에 획·점 6천~1만 개로 약 3시간(어림)이다.

## 로봇용 버전 (획 추출) — `live.py`

화면의 그림 = 로봇이 그릴 획(굵기 포함)을 그대로 그린 것. 미리보기와 결과물이 어긋나지 않게 한다.

## 실행

**한석봇 사진 윤곽선 변환** (오프라인, 로봇 연결 없음)

```bash
cd portrait/claude
python3 face_lines.py 사진.jpg --width-mm 68 --pen-mm 0.25 --detail 2 --out captures/edges01
```

사진 전체의 Lab 색 경계를 따라 선을 추적한다. 밝은 바탕에 모인 어두운 무늬는 명암과 색에 따라 짧은 빗금, 중심선, 내부 채움 획으로 표현한다.
`job.json`의 `portrait.parts`에서 외곽선은 edge, 명암 획은 tone이다. 인물 크기와 조명에 따라 그림자도 강조될 수 있다. 얼굴 검출이나 모델 파일 없이 동작한다.
OpenCV contrib, NumPy, PyGObject, Cairo, librsvg가 필요하다. 새 출력 폴더를 지정한다.
`--detail`은 1(간결)부터 3(세밀)까지다. 0.25 mm는 미리보기용 가정값이다.
`face.svg`와 `job.json`은 같은 획을 사용한다. `render.png`는 실제 SVG 렌더링, `compare.png`는 원본과 렌더링 비교다.
JSON은 A5 가로 중앙 배치이며 좌상단 기준 오른쪽·아래가 양의 방향이다. portrait.strokes의 각 점은 [x, y, 선폭] mm다.
획 사이에 펜을 든다. fits_margin_25mm가 false이면 해당 배치는 여백을 벗어난다.
비교판은 `python3 review_face.py 원본.webp 목표.png 검증.jpg captures/review01`로 생성한다.
결과에 원본 사진과 실행 경로가 포함되므로 공개 저장소에 올리지 않는다.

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
