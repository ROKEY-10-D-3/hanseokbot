"""한석봇 ROS 2 패키지. 코드 본체(ros2_ws/tools)를 찾아 import 경로에 넣는다."""
import os
import sys
from pathlib import Path


def tools_dir() -> Path:
    """ros2_ws/tools 위치. HANSEOKBOT_ROOT(저장소 루트)가 있으면 그것, 없으면 이 파일의 원본 위치에서 찾는다.

    colcon build --symlink-install 이면 이 파일은 원본(ros2_ws/src/hanseokbot/hanseokbot/)을 가리킨다.
    symlink 없이 설치했으면 HANSEOKBOT_ROOT를 줘야 한다 (설정 파일 ros2_ws/config/도 원본 자리에서 읽기 때문).
    """
    root = os.environ.get('HANSEOKBOT_ROOT')
    if root:
        d = Path(root) / 'ros2_ws' / 'tools'
    else:
        d = Path(__file__).resolve().parents[3] / 'tools'     # src/hanseokbot/hanseokbot/ → ros2_ws/tools
    if not (d / 'fsm_core.py').exists():
        raise SystemExit(f'한석봇 도구 폴더를 못 찾음: {d}\n'
                         'colcon build --symlink-install 로 빌드하거나 HANSEOKBOT_ROOT=<저장소 루트> 를 주세요.')
    return d


def use_tools() -> Path:
    d = tools_dir()
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))
    return d
