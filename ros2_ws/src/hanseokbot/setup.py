"""한석봇 ROS 2 패키지 (ament_python).

코드 본체는 아직 ros2_ws/tools/ 에 있다 (팀 문서의 `python3 ros2_ws/tools/...` 명령을 그대로 쓰기 위해).
이 패키지는 그 코드를 `ros2 run` / `ros2 launch` 로 부를 수 있게 하는 입구다.
빌드: cd ros2_ws && colcon build --symlink-install   (symlink 설치라야 설정 파일·도구 경로를 원본에서 찾는다)
"""
from glob import glob

from setuptools import setup

PACKAGE = 'hanseokbot'

setup(
    name=PACKAGE,
    version='0.1.0',
    packages=[PACKAGE],
    data_files=[
        ('share/ament_index/resource_index/packages', [f'resource/{PACKAGE}']),
        (f'share/{PACKAGE}', ['package.xml']),
        (f'share/{PACKAGE}/launch', glob('launch/*.launch.py')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='ROKEY-10-D-3',
    description='한석봇 로봇 노드',
    license='TODO',
    entry_points={
        'console_scripts': [
            'hanseokbot_node = hanseokbot.entry:node',
            'calibrate = hanseokbot.entry:calibrate',
            'write_text = hanseokbot.entry:write_text',
            'pen_station = hanseokbot.entry:pen_station',
            'gripper = hanseokbot.entry:gripper',
        ],
    },
)
