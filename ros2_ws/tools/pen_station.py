"""Pick the brush pen out of its holder (cap stays in the holder) / put it back gently with compliance control.

  python3 ros2_ws/tools/pen_station.py pick --plan    # print the moves only, robot does not move
  python3 ros2_ws/tools/pen_station.py pick           # home → above holder → straight down → grip → pull up (uncap) → home
  python3 ros2_ws/tools/pen_station.py place          # home → above holder → down to place_start → compliant press → open → up → home

Reference pose: workspace.json poses.pen_holder = the pose holding the capped pen in the holder
(teach once: pendant A B C = 0 180 0, x y by jog, then `calibrate.py pose pen_holder`; TCP BrushPen).
End effector stays at robot.yaml orientation (0 180 0) for every move. Settings: robot.yaml pen_station.

pick : open → travel (movejx) to grip + approach → movel down to grip (pick_speed) → close → gap check
       (gap < grip_min_mm: nothing held → back up, stop) → movel up lift_mm (cap stays) → up to approach → home
place: travel to grip + approach → movel down to grip + place_start_mm → press_down (compliance, z soft,
       force place_force_n) until grip z + seat_tol_mm → open → release compliance → movel up → home.
       Not seated (stall / force / lateral / timeout) → keep holding, release compliance, go up, stop with the reason.
Not verified on the robot or in the emulator yet.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import workspace_lib as W  # noqa: E402

CONFIG = HERE.parent / 'config'


def grip_xyz(ws):
    p = (ws.get('poses') or {}).get('pen_holder')
    if not p:
        raise SystemExit('workspace.json에 poses.pen_holder 없음: calibrate.py pose pen_holder 먼저')
    return [float(v) for v in p['posx'][:3]]


def plan(step, g, ps):
    """→ list of (action, args, note). Pure (no robot): used for --plan and tests."""
    x, y, z = g
    up = lambda d: (x, y, z + d)                                   # noqa: E731
    if step == 'pick':
        return [('home', (), '홈'),
                ('gripper', ('open',), '그리퍼 열기'),
                ('travel', up(ps['approach_mm']), f"거치대 위 {ps['approach_mm']:g} mm (movejx)"),
                ('slow', up(0), '수직으로 내려가 잡는 자세 (movel, pick_speed)'),
                ('gripper', ('close',), '그리퍼 닫기'),
                ('check_grip', (), f"고무 사이 폭 ≥ {ps['grip_min_mm']:g} mm 확인 (파지 실패 검사)"),
                ('slow', up(ps['lift_mm']), f"{ps['lift_mm']:g} mm 들어 올림 — 뚜껑은 거치대에 남음"),
                ('line', up(ps['approach_mm']), '대기 높이로'),
                ('home', (), '홈')]
    if step == 'place':
        return [('home', (), '홈'),
                ('travel', up(ps['approach_mm']), f"거치대 위 {ps['approach_mm']:g} mm (movejx)"),
                ('line', up(ps['place_start_mm']), f"뚜껑 위 {ps['place_start_mm']:g} mm까지 위치 제어 (movel)"),
                ('press', (z,), f"순응·힘 제어로 살살 꽂기: {ps['place_force_n']:g} N, z ≤ {z + ps['seat_tol_mm']:.1f}이면 완료"),
                ('gripper', ('open',), '그리퍼 열기 (펜은 거치대에)'),
                ('release', (), '순응 제어 해제'),
                ('line', up(ps['approach_mm']), '대기 높이로'),
                ('home', (), '홈')]
    raise ValueError(step)


def run(r, steps, g, ps, pad_mm):
    x, y, z = g
    v, a = ps['pick_speed']
    for act, args, note in steps:
        print(f'- {note}')
        if act == 'home':
            r.home()
        elif act == 'gripper':
            r.gripper(args[0])
        elif act == 'travel':
            r.travel(*args)
        elif act == 'line':
            r.line(*args)
        elif act == 'slow':
            r.line(*args, vel=v, acc=a)
        elif act == 'check_grip':
            gap = r.grip_gap(pad_mm)
            if gap is None:
                print('  경고: 그리퍼 폭을 못 읽음 (/onrobot_joint_states) → 눈으로 확인')
            elif gap < ps['grip_min_mm']:
                r.gripper('open')
                r.line(x, y, z + ps['approach_mm'])
                raise SystemExit(f'파지 실패: 닫은 폭 {gap:.1f} mm < {ps["grip_min_mm"]:g} mm (붓펜이 거치대에 없거나 위치가 어긋남)')
            else:
                print(f'  폭 {gap:.1f} mm: 잡음')
        elif act == 'press':
            try:
                ok, info = r.press_down(args[0], ps)
            except BaseException:
                r.release_compliance()
                raise
            print(f"  {info['reason']}: z {info['z']:.2f} (목표 {args[0]:.2f}), 최대 힘 {info['peak_n']:.1f} N")
            if not ok:
                r.release_compliance()                  # pen still held
                r.line(x, y, z + ps['approach_mm'])
                raise SystemExit(f"꽂기 실패({info['reason']}): 붓펜을 쥔 채 위로 물러남. "
                                 f"목표보다 {info['z'] - args[0]:.1f} mm 위에서 멈춤 → 펜 밀림·뚜껑 위치 확인")
        elif act == 'release':
            r.release_compliance()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=['pick', 'place'])
    ap.add_argument('--plan', action='store_true', help='로봇을 움직이지 않고 순서·좌표만 출력')
    a = ap.parse_args()
    cfg = yaml.safe_load((CONFIG / 'robot.yaml').read_text())
    ws = W.load(CONFIG / 'workspace.json')
    g, ps = grip_xyz(ws), cfg['pen_station']
    steps = plan(a.step, g, ps)
    print(f"{a.step}: 잡는 자세 ({g[0]:.1f}, {g[1]:.1f}, {g[2]:.1f}), 자세 A B C = {cfg['robot']['orientation']}")
    if a.plan:
        for act, args, note in steps:
            where = f" → ({args[0]:.1f}, {args[1]:.1f}, {args[2]:.1f})" if len(args) == 3 else ''
            print(f'- {note}{where}')
        return
    from dsr_robot import Robot
    r = Robot(cfg['robot'], 'hanseokbot_pen_station', tcps=cfg.get('tcps'))
    try:
        run(r, steps, g, ps, (cfg.get('gripper') or {}).get('pad_mm', 0.0))
        print('완료')
    finally:
        r.close()                                       # no auto-home here: after a failure, look first


if __name__ == '__main__':
    main()
