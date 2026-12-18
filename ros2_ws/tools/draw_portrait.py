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
  HMI expects on /write_progress (INTEGRATION.md §2-2). plan() and run() are what a ROS node would call.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import yaml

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
         end='needle', needle_mm=8.0, line_depth_min=None):
    """→ list of steps (stroke, progress_after or None, end_up). progress_after = n to publish after the stroke.
    line_depth_min: 그림 선만의 최소 깊이 [mm] (12/17, options.json portrait_depth_min). None = depth_min. 이름 글자는 depth_min."""
    check_job(job, ws)
    pz = ws['pen_zero']
    dlim = pz.get('max_depth_mm', cfg['zero']['max_depth_mm'])
    dmax = dlim if depth_max is None else depth_max
    if not 0 <= depth_min <= dmax <= dlim + 1e-9:
        raise ValueError(f'깊이 {depth_min}~{dmax} mm가 올바르지 않음 (0점 기준, 한계 {dlim} mm)')
    line_min = min(dmax, depth_min if line_depth_min is None else max(depth_min, line_depth_min))
    lut_path = (cfg.get('writing') or {}).get('lut')
    lp = Path(lut_path) if lut_path and Path(lut_path).is_absolute() else T.ROOT / (lut_path or '')
    if lut_path and lut_path != 'none' and lp.exists():
        lut = json.loads(lp.read_text())['h']
        press_mm = T.lut_press(lut, pz['offset_mm'], line_min, dmax, mm_per_unit=1.0)
        press_name = T.lut_press(lut, pz['offset_mm'], depth_min, dmax)
    else:                                                       # no LUT: depth linear in width (0.5 → 2.0 mm)
        pmin, pmax = pz['offset_mm'] + line_min, pz['offset_mm'] + dmax
        press_mm = lambda w: T.press_of(w - 0.5, pmin, pmax, 1.5)
        press_name = None
    p_strokes, p_owner = portrait_strokes(ws, job, press_mm, resample)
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


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('job', help='초상화 작업 JSON (hmi/portraits/…json)')
    ap.add_argument('--plan', action='store_true', help='로봇을 움직이지 않고 계획만 출력')
    ap.add_argument('--hover-mm', type=float, default=0.0, help='모든 점을 이만큼 위로 (허공 시험)')
    ap.add_argument('--speed', type=float, help='그림 획 속도 [mm/s] (기본 config/options.json portrait_speed, 비었으면 speed)')
    ap.add_argument('--depth-min', type=float, default=0.0)
    ap.add_argument('--depth-max', type=float, help='가장 굵은 선 깊이 [mm, 0점 기준] (기본 zero.max_depth_mm)')
    ap.add_argument('--vertical', action='store_true', help='예전 수직 잡기 (기본: 기울여 잡기, 노드·write_text와 같음)')
    ap.add_argument('--resample', type=float, default=RESAMPLE_MM, help='초상화 획 점 간격 [mm] (기본 %(default)s)')
    a = ap.parse_args()
    cfg = yaml.safe_load((CONFIG / 'robot.yaml').read_text())
    ws = W.load(CONFIG / 'workspace.json')
    if not ws.get('workspace') or not ws.get('pen_zero') or (ws.get('pen') or {}).get('length_mm') is None:
        raise SystemExit('workspace.json에 workspace/pen/pen_zero가 없음: calibrate.py workspace → pen → zero 먼저')
    # 붓펜을 잡은 방식(기본 기울여 잡기)의 붓펜 길이·자세로 계산 (12/18 실기: 빠져 있어서 예전 수직 잡기로 움직임)
    ws, grip, _length, msgs = W.setup_grip(ws, cfg, a.vertical)
    for m in msgs:
        print(m)
    job = json.loads(Path(a.job).read_text(encoding='utf-8'))
    try:
        steps = plan(job, ws, cfg, depth_min=a.depth_min, depth_max=a.depth_max, resample=a.resample)
    except (ValueError, KeyError) as e:
        raise SystemExit(f'계획 실패: {e}')
    st = job.get('stats', {})
    n_pts = sum(len(s) for s, _, _ in steps)
    print(f"초상화 획 {len(job['portrait']['strokes'])}개 + 이름 '{job['name']['text']}' "
          f"{len(job['name']['cells'])}자 → movesx {len(steps)}번, 점 {n_pts}개, 진행률 끝 {job['total']}"
          + (f", 화면 추정 {st['est_time_s'] / 60:.1f}분" if 'est_time_s' in st else ''))
    if a.hover_mm:
        steps = [([(x, y, z + a.hover_mm, p) for x, y, z, p in s], n, u) for s, n, u in steps]
        print(f'허공 시험: 모든 점을 {a.hover_mm:g} mm 위로')
    if a.plan:
        return
    from dsr_robot import Robot
    r = Robot({**cfg['robot'], 'orientation': grip['ori']}, 'hanseokbot_portrait', tcps=cfg.get('tcps'))
    try:
        r.home()
        import options_lib
        o = options_lib.load_options()
        ok = run(r, steps, ws, speed=a.speed or o['portrait_speed'] or o['speed'], text_speed=o['speed'],
                 n_draw=len(job['portrait']['strokes']), safe=cfg['robot']['safe_height'],
                 on_progress=lambda n: print(f'  진행 {n}/{job["total"]}'))
        r.home()
        print('완료' if ok else '중단')
    finally:
        r.end()


if __name__ == '__main__':
    main()
