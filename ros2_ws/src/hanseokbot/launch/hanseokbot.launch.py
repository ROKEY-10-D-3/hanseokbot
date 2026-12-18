"""`ros2 launch hanseokbot hanseokbot.launch.py mode:=fake` — 저장소의 bringup_all.launch.py를 그대로 포함한다.

인자는 bringup_all.launch.py와 같다 (mode, domain, host, kiosk ...).
"""
from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource

from hanseokbot import tools_dir


def generate_launch_description():
    src = tools_dir().parent / 'launch' / 'bringup_all.launch.py'
    return LaunchDescription([IncludeLaunchDescription(PythonLaunchDescriptionSource(str(src)))])
