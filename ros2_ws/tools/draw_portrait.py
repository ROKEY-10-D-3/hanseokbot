"""Draw a brush portrait job (HMI 붓 초상화) and write the name at the bottom right.

  python3 ros2_ws/tools/draw_portrait.py hmi/portraits/<time>_<token>.json --plan      # 계획만 (로봇 안 움직임)
  python3 ros2_ws/tools/draw_portrait.py hmi/portraits/<...>.json --hover-mm 30        # 30 mm 위 허공 시험
  python3 ros2_ws/tools/draw_portrait.py hmi/portraits/<...>.json                      # home → 초상화 → 이름 → home

Job: hmi/portrait.py convert() 결과 (화면 미리보기와 같은 파일, /hanseokbot/draw_portrait 메시지의 job과 같은 내용).
  paper mm, top-left origin (x right, y down) like paper_layout.py:
  portrait.strokes = [[[x, y, width_mm], ...], ...] in drawing order, name.cells = [{ch, x, y, size}] (cell top-left).
Portrait strokes: width mm → depth through the brush LUT (robot.yaml writing.lut, same table as write_text) with
  mm_per_unit = 1 (the job already holds real mm), start-slope entry like write_text's default (--start-slope 0.5,
  --land-mm 0.5). Points are resampled (--resample, default 1.05 mm) and a stroke is cut into pieces of at most
  MAX_PTS points (write_text warns above 100: movesx stops midway and leaves an ink dot).
  A stroke whose points all coincide is a dot (점): straight down to the depth for its width, straight up, no drawing.
Name: write_text.plan_text with the job's cells (per-character size), then the same treatment write_text uses by
  default: resample 1.5 mm, 세로획 끝처리 (--end-hold 0.8), start slope.
Progress: on_progress(n) after each portrait stroke and after each name character, n = 1 … job['total'] — what the
  HMI expects on /write_progress (INTEGRATION.md §2-2). CLI and node share Writer.plan_portrait and RealIO. run() is the old per-stroke helper.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import math
import os
import sys
import tempfile
from pathlib import Path

import time

import fsm_core as F
import path_planner as planner

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import workspace_lib as W  # noqa: E402
import write_text as T  # noqa: E402

CONFIG = HERE.parent / 'config'
RESAMPLE_MM = 1.05     # 그림 획 점 간격 (12/16: 2.0 → 1.05, 눈·코처럼 짧은 획이 직선으로 펴짐). 1 mm보다 좁으면 movesx 등속 거부 (write_text MIN_SEG_MM)
MAX_PTS = 90           # points per movesx (write_text warns above 100)
EPS = 1e-6


def check_job(job, ws):
    """Refuse a job that does not fit the calibrated paper (wrong paper size or points outside the writing area)."""
    w = ws['workspace']
    (pw, ph), m = w['size_mm'], w['margin_mm']
    jp = job.get('paper') or {}
    if abs(jp.get('w', pw) - pw) > 0.5 or abs(jp.get('h', ph) - ph) > 0.5:
        raise ValueError(f"작업 종이 {jp.get('w')}×{jp.get('h')} mm ≠ 보정한 종이 {pw}×{ph} mm")
    for k, st in enumerate(job['portrait']['strokes'], 1):
        for x, y, wmm in st:
            r = wmm / 2                                              # 먹 반폭까지 쓰기 영역 안이어야 함
            if not (m - EPS <= x - r and x + r <= pw - m + EPS and m - EPS <= y - r and y + r <= ph - m + EPS):
                raise ValueError(f'초상화 획 {k}의 점 ({x:.1f}, {y:.1f}, 굵기 {wmm} mm)이 여백에 닿음')
    for c in job['name']['cells']:
        if c['x'] < m - EPS or c['x'] + c['size'] > pw - m + EPS or c['y'] + T.INK_BOTTOM * c['size'] > ph - m + EPS:
            raise ValueError(f"이름 글자 '{c['ch']}'이 쓰기 영역 밖")


def split_long(st, n=MAX_PTS):
    """Cut a stroke into pieces of at most n points (consecutive pieces share their joint point)."""
    if len(st) <= n:
        return [st]
    return [st[i:i + n] for i in range(0, len(st) - 1, n - 1)]


def portrait_strokes(ws, job, press, resample=RESAMPLE_MM):
    """Portrait strokes in the base frame: [(x, y, z, press), ...] per stroke, plus the job stroke index of each."""
    flat = {**ws, 'pen_zero': None}
    ph = ws['workspace']['size_mm'][1]
    out, owner = [], []
    for k, st in enumerate(job['portrait']['strokes']):
        pts = []
        for x, y, wmm in st:
            bx, by = W.paper_to_base(ws, x, ph - y)                 # write_text: v up from the bottom edge
            pr = press(wmm)
            pts.append((bx, by, W.pen_z(flat, bx, by, pr), pr))
        if len(pts) < 2:
            continue
        if all(math.dist(p[:2], pts[0][:2]) < EPS for p in pts):
            pts = pts[:1]                                           # 점 (12/16): 긋지 않고 그 자리에서 눌렀다 들기
        elif resample > 0:
            length = sum(math.dist(p[:2], q[:2]) for p, q in zip(pts, pts[1:]))
            step = resample                                         # 긴 획은 점이 MAX_PTS를 넘지 않게 간격을 넓힘 (중간에 들지 않게),
            if resample >= T.MIN_SEG_MM:                            # 단 2 mm보다 넓히지는 않음 (더 길면 예전처럼 나눔)
                step = max(resample, min(2.0, length / (MAX_PTS - 2)))
            pts = T.resample(pts, step)
        for piece in split_long(pts):
            out.append(piece)
            owner.append(k)
    return out, owner


def name_strokes(ws, job, glyphs, press, resample=1.5):
    """Name strokes via write_text.plan_text with the job's cells → (strokes, character index of each stroke)."""
    ph = ws['workspace']['size_mm'][1]
    out, owner = [], []
    for i, c in enumerate(job['name']['cells']):
        sts = T.plan_text(ws, glyphs, c['ch'], c['size'], 0, 0, press=press,
                          places=[(c['ch'], c['x'], ph - c['y'], c['size'])])
        for st in sts:
            st = T.resample(st, resample) if resample > 0 else st
            out.extend(split_long(st))
            owner.extend([i] * len(split_long(st)))
    return out, owner


def plan(job, ws, cfg, glyphs=None, depth_min=0.0, depth_max=None, resample=RESAMPLE_MM, start_slope=0.5, end_hold=0.8,
         end='needle', needle_mm=8.0, line_depth_min=None, extra_depth_mm=0., cap_extra=False):
    """→ list of steps (stroke, progress_after or None, end_up). progress_after = n to publish after the stroke.
    line_depth_min: 그림 선만의 최소 깊이 [mm] (12/17, options.json portrait_depth_min). None = depth_min. 이름 글자는 depth_min."""
    check_job(job, ws)
    pz = ws['pen_zero']
    dlim = pz.get('max_depth_mm', cfg['zero']['max_depth_mm'])
    dmax = dlim if depth_max is None else depth_max
    if not 0 <= depth_min <= dmax <= dlim + 1e-9:
        raise ValueError(f'깊이 {depth_min}~{dmax} mm가 올바르지 않음 (0점 기준, 한계 {dlim} mm)')
    line_min = min(dmax, depth_min if line_depth_min is None else max(depth_min, line_depth_min))
    lut_path = W.lut_path(cfg, ws)                 # 지금 붓펜 종류의 측정표 (12/18)
    lp = Path(lut_path) if lut_path and Path(lut_path).is_absolute() else T.ROOT / (lut_path or '')
    if lut_path and lut_path != 'none' and lp.exists():
        lut = json.loads(lp.read_text())['h']
        press_mm = T.lut_press(lut, pz['offset_mm'], line_min, dmax, mm_per_unit=1.0)
        press_name = T.lut_press(lut, pz['offset_mm'], depth_min, dmax)
    else:                                                       # no LUT: depth linear in width (0.5 → 2.0 mm)
        pmin, pmax = pz['offset_mm'] + line_min, pz['offset_mm'] + dmax
        press_mm = lambda w: T.press_of(w - 0.5, pmin, pmax, 1.5)
        press_name = None
    if not math.isfinite(extra_depth_mm) or extra_depth_mm < 0:
        raise ValueError('추가 깊이는 0 이상의 유한한 값이어야 합니다')
    limit = min(pz['offset_mm'] + dmax, pz.get('max_press_mm', math.inf))

    def portrait_press(width):
        base = press_mm(width)
        press = base + extra_depth_mm
        if cap_extra and base <= limit:
            press = min(press, limit)
        if extra_depth_mm and press > limit + EPS:
            raise ValueError(f'추가 깊이 적용 시 깊이 한계 초과 ({press - pz["offset_mm"]:.3f} mm)')
        return press

    p_strokes, p_owner = portrait_strokes(ws, job, portrait_press, resample)
    names = job['name']['cells']
    glyphs = glyphs if glyphs is not None else (T.load_glyphs() if names else {})
    missing = sorted({c['ch'] for c in names if c['ch'] not in glyphs})
    if missing:
        raise ValueError(f"글자 데이터에 없음: {' '.join(missing)}")
    if press_name is None:
        pmin, pmax = pz['offset_mm'] + depth_min, pz['offset_mm'] + dmax
        press_name = lambda w, *_: T.press_of(w, pmin, pmax, 110.0)
    n_strokes, n_owner = name_strokes(ws, job, glyphs, press_name)
    if start_slope > 0:
        p_strokes = [T.start_slope(s, pz['offset_mm'], start_slope) for s in p_strokes]
    end_up = [False] * len(n_strokes)
    for k, s in enumerate(n_strokes):                           # 이름 세로획 끝처리 (12/15 D2 → D1 기본, write_text와 같음)
        if not T.vertical_stroke(s, ws):
            continue
        if end == 'needle':
            n_strokes[k] = T.needle_end(s, pz['offset_mm'], needle_mm)
        elif end == 'hold' and end_hold > 0:
            n_strokes[k], end_up[k] = T.hold_end(s, pz['offset_mm'], end_hold), True
    if start_slope > 0:
        n_strokes = [T.start_slope(s, pz['offset_mm'], start_slope) for s in n_strokes]
    steps = []
    n_portrait = len(job['portrait']['strokes'])
    for j, (s, k) in enumerate(zip(p_strokes, p_owner)):
        last = j + 1 == len(p_owner) or p_owner[j + 1] != k
        steps.append((s, k + 1 if last else None, False))
    for j, (s, i) in enumerate(zip(n_strokes, n_owner)):
        last = j + 1 == len(n_owner) or n_owner[j + 1] != i
        steps.append((s, n_portrait + i + 1 if last else None, end_up[j]))
    return steps


def _smooth(pts, per=4, most=12):
    """점이 몇 개뿐인 짧은 획(눈동자 고리 등)을 로봇이 잇는 것처럼 곡선으로 (화면용). 곧게 이으면 각져 보이고 안광이 덮인다 (12/17)"""
    import numpy as np
    q = np.array(pts, float)
    d = np.linalg.norm(np.diff(q[:, :2], axis=0), axis=1)
    if not 3 <= len(q) <= most or (d < 1e-6).any():
        return pts
    from scipy.interpolate import CubicSpline
    l = np.r_[0, np.cumsum(d)]
    t = np.interp(np.arange((len(q) - 1) * per + 1) / per, np.arange(len(q)), l)
    z = CubicSpline(l, q[:, :2])(t)
    return [[round(float(x), 2), round(float(y), 2), round(float(w), 2)] for (x, y), w in zip(z, np.interp(t, l, q[:, 2]))]


def ink_preview(steps, ws, lut, offset, curve=False):
    """plan() 결과 → 종이에 남을 먹 (화면 미리보기용, 12/15 사용자: 미리보기와 실제가 다름).
    점마다 깊이 = press − 0점 → 붓펜 측정표(LUT)로 실제 먹 폭. 0점보다 얕으면(닿기 전·든 뒤) 폭 0.
    → 진행률 묶음 목록 [[stroke, ...], ...] (초상화 획 하나 = 묶음 하나, 이름 글자 하나 = 묶음 하나),
       stroke = [[x, y, width_mm], ...] 종이 mm, 왼쪽 위 원점 (job과 같은 좌표).
    curve: 점이 적은 획을 로봇이 그리는 곡선대로 잘게 나눔 (초상화 화면)"""
    import numpy as np
    d = [p['depth_mm'] for p in lut]
    wd = list(np.maximum.accumulate([p['width_mm'] for p in lut]))
    ph = ws['workspace']['size_mm'][1]
    groups, cur = [], []
    for st, done_n, _ in steps:
        pts = []
        for p in st:
            depth = p[3] - offset
            u, v = W.base_to_paper(ws, p[0], p[1])
            w = float(np.interp(depth, d, wd)) if depth > EPS else 0.0
            pts.append([round(u, 2), round(ph - v, 2), round(w, 2)])
        if len(pts) == 1:
            pts.append(list(pts[0]))                            # 점: 화면은 길이 0 선(둥근 끝)으로 그림
        cur.append(_smooth(pts) if curve else pts)
        if done_n is not None:
            groups.append(cur)
            cur = []
    if cur:
        if groups:
            groups[-1].extend(cur)
        else:
            groups.append(cur)
    return groups


def run(robot, steps, ws, speed=6.0, acc=100.0, approach_speed=10.0, approach_acc=30.0, lead=0.5, land=0.5,
        safe=5.0, on_progress=None, should_stop=None, text_speed=None, n_draw=None):
    """Execute planned steps like write_text (travel → down to entry → spline through the stroke → up).
    should_stop(): return True to abandon the remaining strokes (stop button / error). Returns True if all ran."""
    flat = {**ws, 'pen_zero': None}
    ink_z = lambda x, y: W.pen_z(flat, x, y, ws['pen_zero']['offset_mm'])
    drawn = 0
    for st, done_n, up_end in steps:
        v = text_speed if text_speed and n_draw is not None and drawn >= n_draw else speed      # 이름 글자는 글씨 속도
        drawn = done_n or drawn
        if should_stop and should_stop():
            return False
        entry, pts, exit_ = T.stroke_path(st, lead, land, ink_z=ink_z, exit_lead=0.0 if up_end else None)
        robot.travel(entry[0], entry[1], entry[2] + safe)
        robot.line(*entry, vel=approach_speed, acc=approach_acc)
        if len(pts) == 1:                                       # 점: 수직으로 눌렀다 듦
            robot.line(*pts[0], vel=approach_speed, acc=approach_acc)
        else:
            robot.spline(pts + [exit_], vel=v, acc=acc, const_vel=True)
        robot.line(exit_[0], exit_[1], exit_[2] + safe, vel=approach_speed, acc=approach_acc)
        if done_n is not None and on_progress:
            on_progress(done_n)
    return True


def batch_counts(paths, writer):
    """Predict RealIO.write_joined batches without initializing ROS."""
    import time_model
    i = batches = singles = 0
    while i < len(paths):
        n = 0
        if writer.PORTRAIT_JOIN:
            up, travel, _ = paths[i].air
            n, _ = time_model.joined_seconds(paths[i:], up, travel, lambda st: st.speed or writer.SPEED)
        if n:
            batches += 1
        else:
            singles += 1
        i += n or 1
    return batches, singles


def execute(io, drawing, check, progress):
    """Same joining and fallback rules as HanseokFSM._write, without pickup or return."""
    join = io.join_for('portrait')
    smooth = io.smooth_for('portrait')
    if (io.writer.PORTRAIT_JOIN and not join) or (io.writer.PORTRAIT_SMOOTH and not smooth):
        raise RuntimeError('설정된 연속 이동을 지원하지 않는 래퍼입니다. 실행을 중단합니다.')
    paths, marks = [], {}
    for index, (_, strokes) in enumerate(drawing.chars):
        paths.extend(strokes)
        marks[len(paths)] = drawing.mark(index)
    i = 0

    def done():
        nonlocal i
        i += 1
        if i in marks:
            progress(marks[i])

    previous = None
    while i < len(paths):
        check()
        if join:
            before = i
            n, previous = io.write_joined(paths[i:], check, done, previous=previous)
            if i - before != n:
                raise RuntimeError('연속 이동 완료 획 수 불일치')
            if n:
                continue
        stroke = paths[i]
        if smooth or join:
            io.write_stroke(stroke, check, previous=previous, lift=i == len(paths) - 1)
            previous = stroke
        else:
            io.write_stroke(stroke, check)
        done()


def plan_id(drawing):
    # Include calibrated coordinates and original progress boundaries.
    data = json.dumps([drawing.chars, drawing.marks], allow_nan=False, separators=(',', ':'))
    return hashlib.sha256(data.encode()).hexdigest()


def resume_plan(drawing, record):
    """Keep original marks, including any split strokes, and retry the unfinished group."""
    if record['plan'] != plan_id(drawing):
        raise ValueError('경로 또는 보정이 중단 당시와 다름')
    index = record['completed_groups']
    if type(index) is not int or not 0 <= index < len(drawing.chars):
        raise ValueError('재개할 획이 없음')
    marks = [drawing.mark(i) for i in range(index, len(drawing.chars))]
    return F.Plan(drawing.text, drawing.chars[index:], marks, drawing.kind)


def save_progress(folder, signature, completed, extra_depth_mm=0., cap_extra=False):
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=folder, prefix='portrait-', suffix='.json', delete=False) as f:
        json.dump(dict(plan=signature, completed_groups=completed, extra_depth_mm=extra_depth_mm, cap_extra=cap_extra), f)
    return Path(f.name)


def lift_after_press(io):
    """Only after a confirmed stop during drawing. No return, homing or retry."""
    import pen_state
    r, w = io.r, io.writer
    if r.D.get_robot_state() != 1 or r.D.check_motion() != 0 or io.authority_fault():
        return False
    if r._gap is None or pen_state.from_gap(r._gap.read(), r._pen_range) != 'held':
        return False
    first = r.current()
    time.sleep(.05)
    x, y, z = r.current()
    if not math.dist(first, (x, y, z)) <= .1:
        return False
    u, v = W.base_to_paper(w.ws, x, y)
    left, bottom, right, top = W.writing_area(w.ws)
    ink = w.ink_z(x, y)
    if not (left <= u <= right and bottom <= v <= top and ink - w.dmax - .05 <= z < ink + w.safe):
        return False
    if r.D.get_robot_state() != 1 or r.D.check_motion() != 0 or io.authority_fault():
        return False
    target = ink + w.safe
    if r.line(x, y, target, vel=10., acc=30.) != 0:
        raise RuntimeError('수직 들기 명령 실패')
    if not math.dist(r.current(), (x, y, target)) <= r.AIR_ARRIVE_MM:
        raise RuntimeError('수직 들기 도착 미확인')
    return True


def handle_stop(io, error, lift):
    try:
        stopped = io.stop_motion()
        if (stopped and lift and isinstance(error, F.RobotFault)
                and error.code == 'E5' and error.can_move and lift_after_press(io)):
            print('과압 정지 후 수직 들기 확인', flush=True)
    except Exception as exc:
        print(f'정지 또는 들기 확인 실패: {exc}', file=sys.stderr)


def run_cli(writer, drawing, hover, *, signature=None, completed=0, lift=False, extra_depth_mm=0., cap_extra=False):
    from real_io import RealIO
    from types import SimpleNamespace

    io = RealIO()
    io.writer = writer
    io.force_guard = (writer.FORCE_LIMIT, float((writer.cfg.get('force_guard') or {}).get('hold_s', .1)))
    # As in write_text_tilt.write_joined, use the CLI robot's stop service and pen monitor.
    robot = T.open_robot(SimpleNamespace(ori=writer.grip['ori'], hover_mm=hover), writer.cfg, 'hanseokbot_portrait')
    last_check = 0.

    def progress(n):
        nonlocal completed
        completed += 1
        print(f'  진행 {n}/{drawing.total}', flush=True)

    def check():
        nonlocal last_check
        if hover < 5 and time.monotonic() - last_check >= .1:
            last_check = time.monotonic()
            robot.pen_check('초상화 그리는 중')

    try:
        io.r = robot
        io.stop_motion = robot.stop_motion
        if writer.PORTRAIT_JOIN and not io.join_for('portrait'):
            raise SystemExit('획 잇기 지원 래퍼가 필요합니다')
        if writer.PORTRAIT_SMOOTH and not io.smooth_for('portrait'):
            raise SystemExit('부드러운 공중 이동 지원 래퍼가 필요합니다')
        io._ratio = None if writer.PORTRAIT_JOIN else 100
        drawing_now = False
        try:
            robot.home()
            io._sol_home = True
            drawing_now = True
            execute(io, drawing, check, progress)
            drawing_now = False
            robot.home()
        except BaseException as error:
            handle_stop(io, error, drawing_now and lift and not hover)
            if signature and not hover:
                print(f'완료 묶음 {completed}개. 중단된 획은 처음부터 다시 그립니다.', flush=True)
                try:
                    path = save_progress(CONFIG.parent / 'logs', signature, completed, extra_depth_mm, cap_extra)
                    print(f'재개 기록 {path}', flush=True)
                except OSError as exc:
                    print(f'재개 기록 저장 실패: {exc}', file=sys.stderr)
            raise
    finally:
        robot.close()
    print('완료')


def check_other_cli():
    """Also catch a running copy started before the CLI acquired a lock."""
    for proc in Path('/proc').glob('[0-9]*'):
        if proc.name == str(os.getpid()):
            continue
        try:
            cmd = (proc / 'cmdline').read_bytes().split(b'\0')
        except OSError:
            continue
        if (len(cmd) > 1 and os.path.basename(cmd[0]).startswith(b'python')
                and os.path.basename(cmd[1]) == b'draw_portrait.py' and b'--plan' not in cmd):
            raise SystemExit(f'초상화 실행 중(PID {proc.name}) — 중복 실행하지 않습니다.')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('job', help='초상화 작업 JSON (hmi/portraits/…json)')
    ap.add_argument('--plan', action='store_true', help='로봇을 움직이지 않고 계획만 출력')
    ap.add_argument('--hover-mm', type=float, default=0.0, help='모든 점을 이만큼 위로 (허공 시험)')
    ap.add_argument('--speed', type=float, help='그림 획 속도 [mm/s] (기본 config/options.json portrait_speed, 비었으면 speed)')
    ap.add_argument('--depth-min', type=float, default=0.0)
    ap.add_argument('--depth-max', type=float, help='가장 굵은 선 깊이 [mm, 0점 기준] (기본 zero.max_depth_mm)')
    ap.add_argument('--resample', type=float, default=RESAMPLE_MM, help='초상화 획 점 간격 [mm] (기본 %(default)s)')
    ap.add_argument('--cap-extra', action='store_true', help='추가 깊이만 설정 한계까지 제한')
    ap.add_argument('--extra-depth-mm', type=float, default=None, help='그림 획만 시작 경사 적용 전에 깊이 추가 (mm)')
    ap.add_argument('--resume', type=Path, help='중단 기록으로 미완료 획부터 재계획 (일부 그린 획은 겹칠 수 있음)')
    ap.add_argument('--lift-on-press', action='store_true', help='과압 정지 확인 후 조건부 수직 들기 (실기 미검증)')
    a = ap.parse_args()
    import options_lib
    import time_model
    cfg, ws = planner.load_setup()
    if not ws.get('workspace') or not ws.get('pen_zero') or (ws.get('pen') or {}).get('length_mm') is None:
        ap.error('workspace.json에 workspace/pen/pen_zero가 없습니다')
    if not math.isfinite(a.hover_mm) or a.hover_mm < 0 or not math.isfinite(a.resample):
        ap.error('허공 높이와 점 간격을 확인하세요')
    opts = planner.load_opts()
    if a.speed is not None:
        value, error = options_lib.check('portrait_speed', a.speed)
        if error:
            ap.error(error)
        opts['portrait_speed'] = value
    job = json.loads(Path(a.job).read_text(encoding='utf-8'))
    try:
        writer = planner.Writer(cfg, ws, opts=opts)
        writer.advance_pad = False
        drawing = writer.plan_portrait(job, depth_min=a.depth_min, depth_max=a.depth_max, resample=a.resample)
        signature = plan_id(drawing)
        completed = 0
        record = json.loads(a.resume.read_text()) if a.resume else {}
        if not isinstance(record, dict):
            raise ValueError('재개 기록 형식 오류')
        if a.resume:
            drawing = resume_plan(drawing, record)
            completed = record['completed_groups']
            print(f'재개 {drawing.mark(0)}/{drawing.total}부터 (미완료 획 전체 재시도)')
        extra = record.get('extra_depth_mm', 0.) if a.extra_depth_mm is None else a.extra_depth_mm
        if type(extra) not in (int, float):
            raise ValueError('추가 깊이 형식 오류')
        cap_extra = a.cap_extra or (a.extra_depth_mm is None and record.get('cap_extra') is True)
        if extra:
            adjusted = writer.plan_portrait(job, depth_min=a.depth_min, depth_max=a.depth_max,
                                            resample=a.resample, extra_depth_mm=extra, cap_extra=cap_extra)
            if adjusted.marks[completed:] != drawing.marks or len(adjusted.chars) - completed != len(drawing.chars):
                raise ValueError('추가 깊이 적용 후 획 구성 변경')
            if cap_extra:
                print('추가 깊이는 보정된 깊이 한계까지만 적용')
            print(f'그림 추가 깊이 {extra:g} mm (시작 경사 유지)')
            drawing.chars = adjusted.chars[completed:]
    except (F.Reject, F.RobotFault, ValueError, KeyError, TypeError, OSError, OverflowError) as e:
        raise SystemExit(f'계획 실패: {e}')
    if a.hover_mm:
        # Shift the complete trajectory, including approach and exit, above the paper.
        def up(p):
            return p[0], p[1], p[2] + a.hover_mm
        for _, strokes in drawing.chars:
            for i, st in enumerate(strokes):
                raised = planner.SpeedPath((up(st[0]), list(map(up, st[1])), up(st[2])))
                raised.speed, raised.air = st.speed, st.air
                strokes[i] = raised
        print(f'허공 시험: 모든 점을 {a.hover_mm:g} mm 위로')
    paths = [s for _, group in drawing.chars for s in group]
    batches, singles = batch_counts(paths, writer)
    print(f'전체 초상화 {len(job["portrait"]["strokes"])}획 · 이름 {len(job["name"]["cells"])}자 · '
          f'그림 {writer.PORTRAIT_SPEED:g} mm/s · 공중 {writer.PORTRAIT_AIR[1]:g} mm/s')
    print(f'획 잇기 {writer.PORTRAIT_JOIN} · 부드러운 이동 {writer.PORTRAIT_SMOOTH} · '
          f'연속 {len(paths)-singles}획/{batches}묶음 · 개별 {singles}획 · 예상 {time_model.portrait_seconds(paths, writer)/60:.1f}분')
    if not a.plan:
        with Path(__file__).open('rb') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise SystemExit('다른 초상화 작업이 실행 중입니다')
            check_other_cli()
            run_cli(writer, drawing, a.hover_mm, signature=signature, completed=completed,
                    lift=a.lift_on_press, extra_depth_mm=extra, cap_extra=cap_extra)


if __name__ == '__main__':
    main()
