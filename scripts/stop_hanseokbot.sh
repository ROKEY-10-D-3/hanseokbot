#!/usr/bin/env bash
# 한석봇 끄기: 로봇 노드 → 실행(launch) → 두산 드라이버 순서로 끄고, 남은 드라이버가 없는지 확인한다.
# 보통은 실행한 터미널에서 Ctrl+C 한 번이면 된다. 창을 닫아 버렸거나 '이미 켜져 있습니다'가 나올 때 쓴다.
set -eo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../ros2_ws/tools"
exec python3 driver_guard.py --clean
