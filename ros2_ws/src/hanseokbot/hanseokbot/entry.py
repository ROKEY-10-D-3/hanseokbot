"""`ros2 run hanseokbot <이름>` 입구. 각 도구의 main을 그대로 부른다 (인자도 그대로)."""
import importlib
import sys

from . import use_tools


def _run(module: str, with_argv: bool = False):
    use_tools()
    m = importlib.import_module(module)
    return m.main(sys.argv) if with_argv else m.main()


def node():
    return _run('hanseokbot_node', with_argv=True)


def calibrate():
    return _run('calibrate')


def write_text():
    return _run('write_text_tilt')


def pen_station():
    return _run('pen_station')


def gripper():
    return _run('gripper')
