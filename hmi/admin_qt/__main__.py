"""실행: cd hmi && python3 -m admin_qt [--sim] [--stop-service 이름] [--full]

  (터미널에서 먼저) source /opt/ros/jazzy/setup.bash && source ~/ws_dsr/install/setup.bash (두산 드라이버 워크스페이스)
                    export ROS_DOMAIN_ID=70
  --sim            ROS 없이 화면만 (앱 안의 가짜 로봇)
  --stop-service   정지 서비스 이름 (기본 config.STOP_SERVICE). 드라이버 이름공간이 다르면
  --full           전체 화면
"""
import argparse
import signal
import sys

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QApplication, QMessageBox

from . import config


def main(argv=None):
    ap = argparse.ArgumentParser(prog="admin_qt", description="한석봇 관리자 로봇 조작 (PyQt5 + rclpy)")
    ap.add_argument("--sim", action="store_true", help="ROS 없이 화면만 (앱 안의 가짜 로봇)")
    ap.add_argument("--sim-speed", type=float, default=1.0, help="시뮬레이션 동작 속도 배수")
    ap.add_argument("--stop-service", default=config.STOP_SERVICE)
    ap.add_argument("--full", action="store_true", help="전체 화면")
    args, qt_args = ap.parse_known_args(argv)

    app = QApplication([sys.argv[0]] + qt_args)
    if args.sim:
        from .links import SimLink
        link = SimLink(speed=args.sim_speed)
    else:
        try:
            from .links import RosLink
            link = RosLink(stop_service=args.stop_service)
        except ImportError as e:
            QMessageBox.critical(None, "ROS 2를 찾지 못함",
                                 f"rclpy를 불러오지 못했습니다: {e}\n\n"
                                 "source /opt/ros/jazzy/setup.bash 를 한 터미널에서 실행하세요.\n"
                                 "ROS 없이 화면만 보려면 --sim")
            return 1

    from .app import AdminWindow
    win = AdminWindow(link, sim=args.sim)
    win.resize(1360, 860)
    win.showFullScreen() if args.full else win.show()

    # Ctrl+C로 끌 수 있게: Qt 루프가 도는 동안에도 파이썬이 시그널을 처리하도록 주기적으로 깨운다
    signal.signal(signal.SIGINT, lambda *_: win.close())
    wake = QTimer(interval=200, timeout=lambda: None)
    wake.start()
    try:
        return app.exec_()
    finally:
        link.shutdown()


if __name__ == "__main__":
    sys.exit(main())
