"""robot_io.py — 실제 로봇 동작 (fsm_core.RobotIO 구현) + 감시 일꾼. hanseokbot_node --ros-args -p robot:=real

FSM_DESIGN 7절 3단계. 새 동작을 만들지 않고 기존 스크립트의 함수를 그대로 부른다.
  연결·TCP·홈·이동   dsr_robot.Robot (write_text.py와 같은 연결)
  집기·꽂기·들기     pen_station.plan / place_insert (Station.from_robot으로 같은 DSR 노드를 씀)
  경로 계산          write_text의 center_places · plan_text · resample · start_slope · stroke_path (CLI 기본값과 같게)
  그리퍼             Robot.gripper (DO1·DO2)

FSM_DESIGN 6절·인계 문서 4절 위험을 여기서 고친다.
  - 획 폴링(amovesx + check_motion)이 정지·보호정지를 '동작 끝'과 구분 못 함 → 폴링 중 check()(정지·일시정지·감시 깃발)를 보고,
    획이 끝나면 get_robot_state가 보호정지·비상정지인지 확인해서 E4/E16.
  - D.stop이 래퍼에 없어 멈춤 요청이 안 갔음 → motion/move_stop 서비스를 직접 부름 (화면 정지 버튼과 같은 서비스).
  - move_pause / move_resume도 래퍼에 없음 → 서비스를 직접 부름.
  - gripper.width_now가 부를 때마다 구독을 새로 만듦 → 감시 일꾼이 구독 하나를 계속 두고 마지막 값을 씀.

[확인 필요: 실기·가상 모드] 이 파일의 모든 로봇 호출. 특히
  - 서비스 이름 (hmi_topics.SRV_*: /dsr01/dsr_controller2/motion/…), MovePause·MoveResume 타입 이름
  - get_robot_state 값: 5 SAFE_STOP, 6 EMERGENCY_STOP (FSM_DESIGN E4) / 3 SAFE_OFF·9·10은 추정
  - /onrobot_joint_states가 DO 방식 그리퍼에서도 나오는지 (FSM_DESIGN 3절 "먼저 확인할 것" 1)
  - 펜 없음 판정 폭 no_pen_gap_mm, 낙하 판정 drop_mm (기준값은 나중, FSM_DESIGN 결정)
  - 힘 판정(꽂기)은 가상 모드에서 확인 불가


2026-12-18 리팩토링: 내용을 세 파일로 나눔 (단일 책임). 이 파일은 예전 `import robot_io` 사용처를 위한 묶음이다.
  path_planner.py   경로 계산 (Writer, load_setup, load_opts)
  real_io.py        실제 로봇 동작 (RealIO)
  robot_watch.py    감시 일꾼 (Watcher)
새 코드는 위 모듈을 직접 import할 것. 값을 갈아 끼우는 시험은 그 이름을 쓰는 모듈에 할 것.
"""
from path_planner import CONFIG, HERE, ROOT, SpeedPath, Writer, bend_radius, load_opts, load_setup  # noqa: F401
from real_io import STATE_STOPPED, RealIO, _fault, _off_segment, _place_fault  # noqa: F401
from robot_watch import Watcher  # noqa: F401
import fsm_core as F  # noqa: F401,E402  (예전 robot_io.F를 쓰던 곳)
