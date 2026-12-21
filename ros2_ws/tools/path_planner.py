"""path_planner.py — 글씨·초상화 경로 계산 (로봇 없이 시험 가능). robot_io.py에서 나눔 (2026-12-18 리팩토링, 동작 같음).

  load_setup / load_opts   robot.yaml·workspace.json·options.json 읽기
  Writer                   글자 데이터 + 보정값 + 측정표 → 획마다 3D 경로(Plan), 화면 미리보기·획 시간
쓰는 곳: real_io.RealIO(로봇 노드), hmi/portrait.py·server.py(미리보기), time_model.py
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import fsm_core as F

HERE = Path(__file__).resolve().parent
CONFIG = HERE.parent / 'config'
ROOT = HERE.parents[1]


# ---------------------------------------------------------------- 경로 계산 (로봇 없이 시험 가능)

def load_setup():
    import yaml
    import workspace_lib as W
    cfg = yaml.safe_load((CONFIG / 'robot.yaml').read_text())
    ws = W.load(CONFIG / 'workspace.json')
    return cfg, ws


def load_opts(log=print):
    """글씨 옵션 config/options.json (options_lib, PyQt 관리자 '작업면·설정'에서 고침). write_text와 같은 값."""
    import options_lib as O
    return O.load_options(warn=log)


class SpeedPath(tuple):
    """(진입, 점들, 이탈) + 이 획만의 속도 [mm/s], 이 획으로 오는 공중 이동 (드는 높이, 속도, 가속) (붓 초상화, 12/16)"""
    speed = None
    air = None


def bend_radius(pts):
    """획이 휜 정도: 이웃한 세 점을 지나는 원의 반지름 [mm] 가운데 작은 쪽 10% 값. 점이 3개 미만이거나 곧으면 inf.
    점 하나의 흔들림에 전체가 느려지지 않게 최솟값 대신 10%를 쓴다 (짧은 획에서는 최솟값과 거의 같음)."""
    out = []
    for a, b, c in zip(pts, pts[1:], pts[2:]):
        area2 = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
        prod = math.dist(a[:2], b[:2]) * math.dist(b[:2], c[:2]) * math.dist(a[:2], c[:2])
        out.append(prod / (2 * area2) if area2 > 1e-9 else math.inf)
    return sorted(out)[len(out) // 10] if out else math.inf


class Writer:
    """write_text.py main()의 기본 경로 계산을 글자 단위로 나눠서 한다 (진행률을 글자마다 보내려고).
    값은 write_text CLI 기본값과 같다: 붓펜 기울여 잡기(robot.yaml tilt_grip, 12/15 #25), 속도 6 mm/s, 가속 100,
    재분할 1.5 mm, 세로획 끝처리 needle 8 mm(D1, 12/15 기본; 예전 D2 hold 0.8), 시작 경사 0.5(→ 닿기 0.5 mm), lead 0.5 mm, 역입 끔, 측정표 robot.yaml
    writing.lut, 가운데 정렬, 최대 깊이 = 0점 max_depth_mm, 길들이기 선은 쓰기 영역 안(place_warmup), 여백 침범
    검사(ink_outside, 12/15 #24). 바꾸면 write_text도 같이 (tests/test_robot_io.py가 비교)."""

    # 아래 클래스 값 = write_text CLI 기본값(tests가 비교). 실제로 쓰는 값은 __init__에서 options.json으로 덮는다 (12/15)
    SPEED, ACC = 6.0, 100.0
    APPROACH = (10.0, 30.0)
    LEAD, LAND, RESAMPLE, SLOPE = 0.5, 0.5, 1.5, 0.5
    END = 'needle'                    # 세로획 끝처리 방식 (12/15 D2 → D1 기본, write_text --end 기본)
    NEEDLE = 8.0                      # D1 현침 길이 [mm] (write_text --needle-mm 기본)
    END_HOLD = 0.8                    # D2 수로 K (12/14 #19, write_text --end-hold 기본, END='hold'일 때). 0 = 끔
    WARM = dict(length=20.0, top_mm=None, n=1, depth=1.6)   # top_mm None = 쓰기 영역 안 위/아래 가장자리 (12/15)

    advance_pad = True                # 연습지 줄을 씀. 웹 서버의 미리보기·시간 계산은 False (실제로 긋지 않으므로 줄을 넘기지 않음)

    def __init__(self, cfg, ws, glyphs=None, opts=None):
        """opts: options_lib 값 (None = 기본값 = write_text CLI 기본값). 노드는 load_opts()로 options.json을 넘긴다.
        노드가 쓰는 옵션: speed acc depth_min depth_max lead_mm lift_mm start_slope end needle_mm end_hold resample cell_mm warmup_depth.
        warmup(길들이기 선 켜기)은 options.json warmup을 따름 (12/15 사용자 결정으로 기본 끔 — 쓰기 전 한일자 선 안 그음.
        켜면 쓰기 영역 안에 자리가 있을 때만), vertical(잡는 방식)은
        노드가 켜질 때 정해져 바꾸려면 노드를 다시 켜야 함."""
        import options_lib as O
        import write_text as WT
        import workspace_lib as W
        self.WT, self.W = WT, W
        self.cfg = cfg
        o = {**O.defaults(), **(opts or {})}
        self.opts = o
        self.SPEED, self.ACC = float(o['speed']), float(o['acc'])
        self.PORTRAIT_SPEED = float(o['portrait_speed'] or self.SPEED)     # 그림 획만, 이름 글자는 SPEED (12/16)
        self.SIDE_ACC = o['portrait_side_acc']             # 그림 곡선 옆 가속 한계 [mm/s²], None = 끔
        self.FORCE_LIMIT = float(o['force_limit'])         # 과도한 누름 한계 [N] (E5)
        self.LINE_DEPTH = float(o['portrait_depth_min'])   # 그림 선만의 최소 깊이 [mm]
        self.PORTRAIT_SMOOTH = bool(o['portrait_smooth_air'])
        self.LEAD, self.RESAMPLE = float(o['lead_mm']), float(o['resample'])
        self.SLOPE, self.END_HOLD = float(o['start_slope']), float(o['end_hold'])
        self.END, self.NEEDLE = str(o['end']), float(o['needle_mm'])
        self.CURVE_K = float(o.get('curve_k', 0.0))       # 곡선 누름 줄이기 (12/15, write_text --curve-k)
        self.RING_SLOPE = float(o.get('ring_slope', 1.0))  # 닫힌 획(ㅇ) 시작 깊이 경사 (12/15, write_text --ring-slope)
        # write_text: 시작 경사가 있으면 닿기(진입·이탈점 = 첫 먹 높이 위 0.5 mm), 없으면 획 첫·끝 점 위 lift_mm
        self.LAND = self.__class__.LAND if self.SLOPE > 0 else float(o['lift_mm'])
        self.WARM = {**self.__class__.WARM, 'depth': float(o['warmup_depth'])}
        self.WARM_ON = bool(o['warmup'])                       # 길들이기 선 (options.json warmup, 기본 끔 12/15)
        if not ws.get('workspace') or not ws.get('pen_zero'):
            raise F.RobotFault('E11', 'workspace.json에 workspace/pen_zero 없음: calibrate.py workspace → zero')
        if (ws.get('pen') or {}).get('length_mm') is None:
            raise F.RobotFault('E11', '붓펜 길이 없음: calibrate.py pen')
        try:                                                   # 붓펜 잡는 방식 (write_text main과 같음)
            ws, self.grip, self.pen_len, self.grip_msgs = W.setup_grip(ws, cfg)
        except ValueError as e:
            raise F.RobotFault('E11', f'붓펜 잡기 설정: {e}')
        self.ws = ws
        w = cfg.get('writing') or {}
        self.cell = float(o['cell_mm'] if o['cell_mm'] is not None else w.get('cell_mm', 25.0))
        self.line = self.cell * float(w.get('line_ratio', 1.15))
        pz = ws['pen_zero']
        self.offset = pz['offset_mm']
        dlim = pz.get('max_depth_mm', cfg['zero']['max_depth_mm'])
        dmax = dlim if o['depth_max'] is None else float(o['depth_max'])
        dmin = float(o['depth_min'])
        if not 0 <= dmin <= dmax <= dlim + 1e-9:                # write_text main과 같은 검사
            raise F.RobotFault('E11', f'깊이 {dmin}~{dmax} mm가 올바르지 않음 (0점 기준, 한계 {dlim} mm): options.json 확인')
        self.dmax = dlim                                       # E12 깊이 한계 검사는 측정 한계로
        self.pmin, self.pmax = self.offset + dmin, self.offset + dmax
        self.glyphs = glyphs if glyphs is not None else WT.load_glyphs()
        self.press = self.lut_rows = None
        lut = W.lut_path(cfg, ws)                              # 지금 붓펜 종류의 측정표 (12/18)
        if lut and lut != 'none':
            lp = Path(lut) if Path(lut).is_absolute() else ROOT / lut
            self.lut_rows = json.loads(lp.read_text())['h']
            self.press = WT.lut_press(self.lut_rows, self.offset, dmin, dmax, None)
        flat = {**ws, 'pen_zero': None}
        self.ink_z = lambda x, y: W.pen_z(flat, x, y, self.offset)     # 붓 끝이 첫 먹 높이일 때 TCP z
        self.safe = cfg['robot']['safe_height']
        up = o['portrait_air_up_mm']
        self.PORTRAIT_AIR = (float(self.safe if up is None else up), float(o['portrait_air_speed']), float(o['portrait_air_acc']))
        self.PORTRAIT_JOIN = bool(o['portrait_join'])      # 그림 획 멈춤 없이 잇기 (속도·높이는 PORTRAIT_AIR)
        self.JOIN = bool(o['text_join'])                   # 글씨 획 멈춤 없이 잇기 (12/16, join_path.py)
        self.JOIN_SPEED, self.JOIN_UP = float(o['text_join_speed']), float(o['text_join_up_mm'])
        self._warm = []
        self.warm_note = ''

    def _proc(self, st):
        """획 점 가공 (write_text main 순서): 재분할 → 세로획 끝처리 → 시작 경사. → (점, 끝점 바로 위로 들지)"""
        st = self.WT.resample(st, self.RESAMPLE)
        up_end = False
        if self.END == 'needle' and self.WT.vertical_stroke(st, self.ws):   # D1 현침: 끝을 움직이며 천천히 들기
            st = self.WT.needle_end(st, self.offset, self.NEEDLE)
        elif self.END == 'hold' and self.END_HOLD > 0 and self.WT.vertical_stroke(st, self.ws):
            up_end = True                                      # D2: 끝 깊이 유지, 끝점 바로 위로 들기
            st = self.WT.hold_end(st, self.offset, self.END_HOLD)
        if self.CURVE_K > 0:
            st = self.WT.curve_ease(st, self.offset, self.CURVE_K)
        if self.SLOPE > 0:
            st = self.WT.start_slope(st, self.offset, self.WT.slope_for(st, self.SLOPE, self.RING_SLOPE))
        return st, up_end

    def _path(self, st, up_end=False):
        ink_z = self.ink_z if self.SLOPE > 0 else None          # write_text: 닿기(land)는 시작 경사가 있을 때만
        return self.WT.stroke_path(st, self.LEAD, self.LAND, ink_z=ink_z, exit_lead=0.0 if up_end else None)

    def plan(self, text) -> F.Plan:
        missing = sorted({c for c in text if c != ' ' and c not in self.glyphs})
        if missing:
            raise F.Reject(f"글자 데이터 없음 {' '.join(missing)}")
        try:
            places, _ = self.WT.center_places(self.ws, text, self.cell, self.line)
        except ValueError as e:
            raise F.Reject(str(e))
        raw, chars = [], []
        for ch, u, v, size in places:
            if ch == ' ':
                continue
            strokes = self.WT.plan_text(self.ws, self.glyphs, ch, self.cell, self.pmin, self.pmax, press=self.press,
                                        places=[(ch, u, v, size)])
            done = [self._proc(s) for s in strokes]
            raw += [s for s, _ in done]
            chars.append((ch, [self._path(s, up) for s, up in done]))
        d = self.WARM                                          # 길들이기 선: 쓰기 영역 안, 글자와 떨어진 곳 (12/15)
        try:
            if not self.WARM_ON:
                raise SystemExit('꺼짐 (options.json warmup)')
            warm = self._pad_warm(d)
            if warm is None:
                warm, top, gap = self.WT.place_warmup(self.ws, raw, self.offset + d['depth'], d['length'], d['n'], d['top_mm'])
                self.warm_note = f'길들이기 선: 종이 위 끝에서 {top:g} mm (글자까지 {gap:.1f} mm)'
        except SystemExit as e:
            warm, self.warm_note = None, f'길들이기 선 생략: {e}'
        bad = self.WT.ink_outside(self.ws, {'글자': raw, '길들이기 선': None if self.WT.load_pad(self.cfg) else warm},
                                  self.offset, self.lut_rows)
        if bad:                                                # 여백에는 붓펜이 닿으면 안 됨 (12/15 #24)
            n_, k_, u_, v_, o_ = bad[0]
            raise F.Reject(f'여백 침범 {len(bad)}점 ({n_} {k_}번째 획, 여백으로 {o_:.2f} mm)')
        for _, sts in chars:                                   # E12: 경로가 너무 깊으면 거절 (pen_z가 한계로 자르지만 이중 확인)
            for entry, pts, exit_ in sts:
                for x, y, z in pts:
                    if z < self.ink_z(x, y) - self.dmax - 0.05:
                        raise F.Reject(f'최대 깊이 {self.dmax} mm보다 깊은 점')
        self._warm = [self._path(s) for s in (warm or [])]
        return F.Plan(text, chars)

    def portrait_speed(self, pts):
        """그림 획 하나의 속도: 그림 속도, 옆 가속 한계가 있으면 √(한계 × 휜 반지름)까지 줄임.
        같은 곡선을 실기로 써 온 글씨 속도보다 느리게는 안 함."""
        v = self.PORTRAIT_SPEED
        if self.SIDE_ACC:
            r = bend_radius(pts)
            if math.isfinite(r):
                v = min(v, max(math.sqrt(self.SIDE_ACC * r), self.SPEED))
        return v

    def plan_portrait(self, job, *, depth_min=0., depth_max=None, resample=None, extra_depth_mm=0., cap_extra=False) -> F.Plan:
        """붓 초상화 (12/15 #27): draw_portrait.plan()을 기울여 잡은 붓펜 길이(self.ws)로 부르고, 진행률 묶음으로 나눈다.
        묶음 = draw_portrait가 진행률을 보내는 지점까지의 획들 (초상화 획 하나 = 조각 여러 개일 수 있음, 이름 글자 하나).
        경로는 draw_portrait.run과 같은 stroke_path(lead 0.5, land 0.5, 세로획이면 끝점 바로 위로)."""
        import draw_portrait as DP
        try:
            steps = DP.plan(job, self.ws, self.cfg, glyphs=self.glyphs, start_slope=self.SLOPE, end_hold=self.END_HOLD,
                            depth_min=depth_min, depth_max=depth_max, resample=DP.RESAMPLE_MM if resample is None else resample,
                            end=self.END, needle_mm=self.NEEDLE, line_depth_min=self.LINE_DEPTH, extra_depth_mm=extra_depth_mm, cap_extra=cap_extra)
        except (ValueError, KeyError, TypeError) as e:
            raise F.Reject(f'초상화 계획 실패: {e}')
        if not steps:
            raise F.Reject('초상화에 그릴 획이 없음')
        groups, marks, cur, raw = [], [], [], []
        n_draw = len(job['portrait']['strokes'])
        for st, done_n, up_end in steps:
            path = SpeedPath(self._path(st, up_end))
            if (marks[-1] if marks else 0) < n_draw:           # 아직 그림 (이름 글자는 글씨 속도)
                path.speed = self.portrait_speed(path[1])
            if self.PORTRAIT_SMOOTH or self.PORTRAIT_JOIN:
                path.air = self.PORTRAIT_AIR                   # 공중 이동은 이름 글자까지 같은 값
            cur.append(path)
            raw.append(st)
            if done_n is not None:
                groups.append((f'#{done_n}', cur))
                marks.append(int(done_n))
                cur = []
        if cur:                                                # 끝에 진행률 없는 조각이 남으면 마지막 묶음에 붙임
            if groups:
                groups[-1][1].extend(cur)
            else:
                groups.append(('#1', cur))
                marks.append(1)
        total = int(job.get('total') or marks[-1])
        if marks[-1] < total:
            marks[-1] = total                                  # 화면은 total까지 차야 완료로 봄
        for _, sts in groups:                                  # E12 이중 확인 (글씨와 같음)
            for entry, pts, exit_ in sts:
                for x, y, z in pts:
                    if z < self.ink_z(x, y) - self.dmax - 0.05:
                        raise F.Reject(f'최대 깊이 {self.dmax} mm보다 깊은 점')
        d = self.WARM                                          # 길들이기 선: 초상화·이름과 떨어진 쓰기 영역 안
        try:
            if not self.WARM_ON:
                raise SystemExit('꺼짐 (options.json warmup)')
            warm = self._pad_warm(d)
            if warm is None:
                warm, top, gap = self.WT.place_warmup(self.ws, raw, self.offset + d['depth'], d['length'], d['n'], d['top_mm'])
                if self.WT.ink_outside(self.ws, {'길들이기 선': warm}, self.offset, self.lut_rows):
                    raise SystemExit('여백에 닿음')
                self.warm_note = f'길들이기 선: 종이 위 끝에서 {top:g} mm (그림까지 {gap:.1f} mm)'
        except SystemExit as e:
            warm, self.warm_note = None, f'길들이기 선 생략: {e}'
        self._warm = [self._path(s) for s in (warm or [])]
        return F.Plan(job.get('name', {}).get('text', ''), groups, marks=marks, kind='portrait')

    def portrait_preview(self, job):
        """plan_portrait와 같은 계획으로 종이에 남을 먹 (draw_portrait.ink_preview). 화면 미리보기가 실제와 같게 (12/15)."""
        import draw_portrait as DP
        steps = DP.plan(job, self.ws, self.cfg, glyphs=self.glyphs, start_slope=self.SLOPE, end_hold=self.END_HOLD,
                        end=self.END, needle_mm=self.NEEDLE, line_depth_min=self.LINE_DEPTH)
        if not self.lut_rows:
            raise ValueError('붓펜 측정표(writing.lut) 없음')
        return DP.ink_preview(steps, self.ws, self.lut_rows, self.offset, curve=True)

    def text_preview(self, text):
        """plan()과 같은 글자 획(가운데 정렬·끝처리·시작 경사·측정표)으로 종이에 남을 먹, 글자별·획별 (12/15 사용자:
        작성 중 화면을 획 단위로). → [[stroke, ...], ...] 공백 뺀 글자 순서 = 로봇 진행 순서,
        stroke = [[x, y, width_mm], ...] 종이 mm (왼쪽 위 원점). 획 수가 plan()과 같아 robot_detail 획 번호와 맞음."""
        import draw_portrait as DP
        if not self.lut_rows:
            raise ValueError('붓펜 측정표(writing.lut) 없음')
        missing = sorted({c for c in text if c != ' ' and c not in self.glyphs})
        if missing:
            raise F.Reject(f"글자 데이터 없음 {' '.join(missing)}")
        try:
            places, _ = self.WT.center_places(self.ws, text, self.cell, self.line)
        except ValueError as e:
            raise F.Reject(str(e))
        out = []
        for ch, u, v, size in places:
            if ch == ' ':
                continue
            strokes = self.WT.plan_text(self.ws, self.glyphs, ch, self.cell, self.pmin, self.pmax, press=self.press,
                                        places=[(ch, u, v, size)])
            steps = [(self._proc(s)[0], i + 1, False) for i, s in enumerate(strokes)]
            out.append([g[0] for g in DP.ink_preview(steps, self.ws, self.lut_rows, self.offset)])
        return out

    TRAVEL_S = 2.5                    # 획 사이 공중 이동·도착 확인 어림 [s] (12/16 실기 '마이크' 10획 68.6초 한 번에 맞춤, 화면이 실제 간격으로 다시 보정)

    def stroke_timing(self):
        """작성 중 화면이 획을 그려 나갈 속도의 어림값 (write_stroke 순서). 로봇 동작에는 쓰지 않는다.
        획 하나 = pre_s(공중 이동 → 내리기 → 기준 힘 읽기) + 길이/speed + post_s(들기, 그 뒤 획 완료 신호)."""
        down = self.safe / self.APPROACH[0]
        return {'speed': self.SPEED, 'pre_s': round(self.TRAVEL_S + down + 0.2, 2), 'post_s': round(down, 2)}

    def _pad_warm(self, d):
        """연습지 길들이기 선 (robot.yaml warmup_pad, 12/15) → strokes, 연습지가 없으면 None (종이 안 예전 방식)."""
        pad = self.WT.load_pad(self.cfg)
        if not pad:
            return None
        warm, row = self.WT.pad_warmup(self.ws, pad, self.offset + d['depth'], d['length'], d['n'],
                                       advance=self.advance_pad)
        self.warm_note = f'길들이기 선: 연습지 왼쪽 위 {row + 1}번째 줄 (종이 밖)'
        return warm

    def warmup_path(self):
        """마지막 plan()의 길들이기 선 (글자 자리에 따라 위치가 바뀜). 자리가 없으면 빈 목록."""
        return list(self._warm)
