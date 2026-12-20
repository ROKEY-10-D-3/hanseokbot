# 제3자 구성 요소 고지 — 한석봇(HANSEOKBOT)

이 저장소가 **실제로 쓰는** 외부 자료·라이브러리만 적습니다(2026-12-19, import·설치 스크립트·데이터 출처로 확인).
법률 자문이 아니며, 전시·상업화 전에는 각 원문을 다시 확인합니다. "확인 필요"는 원문을 직접 확인하지 못한 항목입니다.
이 저장소 자체의 라이선스(LICENSE)는 팀이 정하지 않았습니다.

## 저장소에 들어 있는 것 (파일·파생 데이터)
| 구성 요소 | 라이선스 | 저장소 안 위치 | 쓰는 곳 |
|---|---|---|---|
| 조선궁서체 (조선일보사) | 무료·상업 사용, 수정 없이 무료 재배포 가능 (대가 요구·수정 판매 금지) | `glyph_data/data/chosun_gs/chosun.ttf` (원본 그대로), 조건: [LICENSE.md](glyph_data/data/chosun_gs/LICENSE.md) | 획 데이터 생성·채점(`glyph_data/`), HMI 미리보기 글꼴(`hmi/fonts/ChosunGs.TTF`로 복사, 복사본은 커밋 안 함). 폰트에서 뽑은 경로 데이터의 공개·상업 사용 가능 여부는 확인 필요 |
| Tegaki (gkurt/tegaki) | MIT (Copyright 2026 Gokhan Kurt, 원본 저장소 LICENSE) | 코드는 없음. 생성 결과 `glyph_data/outputs/*/glyphData*.json`(채택안 포함)이 Tegaki 출력에서 나옴 | `glyph_data/scripts/run_tegaki.sh`가 저장소 옆에 받은 Tegaki를 실행(커밋 고정은 [glyph_data/README.md](glyph_data/README.md) 설치 절) |
| hangul-writer (mirodn/hangul-writer, Hanzi Writer 기반) | MIT, 사본: [hangul-writer.LICENSE](glyph_data/data/references/hangul-writer.LICENSE) | `glyph_data/data/references/hangul-writer-650.strokes.json`, 채택 레퍼런스 `hanseokbot-best-ext.strokes.json`에 더한 글자, `glyph_data/outputs/ext_v2/hw_772.strokes.json` | 표준 획순 대조·레퍼런스 보충(`glyph_data/`) |
| qrcode-generator 1.4.4 (Kazuhiko Arase) | MIT, 사본: [qrcode.LICENSE.txt](hmi/static/vendor/qrcode.LICENSE.txt) | `hmi/static/vendor/qrcode.js` | 붓 초상화 휴대폰 업로드 QR(`hmi/static/js/screens/portrait.js`) |
| doosan-robot2 (`dsr_controller2`) | Apache-2.0 (패키지 `package.xml` 표기) | `ros2_ws/driver_patch/control_authority.patch` — 원본 소스 일부가 패치 문맥으로 들어 있음 | 선택: 제어권 가져오기·넘기기(`scripts/build_driver_patch.sh`) |

## 저장소 밖에서 받아 쓰는 것 (설치·실행 때)
| 구성 요소 | 라이선스 | 받는 곳 | 쓰는 곳 |
|---|---|---|---|
| FrequencyWords (hermitdave, OpenSubtitles 2018 한국어 단어 빈도) | CC BY-SA 4.0 ([ext_v2 결과](glyph_data/outputs/ext_v2/RESULTS.md) 기재, 원문 확인 필요) | `glyph_data/outputs/ext_v2/tools/coverage.py`가 내려받음, 단어 목록 자체는 저장소에 없음 | 추가 100자 고르기(`glyph_data/outputs/ext_v2/chars.txt`) |
| MediaPipe 모델 `face_landmarker.task`, `selfie_multiclass_256x256.tflite` | Apache-2.0 (모델 카드, [portrait/LICENSES.md](portrait/LICENSES.md)) | `hmi/tools/setup_portrait.sh` → `portrait/models/` (커밋 안 함) | 붓 초상화 얼굴 위치·사람 분할 |
| mediapipe 1.4.0 (파이썬) | Apache-2.0 (패키지 메타데이터) | 같은 스크립트(pip `--no-deps`) | 위 모델 실행 |
| OpenCV 4.6 (`python3-opencv`, `cv2.ximgproc`) | Apache-2.0 AND BSD-3-Clause (Ubuntu 패키지 표기) | apt | 붓 초상화 영상 처리, `glyph_data` 형상 맞춤 |
| Argos Translate 영→한 모델 `translate-en_ko-1_1` | 확인 필요 | `hmi/tools/setup_translate.sh` → `hmi/models/` (커밋 안 함) | 원하는 글자·초상화 글 영→한 번역(`hmi/translator.py`) |
| CTranslate2, SentencePiece | 확인 필요 (설치 PC에서 메타데이터 미확인) | 같은 스크립트(pip) | 위 번역 모델 실행 |
| Google Fonts: Noto Sans KR, Ma Shan Zheng, Nanum Myeongjo | SIL OFL 1.1로 알려짐, 확인 필요 | 실행 중 fonts.googleapis.com에서 불러옴(`hmi/static/index.html`) | 관람객 화면 안내 글·첫 화면 한자·대체 붓글씨 글꼴 |

## 파이썬·시스템 패키지 (import만, 저장소에 사본 없음)
라이선스는 개발 PC에 설치된 패키지 메타데이터 기준입니다(12/19 확인, 버전은 [docs/SETUP.md](docs/SETUP.md) 표와 같음).

| 패키지 | 라이선스 | 쓰는 곳 |
|---|---|---|
| PyQt5 5.15 (`python3-pyqt5`) | GPL-3 (Ubuntu 패키지 표기) | PyQt 관리자 앱 `hmi/admin_qt/`. 관리자 앱을 배포할 때 GPL 조건 확인 필요 |
| fastapi · uvicorn · websockets | MIT · BSD-3-Clause · BSD | 웹 서버·로봇 게이트웨이 `hmi/server.py` |
| pymodbus 3.6.9 | BSD-3-Clause | 그리퍼(OnRobot RG2) 드라이버 |
| numpy · scipy · Pillow · matplotlib · fonttools · PyYAML | BSD · BSD · HPND · PSF 계열 · MIT · MIT | 계산·그림·폰트 읽기·설정 |
| pycairo | LGPL-2.1 또는 MPL-1.1 | `glyph_data` 획 그리기 |
| qrcode (파이썬, 선택) | BSD | 있으면 서버가 QR SVG를 만듦(`hmi/portrait_api.py`), 없으면 위 qrcode.js |

ROS 2 Jazzy, 두산 드라이버(doosan-robot2, `DSR_ROBOT2`), OnRobot 드라이버는 각 워크스페이스에 따로 설치하는 실행 환경입니다(저장소에 사본 없음).
