#!/usr/bin/env bash
# 한석봇 전체 실행 입구 (인계 문서 7-3). launch 안에서는 source를 못 하므로 여기서 환경을 맞춘 뒤 launch를 부른다.
#   scripts/run_hanseokbot.sh                           (기본 mode:=real 실제 로봇. 붓펜을 쥐고 있으면 켜자마자 들고 홈으로 움직임)
#   scripts/run_hanseokbot.sh mode:=fake domain:=99     (로봇 없이 연습)
#                                                       (real은 전체 화면 브라우저 기본으로 켬, 끄려면 kiosk:=false)
# 바꿀 수 있는 경로: ROS_SETUP (기본 /opt/ros/jazzy/setup.bash), WS_DSR (기본 ~/ws_cobot_pjt/ws_dsr)
set -eo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
ROS_SETUP="${ROS_SETUP:-/opt/ros/jazzy/setup.bash}"
WS_DSR="${WS_DSR:-$HOME/ws_cobot_pjt/ws_dsr}"

if [ ! -f "$ROS_SETUP" ]; then echo "ROS 2 환경을 찾을 수 없음: $ROS_SETUP (ROS_SETUP=...로 지정)"; exit 1; fi
# shellcheck disable=SC1090
set +u; source "$ROS_SETUP"
MODE=real        # bringup_all.launch.py mode 기본값과 같게 (12/16 fake → real)
for a in "$@"; do case "$a" in mode:=*) MODE="${a#mode:=}";; esac; done
if [ -f "$WS_DSR/install/setup.bash" ]; then
  # shellcheck disable=SC1091
  source "$WS_DSR/install/setup.bash"
fi
# 한석봇 메시지 패키지 (서비스 /hanseokbot/admin, Action /hanseokbot/write_job, 12/18). 빌드 안 했으면 토픽만으로 돈다
HB_INSTALL="$(cd "$(dirname "$0")/.." && pwd)/ros2_ws/install/setup.bash"
if [ -f "$HB_INSTALL" ]; then
  # shellcheck disable=SC1090
  source "$HB_INSTALL"
else
  echo "알림: ros2_ws를 colcon build 하지 않음 → 관리자 서비스·Action 없이 토픽만 (cd ros2_ws && colcon build --symlink-install)"
fi
# 로봇 노드·PyQt 관리자 앱이 dsr_msgs2를 알아야 정지 서비스를 부른다 (12/18 전 rosbridge 때 No module named 'dsr_msgs2' 사고, INTEGRATION §2-1)
if ! python3 -c "import dsr_msgs2" 2>/dev/null; then
  if [ "$MODE" = "fake" ]; then
    echo "경고: ws_dsr를 찾을 수 없음 ($WS_DSR) → mode fake는 계속하지만 화면 정지 버튼은 실패함"
  else
    echo "ws_dsr를 찾을 수 없음: $WS_DSR/install/setup.bash (WS_DSR=...로 지정). 두산 드라이버·정지 서비스에 필요"; exit 1
  fi
fi
if [ "$MODE" = "real" ]; then
  echo "⚠ 실제 로봇 모드: 붓펜을 쥐고 있으면 켜자마자 로봇이 들고 홈으로 움직입니다. 비상정지 버튼 옆에 있으세요. (연습: mode:=fake domain:=99)"
fi
exec ros2 launch "$ROOT/ros2_ws/launch/bringup_all.launch.py" "$@"
