#!/usr/bin/env bash
# setup_portrait.sh — 붓 초상화 준비 (인터넷 되는 곳에서 PC마다 한 번)
#
#   bash hmi/tools/setup_portrait.sh          (어느 폴더에서 실행해도 저장소 기준으로 설치)
#   bash hmi/tools/setup_portrait.sh --check  (설치하지 않고 상태만 봄)
#
# 왜 따로인가: mediapipe는 Ubuntu apt에 없고, pip로 그냥 깔면 numpy가 2.x로 올라가
# Ubuntu 기본 numpy 1.26.4로 만든 ROS 2 Jazzy·PyQt5가 깨진다(12/15 실기 PC, 루트 README).
# 그래서 requirements.txt에 넣지 않고 여기서 --no-deps + 고정 버전으로만 넣는다.
#   1) opencv: Ubuntu 기본(cv2.ximgproc 있음)을 그대로 씀. 없으면 멈추고 방법을 알려 줌
#   2) mediapipe와 꼭 필요한 의존성만 (--no-deps)
#   3) 모델 3개 → portrait/claude/models/ (저장소에 없음, .gitignore)
#   4) numpy 버전이 그대로인지, ROS·PyQt를 여전히 불러오는지 검사
# 되돌리기: python3 -m pip uninstall --break-system-packages mediapipe absl-py flatbuffers sounddevice
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
MODELS="$ROOT/portrait/claude/models"
PIP_PKGS=("mediapipe==1.4.0" "absl-py==2.5.1" "flatbuffers==25.12.19" "sounddevice==0.5.6")
URL_FACE="https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task"
URL_SEG="https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_segmenter/float16/latest/selfie_segmenter.tflite"
# 머리카락·귀·안경·옷 구분(16 MB). 없어도 초상화는 되지만 머리카락 없이 윤곽만 그려짐
URL_PARTS="https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/latest/selfie_multiclass_256x256.tflite"
CHECK_ONLY=0
[ "${1:-}" = "--check" ] && CHECK_ONLY=1

NUMPY_BEFORE="$(python3 -c 'import numpy; print(numpy.__version__)' 2>/dev/null || echo 없음)"
echo "numpy 지금: $NUMPY_BEFORE"

echo "[1/4] opencv (cv2.ximgproc)"
if python3 -c "import cv2; cv2.ximgproc" 2>/dev/null; then
  echo "  있음: $(python3 -c 'import cv2; print(cv2.__version__)')"
else
  echo "  ✗ cv2.ximgproc 없음. Ubuntu 기본 opencv가 없거나 contrib 모듈이 빠짐."
  echo "    sudo apt install python3-opencv  (Ubuntu 24.04 기본 4.6.0에 ximgproc 있음) 뒤 다시 실행"
  exit 1
fi

echo "[2/4] mediapipe"
if python3 -c "import mediapipe" 2>/dev/null; then
  echo "  있음: $(python3 -c 'import mediapipe; print(mediapipe.__version__)')"
elif [ $CHECK_ONLY = 1 ]; then
  echo "  ✗ 없음"
else
  # --no-deps: numpy·opencv를 건드리지 않게. Ubuntu 24.04는 시스템 pip가 막혀 있어(PEP 668) 사용자 폴더에
  python3 -m pip install --user --break-system-packages --no-deps "${PIP_PKGS[@]}"
fi

echo "[3/4] 모델 → $MODELS"
mkdir -p "$MODELS"
for url in "$URL_FACE" "$URL_SEG" "$URL_PARTS"; do
  f="$MODELS/$(basename "$url")"
  if [ -s "$f" ]; then
    echo "  이미 있음: $(basename "$f") ($(du -h "$f" | cut -f1))"
  elif [ $CHECK_ONLY = 1 ]; then
    echo "  ✗ 없음: $(basename "$f")"
  else
    curl -fL --retry 3 -o "$f.part" "$url" && mv "$f.part" "$f"
    echo "  받음: $(basename "$f") ($(du -h "$f" | cut -f1))"
  fi
done

echo "[4/4] 검사"
NUMPY_AFTER="$(python3 -c 'import numpy; print(numpy.__version__)')"
if [ "$NUMPY_AFTER" != "$NUMPY_BEFORE" ]; then
  echo "  ✗ numpy가 바뀜: $NUMPY_BEFORE → $NUMPY_AFTER (ROS·PyQt가 깨질 수 있음). 위 '되돌리기' 참고"
  exit 1
fi
echo "  numpy 그대로: $NUMPY_AFTER"
if [ -f /opt/ros/jazzy/setup.bash ]; then
  # shellcheck disable=SC1091
  if (set +u; source /opt/ros/jazzy/setup.bash; python3 -c "import rclpy, PyQt5.QtWidgets") 2>/dev/null; then
    echo "  ROS(rclpy)·PyQt5 불러오기: 됨"
  else
    echo "  ✗ ROS(rclpy) 또는 PyQt5를 불러오지 못함. 위 '되돌리기' 참고"
    exit 1
  fi
fi
cd "$ROOT/hmi"
if python3 -c "import portrait, sys; ok, why = portrait.available(); print('  초상화 준비:', '됨' if ok else '안 됨 — ' + why); sys.exit(0 if ok else 1)"; then
  echo "완료. 웹 서버(server.py)를 다시 켜야 화면에 반영됩니다 (준비 검사는 서버가 켜질 때 한 번)."
else
  exit 1
fi
