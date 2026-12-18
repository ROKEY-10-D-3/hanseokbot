"""실행: cd hmi && python3 -m admin_qt [--sim] [--stop-service 이름] [--full]

  보통은 직접 켜지 않는다: 웹에서 관리자 비밀번호를 넣으면 server.py가 --managed로 켜고, 끝낼 때 SIGTERM으로 끈다.

  (터미널에서 먼저) source /opt/ros/jazzy/setup.bash && source ~/ws_dsr/install/setup.bash (두산 드라이버 워크스페이스)
                    export ROS_DOMAIN_ID=70
  --sim            ROS 없이 화면만 (앱 안의 가짜 로봇)
  --stop-service   정지 서비스 이름 (기본 config.STOP_SERVICE). 드라이버 이름공간이 다르면
  --full           전체 화면
  --managed        server.py가 켠 것 (SIGTERM을 받으면 바로 닫음. 창 제목에 표시)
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
    ap.add_argument("--full", action="store_true", help="전체 화면 (--managed이면 늘 전체 화면)")
    ap.add_argument("--managed", action="store_true", help="server.py가 켜고 끔")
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
            if args.managed:   # 서버가 켠 경우: 기록에 남기고 끝냄 → 웹 화면이 알림으로 보여 줌
                print(f"rclpy를 불러오지 못함: {e}. 서버를 ROS·ws_dsr를 source한 터미널에서 띄우세요 "
                      "(ROS 없이 화면만: server.py --admin-qt sim)", file=sys.stderr, flush=True)
                return 2
            QMessageBox.critical(None, "ROS 2를 찾지 못함",
                                 f"rclpy를 불러오지 못했습니다: {e}\n\n"
                                 "source /opt/ros/jazzy/setup.bash 를 한 터미널에서 실행하세요.\n"
                                 "ROS 없이 화면만 보려면 --sim")
            return 1

    from .app import AdminWindow
    win = AdminWindow(link, sim=args.sim)
    if args.managed:
        win.setWindowTitle(win.windowTitle() + "  (닫으면 관람객 첫 화면으로)")
    # 화면보다 크게 뜨지 않게 (노트북 1366×768 등): 사용 가능한 화면 크기 안으로
    scr = app.primaryScreen().availableGeometry() if app.primaryScreen() else None
    w, h = (1360, 860) if scr is None else (min(1360, scr.width() - 20), min(860, scr.height() - 40))
    win.resize(w, h)
    win.showFullScreen() if args.full or args.managed else win.show()   # 웹에서 켜면 전체 화면 (12/17 사용자). 닫기는 왼쪽 아래 "나가기"

    # Ctrl+C로 끌 수 있게: Qt 루프가 도는 동안에도 파이썬이 시그널을 처리하도록 주기적으로 깨운다
    signal.signal(signal.SIGINT, lambda *_: win.close())
    # server.py가 관리자 끝내기에 보내는 신호. 창을 닫고 아래 finally에서 rclpy를 정리한다
    signal.signal(signal.SIGTERM, lambda *_: (win.close(), app.quit()))
    wake = QTimer(interval=200, timeout=lambda: None)
    wake.start()
    try:
        return app.exec_()
    finally:
        link.shutdown()


if __name__ == "__main__":
    sys.exit(main())
