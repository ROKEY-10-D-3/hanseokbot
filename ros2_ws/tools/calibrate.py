"""Work-area calibration → ros2_ws/config/workspace.json (previous versions kept in config/history/).

xy once, heights by the robot: hold the gripper vertically over the TL margin point (workspace.margin_mm, now 25 mm,
right of and below the paper's top-left corner), lower it to 5-10 mm above the paper, press Enter. With the paper size the
robot computes the other margin corners + the centre, travels there and finds the surface with force/compliance
control. The five points are saved in workspace.json (`workspace.points`) for other scripts.

  show                         현재 값, 측정 시각, 다시 잴 조건
  pen --length L               붓펜 길이 기록: 그리퍼 손끝(TCP) → 붓 끝 mm (로봇 불필요, 붓펜 교체 때)
  pen --touch [--at BR]        붓펜을 쥔 채 로봇이 조금씩 내려감 → 붓 끝이 닿는 순간 q → 길이 계산·저장
  anchor [X Y Z A B C]         기준점 TL 자세를 한 번 저장 (인자 없으면 현재 로봇 자세)
  workspace                    저장된 기준점으로 5점 높이 자동 측정 (기준점 없으면 손으로 잡기)
      --heights N              저장된 xy 그대로 높이만 다시: N=1(가운데, 기울기 유지) / 3 / 4 / 5
      --anchor X Y Z A B C     손으로 잡는 대신 기준점 TL 자세 직접 입력 (티치펜던트 값, Z는 시작 높이)
      --plan                   로봇 없이 찍을 점만 출력
      --ask                    확인마다 Enter 대기 (기본은 연속 진행)
  check                        기준점 5곳을 평면 위 2 mm에 띄워 지나감 → 간격이 고른지 눈으로 확인
  pen_check                    붓펜 교체 점검 (12/18, 관리자 창 버튼, 안 쥐었으면 집고 시작, 끝나면 꽂음):
                               1줄 = 지금 0점 ±1 mm 사다리 → 먹이 처음 묻은 줄을 왼쪽부터 N(오른쪽부터 −N),
                               안 묻음 none·처음부터 묻음 all → 한 줄 더,
                               2줄 = 측정표상 2 mm 굵기 가로선 → 잰 굵기 입력 → 0점을 조금 고쳐 저장 (새 종이 한 장)
  zero                         (안 쥐었으면 집고 시작, 끝나면 꽂음): 평면 위(zero.start_mm)부터 누름 한계까지 zero.step_mm 간격으로 짧은 선을
                               묻지 않고 쭉 긋기 (q = 지금 줄 마치고 멈춤) → 먹이 처음 묻은 offset 입력
      --range A B / --step S / --col N / --set V   구간·간격 바꾸기 / N번째 칸부터 이어 긋기 / 읽은 값만 저장
  pose NAME                    로봇을 그 자세로 옮겨 놓고 Enter → 자세 저장 (pen_holder, paper_pick, handover)
  pose NAME X Y Z A B C        펜던트 값을 직접 넣어 저장 (A B C는 0 180 0으로 바뀜). 펜던트 TCP가 robot.tcp(GripperDA_v1)여야 함.
                               로봇에서 읽는 쪽을 권장

One TCP for everything: robot.yaml robot.tcp (gripper fingertips, GripperDA_v1). Heights are measured with the fingertips
at a fixed width (probe_grip_width_mm) before the pen is picked up; the pen tip is `pen.length_mm` (vertical grip)
or `pen.tilt.length_mm` (tilted grip, the default) below the fingertips (the pen always hangs straight down), and the error in that length plus the pen's grip position are absorbed by `zero`.
Run after `sod` and a bringup (`sodvir` first, then `sodreal`):  python3 ros2_ws/tools/calibrate.py workspace
"""
from __future__ import annotations

import argparse
import subprocess
import math
import sys
import time
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import workspace_lib as W  # noqa: E402

CONFIG = HERE.parent / 'config'
FRAME_KEYS = ('origin', 'x_axis', 'rotation_deg', 'size_mm', 'top_left_xy', 'right_axis', 'down_axis',
              'anchor_xy', 'margin_mm')


def connect(cfg, ori=None):
    """ori: hand orientation while moving (pen / zero with the tilted grip use the grip's A B C, 2026-12-15)."""
    from dsr_robot import Robot
    rc = cfg['robot'] if ori is None else {**cfg['robot'], 'orientation': ori}
    return Robot(rc, 'hanseokbot_calibrate', tcps=cfg.get('tcps'))


def grip_of(cfg, a):
    """Grip used while holding the pen (pen --touch, zero): tilted by default (robot.yaml tilt_grip), --vertical old."""
    try:
        return W.grip(cfg, getattr(a, 'vertical', False), getattr(a, 'tilt', None), getattr(a, 'grip_z', None))
    except ValueError as e:
        raise SystemExit(str(e))


# ---------- 매핑 전 그리퍼 확인 (E18, 2026-12-15) ----------
# 매핑(workspace 높이 측정·check)은 붓펜 없이 그리퍼를 완전히 닫은 손끝으로 종이를 찍는다. 붓펜을 쥔 채 시작하면
# 손끝 아래 붓펜(약 37~90 mm)이 종이를 찌른다. 그래서 시작 전에 그리퍼 폭으로 상태를 보고:
#   붓펜을 쥠 → pen_station.py place로 거치대에 꽂은 뒤 → 닫고 시작 / 열림 → 닫고 시작 / 빈 채 닫힘 → 바로 시작.
#   붓펜 범위(gripper.pen_gap_mm)도 빈 닫힘·열림도 아닌 폭 → 다른 물체로 보고 멈춤 (붓펜이 아닌 걸 거치대에 꽂지 않음).
#   폭을 못 읽으면(OnRobot 드라이버 없음) 붓펜 상태 기록(pen_state.py)을 보고, 기록이 쥐고 있음이면 꽂고, 그 밖엔 사람에게 물음.


def grip_state(gap, cfg):
    """Gap between the pads [mm] → 'closed_empty' | 'holding' (a pen: gripper.pen_gap_mm) | 'other' | 'open' |
    'unknown' (gap None). closed_empty_max_mm / open_min_mm / pen_gap_mm from robot.yaml gripper
    (empty close 2.7, open 51.4~52.1, tilted pen 9.3~9.4 mm, 12/12·12/15)."""
    if gap is None:
        return 'unknown'
    g = cfg.get('gripper') or {}
    lo, hi = g.get('pen_gap_mm', (6.5, 13.0))
    if gap <= g.get('closed_empty_max_mm', 4.0):
        return 'closed_empty'
    if gap >= g.get('open_min_mm', 40.0):
        return 'open'
    return 'holding' if lo <= gap <= hi else 'other'


def read_gap(cfg):
    """Current gap between the pads [mm] via gripper.width_now (own process: its own rclpy), or None."""
    code = ("import sys, time, rclpy; sys.path.insert(0, %r); import gripper as G; rclpy.init(); "
            "n = rclpy.create_node('hanseokbot_grip_check'); time.sleep(2.0); w = G.width_now(n); "
            "print('GAP', 'None' if w is None else w); n.destroy_node(); rclpy.shutdown()") % str(HERE)
    try:
        out = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in out.splitlines():
        if line.startswith('GAP '):
            v = line.split()[1]
            return None if v == 'None' else float(v) - 2 * (cfg.get('gripper') or {}).get('pad_mm', 0.0)
    return None


def run_tool(args):
    """Run another tool script (pen_station.py, gripper.py) in its own process → return code (output shown)."""
    return subprocess.run([sys.executable, str(HERE / args[0])] + list(args[1:]), preexec_fn=_die_with_parent).returncode


def _die_with_parent():
    """자식(pen_station·gripper)도 부모(calibrate)가 죽으면 같이 끝나게 — 관리자 창 '정지'가 calibrate만 죽여도
    집기·꽂기가 혼자 로봇을 움직이지 않게 (12/18 검토). Linux prctl(PR_SET_PDEATHSIG)"""
    try:
        import ctypes
        import signal
        ctypes.CDLL('libc.so.6', use_errno=True).prctl(1, signal.SIGKILL)
    except (OSError, AttributeError):
        pass


def ensure_holding_pen(cfg, a, read=read_gap, run=run_tool, record=None):
    """0점·붓펜 점검 전 (12/18): 붓펜을 쥐고 있지 않으면 거치대에서 집는다 (pen_station.py pick, 같은 잡기).
    → True면 여기서 집은 것 (끝나면 다시 꽂아 로봇 노드가 아는 '거치대'와 맞춘다), False면 처음부터 쥐고 있었음.
    폭을 못 읽으면 붓펜 상태 기록(pen_state.py)으로. 붓펜이 아닌 폭이면 멈춤."""
    import pen_state as PST
    record = record or PST.load
    vert = ['--vertical'] if getattr(a, 'vertical', False) else []
    st = grip_state(read(cfg), cfg)
    if st == 'other':
        raise SystemExit('그리퍼 폭이 붓펜도 빈 손도 아님 → 시작하지 않음 (눈으로 보고 정리: gripper.py open/close)')
    if st == 'unknown':
        rec = record()
        print(f"그리퍼 폭을 읽지 못함 → 붓펜 상태 기록: {rec['state']} ({rec.get('time') or '-'} {rec.get('by') or ''})".rstrip())
        if rec['state'] == 'held':
            return False
        if rec['state'] != 'empty':
            raise SystemExit("붓펜이 어디 있는지 모름 → 관리자 창 '펜 들기'(거치대에 있을 때) 뒤 다시")
    elif st == 'holding':
        print('그리퍼가 붓펜을 쥐고 있음 → 그대로 시작')
        return False
    print('붓펜을 쥐고 있지 않음 → 거치대에서 집습니다: pen_station.py pick' + (' --vertical' if vert else ''))
    if run(['pen_station.py', 'pick'] + vert) != 0:
        raise SystemExit('붓펜 집기 실패 → 시작하지 않음 (거치대·붓펜을 보고 관리자 창 홈 이동)')
    if grip_state(read(cfg), cfg) in ('open', 'closed_empty', 'other'):
        raise SystemExit('집은 뒤에도 그리퍼에 붓펜이 없음 → 시작하지 않음')
    return True


def put_back_pen(a, picked, run=run_tool):
    """ensure_holding_pen이 집었으면 다시 꽂는다 (처음 상태로)"""
    if not picked:
        return
    vert = ['--vertical'] if getattr(a, 'vertical', False) else []
    print('여기서 집은 붓펜을 다시 꽂습니다: pen_station.py place')
    if run(['pen_station.py', 'place'] + vert) != 0:
        print("⚠ 꽂기 실패 → 붓펜을 쥔 채일 수 있음. 관리자 창에서 '펜 꽂기' 또는 손으로 꽂은 뒤 홈 이동")


def ensure_empty_gripper(cfg, a, read=read_gap, run=run_tool, ask_fn=input, record=None, save=None):
    """Before mapping: make sure the gripper holds nothing and is closed. Holding the pen → place it first (same grip
    as picked: --vertical passed on) → close → start. Open → close. Something else → stop. Width unreadable → the pen
    state record (pen_state.py) decides: held → place; otherwise the person checks. Ends by recording 'empty'.
    → final state ('closed_empty' or 'unknown' when the width never could be read)."""
    import pen_state as PST
    record = record or PST.load
    save = save or PST.save
    vert = ['--vertical'] if getattr(a, 'vertical', False) else []
    gap = read(cfg)
    st = grip_state(gap, cfg)
    if st == 'other':
        g = cfg.get('gripper') or {}
        raise SystemExit(f"그리퍼 폭 {gap:.1f} mm: 붓펜({g.get('pen_gap_mm', (6.5, 13.0))[0]:g}~{g.get('pen_gap_mm', (6.5, 13.0))[1]:g} mm)도, "
                         f"빈 닫힘(≤{g.get('closed_empty_max_mm', 4.0):g})도, 열림(≥{g.get('open_min_mm', 40.0):g})도 아님 → "
                         '붓펜이 아닌 물체를 쥐었거나 덜 닫힘. 매핑을 시작하지 않음 (눈으로 보고 정리: gripper.py open/close)')
    if st == 'unknown':
        rec = record()
        print(f"그리퍼 폭을 읽지 못함 (/onrobot_joint_states) → 붓펜 상태 기록: {rec['state']} "
              f"({rec.get('time') or '-'} {rec.get('by') or ''})".rstrip())
        if rec['state'] == 'held':
            st = 'holding'
        else:
            ask_fn('붓펜을 쥐고 있지 않은지 눈으로 확인 후 Enter (쥐고 있으면 Ctrl+C → pen_station.py place): ')
    if st == 'holding':
        print('그리퍼가 붓펜을 쥐고 있음 → 매핑 전에 거치대에 꽂습니다: pen_station.py place' + (' --vertical' if vert else ''))
        if run(['pen_station.py', 'place'] + vert) != 0:
            raise SystemExit('꽂기 실패 → 매핑을 시작하지 않음 (붓펜 상태를 확인하고 pen_station.py home --mm 100 등으로 정리)')
        st = grip_state(read(cfg), cfg)
        if st in ('holding', 'other'):
            raise SystemExit('꽂은 뒤에도 그리퍼가 쥐고 있음 → 매핑을 시작하지 않음')
    if st in ('open', 'unknown'):
        print('그리퍼 닫기 (매핑은 완전히 닫은 손끝으로 잼)')
        if run(['gripper.py', 'close']) != 0:
            raise SystemExit('그리퍼 닫기 실패 → 매핑을 시작하지 않음')
        st = grip_state(read(cfg), cfg)
        if st in ('holding', 'other', 'open'):
            raise SystemExit('닫았는데 빈 채로 닫힌 폭이 아님 → 무언가 쥐고 있음. 매핑을 시작하지 않음')
    save('empty', 'calibrate 매핑 전 확인', '빈 채로 닫음' + ('' if st == 'closed_empty' else ' (폭 못 읽음, 사람·기록 확인)'))
    print(f"그리퍼 확인: {'빈 채로 닫힘' if st == 'closed_empty' else '폭을 읽지 못함 (닫기 명령은 보냄)'} → 매핑 시작")
    return st


def cmd_show(ws, cfg):
    print(f"workspace.json v{ws.get('version')} (갱신 {ws.get('updated')})")
    t = ws.get('pen') or {}
    print(f"- 붓펜 길이(TCP {cfg['robot']['tcp']} → 붓 끝), 수직 잡기: {t.get('length_mm')} mm (측정 {t.get('measured')})"
          + ('' if t.get('length_mm') is not None else ' → calibrate.py pen --vertical --length L'))
    tt = t.get('tilt') or {}
    print(f"- 붓펜 길이, 기울여 잡기: " + (f"{tt['length_mm']} mm (기울기 {tt.get('tilt_deg')}°, 잡는 z {tt.get('grip_z_mm')}, "
                                    f"측정 {tt.get('measured')})" if tt.get('length_mm') is not None
                                    else '안 잼 (계산값 사용) → 기울여 잡고 calibrate.py pen --touch'))
    w = ws.get('workspace')
    if w:
        p = w['plane']
        tilt = math.degrees(math.atan(math.hypot(p['a'], p['b'])))
        print(f"- workspace: 기준점 TL {w['anchor_xy']} (여백 {w['margin_mm']:g} mm), 종이 {w['size_mm']} mm (오른쪽 {w['right_axis']}, "
              f"아래 {w['down_axis']}), xy 측정 {w.get('xy_measured')}")
        print(f"  높이: 기울기 {tilt:.2f}°, 가운데 편차 {w.get('center_dev_mm')} mm, "
              f"{len(w['probes'])}점 ({w.get('tcp') or w.get('probe_tcp')}, 그리퍼 폭 {w.get('probe_grip_width_mm')} mm), 측정 {w['heights_measured']}")
    else:
        print('- workspace: 미측정 → calibrate.py workspace')
    z = ws.get('pen_zero')
    if z:
        print(f"- pen_zero: {z['offset_mm']} mm ({z.get('grip') or 'vertical'} 잡기, 측정 {z['measured']})"
              f"{' ← 다시 재야 함' if z.get('stale') else ''}")
    else:
        print('- pen_zero: 미측정 → 붓펜을 집고 calibrate.py zero')
    for n, v in (ws.get('poses') or {}).items():
        print(f"- pose {n}: {[round(x, 1) for x in v['posx']]} (측정 {v['measured']})")
    missing = [n for n in cfg.get('poses', {}) if n not in (ws.get('poses') or {})]
    if missing:
        print(f"- 아직 안 가르친 pose: {', '.join(missing)} → calibrate.py pose NAME")
    print('다시 잴 조건:')
    for k, v in ws['remeasure'].items():
        print(f'  {k}: {v}')


def cmd_pen(ws, cfg, a):
    if a.touch:
        return cmd_pen_touch(ws, cfg, a)
    if not 0 < a.length < 300:
        raise SystemExit('pen --length 는 그리퍼 손끝 → 붓 끝 길이 (0~300 mm)')
    g = grip_of(cfg, a)
    return save_pen(ws, a.length, '직접 입력') if g['mode'] == 'vertical' else save_pen_tilt(ws, a.length, g, '직접 입력')


def save_pen(ws, length, source):
    ws.pop('tcp', None)                                 # old two-TCP record (BrushPen), replaced by this
    keep = {k: v for k, v in (ws.get('pen') or {}).items() if k == 'tilt'}   # the tilted-grip length stays
    ws['pen'] = {'length_mm': round(float(length), 2), 'measured': time.strftime('%Y-%m-%d %H:%M'), 'source': source,
                 **keep}
    print(f'붓펜 길이(수직 잡기) {length:.2f} mm 저장 ({source})')
    if ws.get('pen_zero') and (ws['pen_zero'].get('grip') or 'vertical') == 'vertical':
        ws['pen_zero']['stale'] = True
        print('주의: 붓펜 길이가 바뀌었으니 zero를 다시 재세요')
    return True


def save_pen_tilt(ws, length, g, source):
    """Length with the tilted grip → pen.tilt (pen.length_mm = vertical grip stays: the holder tip height and
    pen_station use it)."""
    ws.setdefault('pen', {})['tilt'] = {'length_mm': round(float(length), 2), 'tilt_deg': g['tilt'],
                                        'grip_z_mm': g['grip_z'], 'measured': time.strftime('%Y-%m-%d %H:%M'),
                                        'source': source}
    print(f"붓펜 길이(기울여 잡기 {g['tilt']:g}°, 잡는 z {g['grip_z']:.2f}) {length:.2f} mm 저장 ({source})")
    if ws.get('pen_zero') and ws['pen_zero'].get('grip') == 'tilt':
        ws['pen_zero']['stale'] = True
        print('주의: 붓펜 길이가 바뀌었으니 zero를 다시 재세요')
    return True


def cmd_pen_touch(ws, cfg, a):
    """Measure the pen length by touch: holding the pen, the robot goes above a named point and steps down
    pen_touch.step_mm at a time; press q the moment the tip touches the paper. length = fingertip z − paper z.
    Starts start_above_mm above where the current length puts the tip, gives up max_below_mm below it."""
    need_workspace(ws)
    t, safe = cfg['pen_touch'], cfg['robot']['safe_height']
    g = grip_of(cfg, a)
    try:
        cur = W.grip_length(ws, g)[0] if (ws.get('pen') or {}).get('length_mm') is not None else None
    except ValueError:
        cur = None
    guess = a.length or cur or t['default_length_mm']
    print(f"잡는 방식: {'기울여 ' + format(g['tilt'], 'g') + '°, 자세 ' + str(g['ori']) if g['mode'] == 'tilt' else '수직 (--vertical)'}"
          ' — pen_station.py pick과 같은 방식으로 잡은 채로 재야 함')
    name = a.at or t['at']
    x, y, _ = W.point(ws, name)
    surf = W.surface_z(ws, x, y)
    step = a.line_step or t['step_mm']
    z_start, z_stop = surf + guess + t['start_above_mm'], surf + guess - t['max_below_mm']
    print(f"{name} {W.PROBE_NAMES[name]} ({x:.1f}, {y:.1f}), 종이 z {surf:.2f}. 지금 길이 {guess:g} mm 기준으로 "
          f"붓 끝 평면 위 +{t['start_above_mm']:g} → −{t['max_below_mm']:g} mm (손끝 z {z_start:.2f} → {z_stop:.2f}), "
          f"{step:g} mm씩")
    if a.plan:
        return False
    robot = connect(cfg, g['ori'])
    touched = None
    try:
        robot.home()
        input('붓펜을 쥐었는지, 붓 끝 아래가 비었는지 확인 후 Enter. 내려가는 중 붓 끝이 종이에 닿는 순간 q: ')
        robot.travel(x, y, z_start + safe)
        robot.line(x, y, z_start)
        f0 = robot.force()[2]
        z = z_start
        with StopKey() as key:
            while z - step >= z_stop - 1e-9:
                z -= step
                robot.line(x, y, z)
                time.sleep(t['pause_s'])
                dfz = abs(robot.force()[2] - f0)
                print(f'\r  손끝 z {z:8.2f} → 길이라면 {z - surf:6.2f} mm   ΔFz {dfz:4.1f} N ', end='', flush=True)
                if key.pressed():
                    touched = robot.current()[2]
                    print('\n    q → 멈춤')
                    break
                if dfz >= cfg['zero']['max_force_n']:
                    touched = robot.current()[2]
                    print(f"\n    힘 {dfz:.1f} N ≥ {cfg['zero']['max_force_n']} N → 멈춤 (이미 눌림: 길이가 조금 짧게 나옴)")
                    break
            else:
                print(f"\n    붓 끝 추정 위치보다 {t['max_below_mm']:g} mm 더 내려가도 q 없음 → 멈춤. "
                      f'붓펜을 쥐었는지, 길이(--length)를 확인하세요')
        robot.line(x, y, (touched or z) + safe + 10)
    finally:
        robot.end()
    if touched is None:
        return False
    length = touched - surf
    print(f'붓펜 길이 = 손끝 z {touched:.2f} − 종이 z {surf:.2f} = {length:.2f} mm '
          f'(반응이 늦은 만큼 약간 짧게 나옴, 남는 차이는 zero가 보정)')
    if input('저장할까요? [Y/n] ').strip().lower() in ('', 'y'):
        src = f'터치 측정 ({name}, {step:g} mm 스텝)'
        return save_pen(ws, length, src) if g['mode'] == 'vertical' else save_pen_tilt(ws, length, g, src)
    return False


def cmd_workspace(ws, cfg, a):
    pc, rc = cfg['paper'], cfg['robot']
    tcp, safe = rc['tcp'], rc['safe_height']
    n = a.heights or 5
    if n not in W.PROBE_SETS:
        raise SystemExit(f'--heights 는 {sorted(W.PROBE_SETS)} 중 하나')
    if a.anchor and len(a.anchor) not in (2, 6):
        raise SystemExit('--anchor 는 X Y 또는 X Y Z A B C')
    old = ws.get('workspace')
    anchor_pose = None
    if a.heights:                                   # reuse the stored xy frame
        if not old:
            raise SystemExit('저장된 workspace가 없음: 먼저 calibrate.py workspace (처음 측정)')
        frame = {k: old[k] for k in FRAME_KEYS}
        anchor_pose = old.get('anchor_pose')
    elif a.anchor or ws.get('anchor'):
        if not a.anchor:
            st = ws['anchor']
            inset = float(st.get('margin_mm', pc['margin_mm']))   # 기준점을 가르친 안쪽 거리 (예: 20)
            a.anchor = st['pose']
        else:
            inset = float(pc['margin_mm'])                         # --anchor로 준 값은 지금 여백에서 잰 것
        anchor_pose = list(a.anchor) if len(a.anchor) == 6 else None
        # 종이 위치는 기준점과 그 안쪽 거리로, 여백(쓰기 영역·측정점)은 robot.yaml 값으로 (2026-12-15 여백 20 → 25:
        # 기준점은 20 mm 안쪽에서 가르친 그대로 두고 여백만 바꿈. 예전에는 둘이 다르면 멈췄음)
        frame = W.frame_from_anchor(a.anchor[:2], pc['size_mm'], inset, pc['right_axis'], pc['down_axis'])
        frame['margin_mm'] = float(pc['margin_mm'])
        if inset != frame['margin_mm']:
            print(f"기준점은 여백 {inset:g} mm 기준으로 가르친 값, 쓰기 여백·측정점은 {frame['margin_mm']:g} mm")
    elif a.plan:
        raise SystemExit('--plan 은 --anchor X Y (또는 --heights) 가 필요')
    else:
        frame = None
    if not a.plan and not a.skip_grip_check:
        ensure_empty_gripper(cfg, a)                     # 쥐고 있으면 place 후, 닫고 시작 (2026-12-15)
    robot = None if a.plan else connect(cfg)
    if robot:
        robot.home()                                    # every test run starts and ends at home
    probes, log = {}, {}
    try:
        if robot:
            print(f'TCP {tcp} (그리퍼 손끝). 붓펜은 아직 집지 않습니다.')
            gw = rc['probe_grip_width_mm']
            ask(a, f"그리퍼가 {'완전히 닫혔는지' if gw == 0 else f'폭 {gw} mm인지'} 확인 후 Enter (폭에 따라 손끝 높이가 달라짐): ")
        if frame is None:
            print(f"기준점 TL: 종이 왼쪽 위 모서리에서 오른쪽·아래로 각 {pc['margin_mm']:g} mm인 곳.")
            input('그리퍼를 수직으로 세워 TL 위로 옮기고, 종이 위 5~10 mm까지 내린 뒤 Enter: ')
            anchor_pose = fix_orientation(robot.pose(), cfg)
            print('    기준점 자세 (x y z rx ry rz):', [round(v, 2) for v in anchor_pose])
            frame = W.frame_from_anchor(anchor_pose[:2], pc['size_mm'], pc['margin_mm'], pc['right_axis'],
                                        pc['down_axis'])
        elif robot and not old:
            ask(a, f'로봇이 기준점 {[round(v, 1) for v in frame["anchor_xy"]]} 위로 움직입니다. 경로가 비었는지 보고 Enter: ')
        tmp = {'workspace': frame}
        for name, u, v in W.probe_uv(frame['size_mm'], pc['margin_mm'], W.PROBE_SETS[n]):
            x, y = W.paper_to_base(tmp, u, v)
            print(f'{name} {W.PROBE_NAMES[name]}: 종이 ({u:g}, {v:g}) mm → 로봇 ({x:.1f}, {y:.1f})')
            if robot is None:
                continue
            app = cfg['touch']['approach_mm']
            if probes:                                                 # floor known from the previous point
                start_z = list(probes.values())[-1][2] + app
            elif old and a.heights:                                    # known plane from the last measurement
                start_z = W.surface_z({'workspace': old}, x, y) + app
            elif anchor_pose and len(anchor_pose) == 6:
                start_z = anchor_pose[2]                               # first point: the height set by hand at TL
            else:
                raise SystemExit('시작 높이를 모름: --anchor 에 Z까지(6개) 주거나 손으로 기준점을 잡으세요')
            cur = robot.current()
            if math.hypot(cur[0] - x, cur[1] - y) > 1.0:              # not already above this point
                air = start_z if probes else start_z + app            # first point: hand height + approach
                if cur[2] < air:
                    robot.line(cur[0], cur[1], air)                    # straight up first
                robot.travel(x, y, air)                                # movejx in the air
            robot.line(x, y, start_z)                                  # movel to the start height
            contact, info = robot.touch_down(cfg['touch'])             # force/compliance descent
            if not contact:
                raise SystemExit(f"중단: 접촉 못 찾음 ({info['reason']}) — 시작 높이·옆 장애물 확인 후 다시 실행")
            print(f"    z {contact[2]:.3f} (ΔFz {info['contact_dfz_n']:.2f} N)")
            probes[name], log[name] = contact, info
            robot.line(x, y, contact[2] + cfg['touch']['approach_mm'])
    finally:
        if robot is not None:
            robot.end()
    if a.plan:
        return False
    plane = W.heights_to_plane(probes, old['plane'] if (old and n == 1) else None)
    now = time.strftime('%Y-%m-%d %H:%M')
    sec = {**frame, 'plane': plane, 'anchor_pose': anchor_pose, 'probes': probes, 'margin_mm': pc['margin_mm'],
           'center_dev_mm': W.center_deviation(plane, probes), 'tcp': tcp,
           'probe_grip_width_mm': rc['probe_grip_width_mm'],
           'heights_measured': now, 'xy_measured': old.get('xy_measured') if a.heights else now,
           'touch': {'settings': cfg['touch'], 'log': log}}
    sec['points'] = W.named_points({'workspace': sec})
    p = plane
    print(f"평면 z = {p['a']:.5f}x + {p['b']:.5f}y + {p['c']:.3f}"
          + (f", 잔차 RMS {p['rms_mm']:.3f} mm" if n > 3 else '')
          + (f", 가운데 편차 {sec['center_dev_mm']:+.3f} mm" if sec['center_dev_mm'] is not None else '')
          + (f", 높이 변화 {p['shift_mm']:+.3f} mm" if 'shift_mm' in p else ''))
    for k, v in sec['points'].items():
        print(f"  {k} {W.PROBE_NAMES[k]}: {v['xyz']}")
    warns = W.check_workspace(sec)
    for w in warns:
        print('경고:', w)
    if warns and a.ask and input('경고가 있습니다. 그래도 저장할까요? [y/N] ').strip().lower() != 'y':
        return False
    ws['workspace'] = sec
    if ws.get('pen_zero'):
        ws['pen_zero']['stale'] = True
        print('참고: 높이를 다시 쟀으니 붓펜을 집은 뒤 zero도 다시 재세요')
    return True


def ask(a, msg):
    """Confirmation prompt; only with --ask (otherwise the message is printed and the run continues)."""
    if a.ask:
        input(msg)
    else:
        print(msg + '(건너뜀, --ask면 Enter 대기)')


def need_workspace(ws):
    if not ws.get('workspace'):
        raise SystemExit('workspace 미측정: 먼저 calibrate.py workspace')


def cmd_check(ws, cfg, a):
    need_workspace(ws)
    w = ws['workspace']
    if not a.plan and not a.skip_grip_check:
        ensure_empty_gripper(cfg, a)                     # check도 빈 손끝으로 (붓펜을 쥐면 종이를 찌름)
    robot = None if a.plan else connect(cfg)
    if robot:
        robot.home()                                    # every test run starts and ends at home
        input('check는 그리퍼 손끝을 종이 위 2 mm로 내립니다. 붓펜을 쥐고 있지 않은지 확인 후 Enter: ')
    safe = cfg['robot']['safe_height']
    try:
        for name, pt in w['points'].items():
            x, y, z = pt['xyz']
            z += 2.0
            print(f'{name} {W.PROBE_NAMES[name]}: ({x:.1f}, {y:.1f}) → 종이 위 2 mm (z {z:.2f})')
            if robot:
                robot.travel(x, y, z + safe)
                robot.line(x, y, z)
                input('  손끝과 종이 간격이 약 2 mm인지 보고 Enter: ')
                robot.line(x, y, z + safe)
    finally:
        if robot:
            robot.end()
    return False


def cmd_zero(ws, cfg, a):
    """Find where the pen starts to ink, relative to the probed plane.
    One pass, no questions: short lines from zero.start_mm down to zero.end_mm, zero.step_mm apart (thin → thick),
    left to right from the top-left, wrapping to the next row. Press q to stop after the current line (e.g. once ink
    shows). Then read the first inked line off the paper and type its offset (or later: zero --set V).
    Force guard stops early."""
    need_workspace(ws)
    w = ws['workspace']
    z, m, safe = cfg['zero'], w['margin_mm'], cfg['robot']['safe_height']
    W.pen_length(ws)                                   # stops here if calibrate.py pen was never run
    try:                                               # hold the pen the way pen_station picked it (tilted default)
        wsg, g, length, msgs = W.setup_grip(ws, cfg, getattr(a, 'vertical', False), getattr(a, 'tilt', None),
                                            getattr(a, 'grip_z', None))
    except ValueError as e:
        raise SystemExit(str(e))
    for m_ in msgs:
        if '0점(pen_zero)' not in m_:                  # we are measuring it now
            print(m_)
    if a.set is not None:                              # record the value read from the paper, no motion
        return save_zero(ws, cfg, a.set, length, g['mode'])
    lo, hi = a.range or (z['start_mm'], z['end_mm'])
    step = a.line_step or z['step_mm']
    if hi > z['end_mm'] + 1e-9:
        raise SystemExit(f"끝 {hi} mm > 0점 찾기 한계 {z['end_mm']} mm (robot.yaml zero.end_mm)")
    offs = W.zero_offsets(lo, hi, step)
    try:
        slots = W.zero_slots(w['size_mm'], m, z['pitch_mm'], z['line_mm'], len(offs), start=a.col)
    except ValueError as e:
        raise SystemExit(str(e))
    tmp = {**wsg, 'pen_zero': None}                    # offsets relative to the touch plane, grip's pen length
    print(f'{lo:+.1f} → {hi:+.1f} mm, {step:g} mm 간격 {len(offs)}줄 (왼쪽 위부터 오른쪽으로, 끝에서 아래 줄로)'
          + (f', {a.col}번째 칸부터' if a.col else ''))
    picked = False if a.plan or getattr(a, 'skip_grip_check', False) else ensure_holding_pen(cfg, a)
    robot = None
    drawn = []
    try:
        robot = None if a.plan else connect(cfg, g['ori'])  # same fingertip TCP; pen_z adds the grip's pen length (try 안: 실패해도 꽂음)
        if robot:
            robot.home()                                # every test run starts and ends at home
            ask(a, f'붓펜을 집었는지 확인 후 Enter (TCP {robot.tcp}, 붓펜 길이 {length:g} mm): ')
            print('긋는 중에 q를 누르면 지금 줄을 마치고 멈춥니다.')
        with StopKey() as key:
            for off, (row, col, u, v_top) in zip(offs, slots):
                (x0, y0), (x1, y1) = W.paper_to_base(ws, u, v_top), W.paper_to_base(ws, u, v_top - z['line_mm'])
                z0, z1 = W.pen_z(tmp, x0, y0, off), W.pen_z(tmp, x1, y1, off)
                print(f'  {row + 1}줄 {col + 1}번 offset {off:+.1f} mm (z {z0:.2f})')
                if robot is None:
                    continue
                robot.travel(x0, y0, z0 + safe)
                f0 = robot.force()[2]
                robot.line(x0, y0, z0)
                dfz = abs(robot.force()[2] - f0)
                if dfz >= z['max_force_n']:             # stiff pen pressed too hard: stop here
                    robot.line(x0, y0, z0 + safe)
                    print(f'    힘 {dfz:.1f} N ≥ {z["max_force_n"]} N → 여기서 멈춤 (이미 닿은 것으로 봄)')
                    break
                robot.line(x1, y1, z1, vel=z['speed'], acc=50)
                robot.line(x1, y1, z1 + safe)
                drawn.append(off)
                if key.pressed():
                    print('    q → 멈춤')
                    break
    finally:
        if robot:
            robot.end()
        put_back_pen(a, picked)
    if robot is None:
        return False
    if drawn:
        print(f'{len(drawn)}줄 그음 ({drawn[0]:+.1f} ~ {drawn[-1]:+.1f} mm). 같은 종이에 이어 그으려면 --col {a.col + len(drawn)}')
    v = input('먹이 처음 묻은 줄의 offset(mm) 입력 (Enter = 저장 안 함, 나중에 zero --set V): ').strip()
    return save_zero(ws, cfg, float(v), length, g['mode']) if v else False


PEN_CHECK_WIDTH_MM = 2.0      # 굵기 확인 줄: 측정표(writing.lut)에서 이 굵기가 나오는 깊이로 가로선 하나 (가장 굵은 획 근처)
PEN_CHECK_LINE_MM = 30.0      # 그 가로선 길이 (자로 재기 쉽게)
PEN_CHECK_MAX_FIX_MM = 0.5    # 굵기로 고치는 0점은 한 번에 이만큼까지만 (잘못 잰 값으로 크게 틀어지지 않게)


def lut_rows(cfg):
    p = (cfg.get('writing') or {}).get('lut')
    if not p or p == 'none':
        return None
    p = Path(p) if Path(p).is_absolute() else Path(__file__).resolve().parents[2] / p
    import json
    return json.loads(p.read_text())['h']


def lut_depth(rows, width):
    """측정표에서 굵기 → 0점 기준 깊이. 표 밖이면 끝 두 점의 기울기로 늘림"""
    d = [r['depth_mm'] for r in rows]
    w = [r['width_mm'] for r in rows]
    for i in range(1, len(w)):                    # 굵기가 줄지 않게
        w[i] = max(w[i], w[i - 1])
    if width <= w[0]:
        return d[0]
    if width >= w[-1]:
        k = (d[-1] - d[-2]) / max(w[-1] - w[-2], 1e-6)
        return d[-1] + (width - w[-1]) * k
    for i in range(1, len(w)):
        if width <= w[i]:
            t = (width - w[i - 1]) / max(w[i] - w[i - 1], 1e-6)
            return d[i - 1] + t * (d[i] - d[i - 1])
    return d[-1]


def pen_check_fix(rows, measured_mm, want_mm=PEN_CHECK_WIDTH_MM, limit=PEN_CHECK_MAX_FIX_MM):
    """굵기 확인 줄이 want 대신 measured로 나왔을 때 0점을 얼마나 옮길지 (+ = 더 깊게).
    가늘게 나왔으면 붓이 생각보다 늦게 닿는 것 → 0점을 깊게. 한 번에 ±limit까지"""
    fix = lut_depth(rows, want_mm) - lut_depth(rows, measured_mm)
    return round(max(-limit, min(limit, fix)), 2)


def cmd_pen_check(ws, cfg, a):
    """붓펜 교체 점검 (12/18): 새 종이 한 장, 붓펜을 쥔 채.
    ① 1줄: 지금 0점 ±1.0 mm를 0.1 mm 간격 짧은 세로선 (얇음 → 두꺼움) → 먹이 처음 묻은 줄 값 입력 → 0점
    ② 2줄: 새 0점에서 측정표상 2 mm 굵기 깊이로 가로선 하나 → 자로 잰 굵기 입력 → 0점을 조금 고침 (±0.5 mm까지)
    값은 --file(관리자 창은 임시 사본)에 저장. 창이 비교해 보여 주고 '저장'할 때만 실제 파일로."""
    need_workspace(ws)
    w, z, safe = ws['workspace'], cfg['zero'], cfg['robot']['safe_height']
    m = w['margin_mm']
    rows = lut_rows(cfg)
    if rows is None:
        raise SystemExit('붓펜 측정표(robot.yaml writing.lut)가 없어 굵기 확인을 할 수 없음 → calibrate.py zero만')
    W.pen_length(ws)
    try:
        wsg, g, length, msgs = W.setup_grip(ws, cfg, getattr(a, 'vertical', False), getattr(a, 'tilt', None),
                                            getattr(a, 'grip_z', None))
    except ValueError as e:
        raise SystemExit(str(e))
    cur = (ws.get('pen_zero') or {}).get('offset_mm', 0.0)
    lo, hi = a.range or (round(cur - 1.0, 1), round(min(cur + 1.0, z['end_mm']), 1))
    if hi > z['end_mm'] + 1e-9:
        raise SystemExit(f"끝 {hi} mm > 0점 찾기 한계 {z['end_mm']} mm (robot.yaml zero.end_mm)")
    offs = W.zero_offsets(lo, hi, a.line_step or 0.1)
    per_row = int((w['size_mm'][0] - 2 * m) // z['pitch_mm']) + 1
    if len(offs) > per_row:
        raise SystemExit(f'선 {len(offs)}개가 한 줄({per_row}칸)에 안 들어감 → --range를 좁히거나 --step을 키우세요')
    tmp = {**wsg, 'pen_zero': None}
    print(f'붓펜 교체 점검: 지금 0점 {cur:+.2f} mm. ① 1줄 {lo:+.1f} → {hi:+.1f} mm, {len(offs)}줄 (왼쪽 → 오른쪽)')
    for m_ in msgs:
        if '0점(pen_zero)' not in m_:
            print(m_)
    picked = False if a.plan or getattr(a, 'skip_grip_check', False) else ensure_holding_pen(cfg, a)
    robot = None

    def ladder(offs, row):
        """짧은 세로선 한 줄 (row번째 줄, 왼쪽 → 오른쪽). → 그은 offset들"""
        slots = W.zero_slots(w['size_mm'], m, z['pitch_mm'], z['line_mm'], len(offs), start=row * per_row)
        drawn = []
        for off, (_r, col, u, v_top) in zip(offs, slots):
            (x0, y0), (x1, y1) = W.paper_to_base(ws, u, v_top), W.paper_to_base(ws, u, v_top - z['line_mm'])
            z0, z1 = W.pen_z(tmp, x0, y0, off), W.pen_z(tmp, x1, y1, off)
            print(f'  {col + 1}번 {off:+.1f} mm')
            if robot is None:
                continue
            robot.travel(x0, y0, z0 + safe)
            f0 = robot.force()[2]
            robot.line(x0, y0, z0)
            if abs(robot.force()[2] - f0) >= z['max_force_n']:
                robot.line(x0, y0, z0 + safe)
                print('    힘이 커서 여기서 멈춤 (이미 충분히 닿음)')
                break
            robot.line(x1, y1, z1, vel=z['speed'], acc=50)
            robot.line(x1, y1, z1 + safe)
            drawn.append(off)
        if robot:
            robot.home()
        return drawn

    def pick_line(answer, drawn):
        """답 → 그 줄의 0점. 'N' = 왼쪽부터 N번째, '-N' = 오른쪽(끝)부터 N번째 (12/18: 종이에서 바로 셀 수 있게)"""
        n = int(float(answer))
        if not 1 <= abs(n) <= len(drawn):
            raise SystemExit(f'{abs(n)}번째 줄은 없음 (1 ~ {len(drawn)})')
        off = drawn[n - 1] if n > 0 else drawn[n]
        print(f"{'왼쪽' if n > 0 else '오른쪽'}부터 {abs(n)}번째 줄 = 0점 {off:+.1f} mm")
        return off

    def ask_line(drawn, row):
        print(f'{row}줄에 {len(drawn)}개 그음 (왼쪽 1번 {drawn[0]:+.1f} mm → 오른쪽 {drawn[-1]:+.1f} mm, 0.1 mm씩 깊어짐).')
        print("답: 왼쪽부터 번호 N / 오른쪽부터 -N / none = 하나도 안 묻음(더 깊게 한 줄 더) / all = 처음부터 묻음(더 얕게 한 줄 더)")
        return input(f'{row}줄 먹이 처음 묻은 번호 (1~{len(drawn)}) 값 입력: ').strip().lower()

    try:
        robot = None if a.plan else connect(cfg, g['ori'])     # try 안: 연결이 실패해도 여기서 집은 붓펜은 꽂음
        drawn = ladder(offs, 0)
        if a.plan:
            return False
        if not drawn:                                      # 첫 줄부터 힘이 커서 멈춤 = 이미 깊게 닿음
            print('첫 선부터 힘이 커서 멈춤 → 붓펜이 이미 깊게 닿음. 첫 줄 깊이를 더 작게 해서 다시 하세요')
            return False
        row = 1
        v = ask_line(drawn, 1)
        # 한 번 더: none(하나도 안 묻음) → 더 깊게, all(처음부터 묻음) → 더 얕게 (2줄). ''·skip(모르겠음)은 그냥 끝
        if v in ('none', 'all') and len(drawn) == len(offs):   # 힘으로 멈춘 줄이면 더 깊게 가지 않음
            n = per_row
            if v == 'all':
                hi2 = round(drawn[0] - 0.1, 1)
                lo2 = round(hi2 - 0.1 * (n - 1), 1)
            else:
                lo2 = round(drawn[-1] + 0.1, 1)
                hi2 = round(min(lo2 + 0.1 * (n - 1), z['end_mm']), 1)
            if lo2 <= hi2 and (v == 'all' or drawn[-1] < z['end_mm'] - 1e-9):
                offs2 = W.zero_offsets(lo2, hi2, 0.1)
                print(f"② {'더 얕게' if v == 'all' else '더 깊게'}: 2줄 {offs2[0]:+.1f} → {offs2[-1]:+.1f} mm, {len(offs2)}개")
                drawn = ladder(offs2, 1)
                row = 2
                if not drawn:
                    print('2줄 첫 선부터 힘이 커서 멈춤 → 0점 그대로')
                    return False
                v = ask_line(drawn, 2)
        if v in ('', 'skip', 'none', 'all'):
            print({'all': '처음부터 묻음 → 0점 그대로. 2줄까지도 그렇다면 붓펜 길이가 많이 다름: calibrate.py pen --touch부터 다시 재세요',
                   'none': f"안 묻음 → 0점 그대로. +{z['end_mm']:g} mm까지 안 묻었으면 붓펜 길이(calibrate.py pen --touch)부터 다시 재세요",
                   }.get(v, '모르겠음 → 0점 그대로 (아무것도 저장하지 않음)'))
            return False
        zero = pick_line(v, drawn)
        save_zero(ws, cfg, zero, length, g['mode'])
        try:
            return _pen_check_width(ws, cfg, a, robot, rows, wsg, zero, row, length, g)
        except Exception as e:  # noqa: BLE001  (굵기 줄에서 실패해도 사다리로 찾은 0점은 남긴다)
            print(f'굵기 확인 중 실패 ({e}) → 사다리로 찾은 0점 {zero:+.2f} mm만 저장')
            return True
    finally:
        if robot:
            robot.end()
        put_back_pen(a, picked)


def _pen_check_width(ws, cfg, a, robot, rows, wsg, zero, row, length, g):
    """붓펜 점검 ②: 측정표상 2 mm 굵기 가로선 → 잰 굵기로 0점을 조금 고침 (±0.5, end_mm 넘지 않게)"""
    w, z, safe = ws['workspace'], cfg['zero'], cfg['robot']['safe_height']
    m = w['margin_mm']
    # ② 굵기 확인 가로선 (사다리 다음 줄 왼쪽)
    depth = lut_depth(rows, PEN_CHECK_WIDTH_MM)
    v2 = h_v = w['size_mm'][1] - m - row * (z['line_mm'] + 10)    # 사다리 다음 줄 (zero_slots와 같은 줄 간격)
    u0, u1 = m, m + PEN_CHECK_LINE_MM
    new = {**wsg, 'pen_zero': ws['pen_zero']}
    (x0, y0), (x1, y1) = W.paper_to_base(ws, u0, v2), W.paper_to_base(ws, u1, h_v)
    z0, z1 = W.pen_z(new, x0, y0, depth), W.pen_z(new, x1, y1, depth)
    print(f'② 굵기 확인: 0점 {zero:+.2f} + 깊이 {depth:.2f} mm → 측정표상 {PEN_CHECK_WIDTH_MM:g} mm 굵기 가로선 {PEN_CHECK_LINE_MM:g} mm')
    robot.travel(x0, y0, z0 + safe)
    robot.line(x0, y0, z0)
    robot.line(x1, y1, z1, vel=z['speed'], acc=50)
    robot.line(x1, y1, z1 + safe)
    robot.home()
    v = input('그 가로선의 실제 굵기(mm, 가운데를 자로) 값 입력: ').strip()
    if not v:
        print(f'굵기 입력 없음 → 0점 {zero:+.2f} mm만 저장')
        return True
    fix = pen_check_fix(rows, float(v))
    if abs(fix) < 0.05:
        print(f'굵기 {float(v):g} mm ≈ {PEN_CHECK_WIDTH_MM:g} mm → 0점 {zero:+.2f} mm 그대로 좋음')
        return True
    print(f'굵기 {float(v):g} mm (예상 {PEN_CHECK_WIDTH_MM:g}) → 0점 {fix:+.2f} mm 고침 ({"더 깊게" if fix > 0 else "더 얕게"})')
    new_zero = round(max(zero - PEN_CHECK_MAX_FIX_MM, min(zero + fix, z['end_mm'])), 2)
    if new_zero != round(zero + fix, 2):
        print(f"0점 한계 +{z['end_mm']:g} mm에 맞춤 → {new_zero:+.2f} mm")
    save_zero(ws, cfg, new_zero, length, g['mode'])
    return True


def save_zero(ws, cfg, v, length, grip='vertical'):
    z = cfg['zero']
    if v > z['end_mm']:
        raise SystemExit(f"0점 {v} mm가 0점 찾기 한계 {z['end_mm']} mm보다 깊음")
    d = z['max_depth_mm']
    ws['pen_zero'] = {'offset_mm': v, 'max_depth_mm': d, 'max_press_mm': round(v + d, 3),
                      'measured': time.strftime('%Y-%m-%d %H:%M'),
                      'tcp_at_measure': cfg['robot']['tcp'], 'pen_length_mm': length, 'grip': grip}
    print(f'pen_zero {v:+.2f} mm 저장 (가장 깊은 누름 = 0점 + {d:g} = 평면 기준 {v + d:+.2f} mm)')
    return True


class StopKey:
    """Non-blocking 'q' check between lines (terminal in cbreak mode, no Enter needed). Not a terminal → never stops."""
    def __enter__(self):
        self.old = None
        if sys.stdin.isatty():
            import termios
            import tty
            self.old = termios.tcgetattr(sys.stdin)
            tty.setcbreak(sys.stdin.fileno())
        return self

    def pressed(self):
        if self.old is None:
            return False
        import select
        hit = False
        while select.select([sys.stdin], [], [], 0)[0]:
            hit |= sys.stdin.read(1).lower() == 'q'
        return hit

    def __exit__(self, *exc):
        if self.old is not None:
            import termios
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self.old)


def fix_orientation(pose, cfg, limit_deg=1.0):
    """Keep x y z of a taught pose and replace A B C with robot.yaml orientation (fixed end effector).
    Warns when the taught pose was tilted or twisted more than limit_deg: then x y was read with a tilted tool,
    so re-teach it with the tool straight down (pendant A B C = orientation)."""
    ori = [float(v) for v in cfg['robot']['orientation']]
    tilt, twist = W.tool_tilt(pose[3:6])
    ref_tilt, ref_twist = W.tool_tilt(ori)
    if abs(tilt - ref_tilt) > limit_deg or abs(twist - ref_twist) > limit_deg:
        print(f'    경고: 가르친 자세가 고정 자세 {ori}에서 기울기 {tilt - ref_tilt:.1f}°, 비틀림 {twist - ref_twist:.1f}° 다름 '
              f'→ 펜던트에서 A B C를 {ori}로 맞춘 뒤 x y만 조그로 다시 가르치세요')
    return [float(v) for v in pose[:3]] + ori


def cmd_anchor(ws, cfg, a):
    """Store the TL anchor pose once (x y z rx ry rz); workspace then uses it without arguments."""
    if a.extra:
        if len(a.extra) != 6:
            raise SystemExit('anchor X Y Z A B C (6개) 또는 인자 없이(현재 로봇 자세)')
        pose = [float(v) for v in a.extra]
    else:
        robot = connect(cfg)
        try:
            input('그리퍼를 수직으로 세워 기준점 TL 위 5~10 mm에 두고 Enter: ')
            pose = robot.pose()
        finally:
            robot.close()
    pose = fix_orientation(pose, cfg)
    ws['anchor'] = {'pose': pose, 'margin_mm': cfg['paper']['margin_mm'], 'tcp': cfg['robot']['tcp'],
                    'measured': time.strftime('%Y-%m-%d %H:%M')}
    print('기준점 저장:', [round(v, 2) for v in pose])
    return True


def cmd_pose(ws, cfg, a):
    names = cfg.get('poses', {})
    if a.name not in names:
        raise SystemExit(f"pose 이름은 {list(names)} 중 하나 (robot.yaml poses에 추가 가능)")
    tcp = cfg['robot']['tcp']
    nums = a.extra[1:] if a.extra and a.extra[0] == a.name else a.extra
    if nums:                                    # pendant values typed in: pose NAME X Y Z A B C
        if len(nums) != 6:
            raise SystemExit('pose NAME X Y Z A B C (6개) 또는 NAME만(현재 로봇 자세)')
        p = fix_orientation([float(v) for v in nums], cfg)
        source = f'펜던트 값 입력 (TCP 확인 필요: 펜던트 TCP가 {tcp}여야 함)'
    else:
        robot = connect(cfg)
        try:
            input(f"{a.name}: {names[a.name]} — 로봇을 그 자세로 옮기고 Enter: ")
            p = fix_orientation(robot.pose(), cfg)
        finally:
            robot.close()
        source = f"로봇에서 읽음 (TCP {tcp})"
    print('   ', [round(v, 2) for v in p], '—', source)
    ws.setdefault('poses', {})[a.name] = {'posx': p, 'measured': time.strftime('%Y-%m-%d %H:%M'),
                                          'note': names[a.name], 'tcp_at_measure': tcp, 'source': source}
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=['show', 'pen', 'anchor', 'workspace', 'check', 'zero', 'pen_check', 'pose'])
    ap.add_argument('extra', nargs='*', help='pose 이름 (pose 단계) / X Y Z A B C (anchor 단계)')
    ap.add_argument('--name')
    ap.add_argument('--length', type=float, help='pen: 그리퍼 손끝(TCP) → 붓 끝 [mm] (--touch와 같이 주면 시작 높이 기준)')
    ap.add_argument('--touch', action='store_true', help='pen: 로봇으로 대서 재기 (닿는 순간 q)')
    ap.add_argument('--at', choices=list(W.PROBE_NAMES), help='pen --touch: 잴 위치 (기본 robot.yaml pen_touch.at)')
    ap.add_argument('--heights', type=int)
    ap.add_argument('--anchor', type=float, nargs='+', metavar='V')
    ap.add_argument('--plan', action='store_true')
    ap.add_argument('--range', type=float, nargs=2, metavar=('FROM', 'TO'),
                    help='zero: FROM~TO mm만 긋기 (기본 zero.start_mm ~ end_mm)')
    ap.add_argument('--step', dest='line_step', type=float, help='zero: 선 간격 / pen --touch: 내려가는 스텝 [mm]')
    ap.add_argument('--col', type=int, default=0, help='zero: 이 칸부터 긋기 (같은 종이에 이어 그을 때, 앞 선과 겹치지 않게)')
    ap.add_argument('--set', type=float, help='zero: 종이에서 읽은 0점 offset 저장 (로봇 안 움직임)')
    ap.add_argument('--ask', action='store_true', help='확인마다 Enter 대기 (기본은 바로 진행, 경고가 있어도 저장하고 이전 값은 history에)')
    ap.add_argument('--skip-grip-check', action='store_true',
                    help='workspace·check: 시작 전 그리퍼 확인(쥐고 있으면 place 후, 닫고 시작)을 건너뜀')
    ap.add_argument('--vertical', action='store_true',
                    help='pen·zero: 예전 수직 잡기로 (기본은 기울여 깊게 잡기, robot.yaml tilt_grip — pen_station.py pick과 같게)')
    ap.add_argument('--tilt', type=float, help='pen·zero: 기울기 [deg] (기본 robot.yaml tilt_grip.tilt_deg)')
    ap.add_argument('--grip-z', type=float, help='pen·zero: 기울여 잡은 손끝 z [mm] (기본 robot.yaml tilt_grip.grip_z_mm)')
    ap.add_argument('--file', default=str(CONFIG / 'workspace.json'))
    ap.add_argument('--config', default=str(CONFIG / 'robot.yaml'))
    a = ap.parse_args()
    cfg = yaml.safe_load(Path(a.config).read_text())
    ws = W.load(a.file)
    if a.step == 'show':
        return cmd_show(ws, cfg)
    if a.step == 'pen' and a.length is None and not a.touch:
        raise SystemExit('pen: --length L (직접 입력) 또는 --touch (로봇으로 대서 재기)')
    if a.step == 'pose':
        a.name = a.name or (a.extra[0] if a.extra else None)
    changed = {'pen': lambda: cmd_pen(ws, cfg, a), 'workspace': lambda: cmd_workspace(ws, cfg, a),
               'check': lambda: cmd_check(ws, cfg, a), 'zero': lambda: cmd_zero(ws, cfg, a),
               'pen_check': lambda: cmd_pen_check(ws, cfg, a),
               'pose': lambda: cmd_pose(ws, cfg, a), 'anchor': lambda: cmd_anchor(ws, cfg, a)}[a.step]()
    if changed:
        out = W.save(a.file, ws, Path(a.file).parent / 'history')
        print(f"저장 {out} (v{ws['version']})")


if __name__ == '__main__':
    main()
