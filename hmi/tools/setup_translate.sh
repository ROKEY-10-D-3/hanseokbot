#!/usr/bin/env bash
# setup_translate.sh — 영→한 오프라인 번역 준비 (인터넷 되는 곳에서 한 번만)
#
#   cd hmi && bash tools/setup_translate.sh
#
# 1) 라이브러리: ctranslate2, sentencepiece (CPU용, 합쳐서 약 30 MB)
# 2) 모델: Argos Translate 영→한 (translate-en_ko-1_1, 약 100 MB) → hmi/models/translate-en_ko-1_1/
# 이후로는 인터넷이 없어도 번역된다. 모델 파일을 USB로 옮길 때는
#   bash tools/setup_translate.sh /경로/translate-en_ko-1_1.argosmodel
set -euo pipefail
cd "$(dirname "$0")/.."

URL="https://argos-net.com/v1/translate-en_ko-1_1.argosmodel"
PKG="models/translate-en_ko-1_1.argosmodel"
mkdir -p models

echo "[1/3] 라이브러리 설치 (ctranslate2, sentencepiece)"
if python3 -c "import ctranslate2, sentencepiece" 2>/dev/null; then
  echo "  이미 있음"
else
  # Ubuntu 24.04는 시스템 pip가 막혀 있어(PEP 668) --user --break-system-packages 로 사용자 폴더에 설치
  python3 -m pip install --user --break-system-packages "ctranslate2>=4,<5" "sentencepiece>=0.2,<0.3" \
    || python3 -m pip install --user "ctranslate2>=4,<5" "sentencepiece>=0.2,<0.3"
fi

echo "[2/3] 모델 파일"
if [ $# -ge 1 ]; then
  cp "$1" "$PKG"
elif [ ! -s "$PKG" ]; then
  curl -fL --retry 3 -o "$PKG.part" "$URL" && mv "$PKG.part" "$PKG"
else
  echo "  이미 받음: $PKG"
fi

echo "[3/3] 압축 풀기"
python3 - "$PKG" <<'EOF'
import sys, zipfile
from pathlib import Path
z = zipfile.ZipFile(sys.argv[1])
for n in z.namelist():                      # 경로 탈출 방지
    if n.startswith("/") or ".." in Path(n).parts:
        sys.exit(f"이상한 경로: {n}")
z.extractall("models")
print("  풀림:", sorted({n.split('/')[0] for n in z.namelist()}))
EOF

python3 translator.py "I love you, Tom." "Tom=톰"
echo "완료. 서버를 다시 켜면 '원하는 글자'에서 영어 입력이 번역됩니다."
