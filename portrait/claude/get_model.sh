#!/usr/bin/env bash
# 붓펜 초상화(brush 모드)에 필요한 모델과 실행기를 받는다. 저장소에는 안 올린다(176 MB, .gitignore).
#   모델: U²-Net portrait (github.com/xuebinqin/U-2-Net, Apache-2.0)의 LiteRT 변환본
#   실행기: ai-edge-litert. 그냥 pip install 하면 numpy 2가 같이 깔려 ROS·OpenCV가 깨지므로 vendor/에 따로 둔다.
set -euo pipefail
cd "$(dirname "$0")"
SHA=83d7f0d698682eee2380cf09643560aabeacf30c0bd8083dc07ce47071afdc7d
F=models/u2net_portrait.tflite
[ -f "$F" ] || curl -fL -o "$F" https://huggingface.co/litert-community/U2Net-Portrait-Sketch-LiteRT/resolve/main/portrait.tflite
echo "$SHA  $F" | sha256sum -c
[ -d vendor/ai_edge_litert ] || python3 -m pip install --no-deps --target vendor "ai-edge-litert==2.4.1"
echo 준비됨
