#!/usr/bin/env bash
# 두산 드라이버에 제어권 기능(상태 알림·가져오기·펜던트에 넘기기)을 더한다. PC마다 한 번.
#   원본(WS_DSR)은 고치지 않는다: dsr_controller2만 별도 폴더(DRIVER_WS)에 복사해 패치하고 빌드한다.
#   run_hanseokbot.sh가 이 폴더가 있으면 원본 위에 겹쳐 쓴다. 되돌리기: DRIVER_WS 폴더를 지운다.
set -eo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WS_DSR="${WS_DSR:-$HOME/ws_cobot_pjt/ws_dsr}"
DRIVER_WS="${DRIVER_WS:-$HOME/ws_cobot_pjt/hanseok_driver_ws}"
SRC="$WS_DSR/src/doosan-robot2/dsr_controller2"
[ -d "$SRC" ] || { echo "드라이버 소스가 없음: $SRC (WS_DSR=...로 지정)"; exit 1; }
set +u
# shellcheck disable=SC1090,SC1091
source "${ROS_SETUP:-/opt/ros/jazzy/setup.bash}"; source "$WS_DSR/install/setup.bash"
mkdir -p "$DRIVER_WS/src"
rm -rf "$DRIVER_WS/src/dsr_controller2"
cp -r "$SRC" "$DRIVER_WS/src/"
patch -d "$DRIVER_WS/src" -p1 --no-backup-if-mismatch < "$ROOT/ros2_ws/driver_patch/control_authority.patch"
cd "$DRIVER_WS"
colcon build --packages-select dsr_controller2 --allow-overriding dsr_controller2 --cmake-args -DCMAKE_BUILD_TYPE=Release
echo "완료: $DRIVER_WS (드라이버를 껐다 켜면 적용됨)"
