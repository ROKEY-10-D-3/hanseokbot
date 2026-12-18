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
"""
from __future__ import annotations

import itertools
import json
import math
import threading
import time
from pathlib import Path

import fsm_core as F
import hmi_topics as T
import join_path as J

HERE = Path(__file__).resolve().parent
CONFIG = HERE.parent / 'config'
ROOT = HERE.parents[1]

# get_robot_state (DSR 매뉴얼 robot state). 5·6은 FSM_DESIGN E4에 적힌 값, 나머지는 [확인 필요]
STATE_STOPPED = {3: 'SAFE_OFF (서보 꺼짐)', 5: 'SAFE_STOP (보호정지)', 6: 'EMERGENCY_STOP (비상정지)',
                 8: 'RECOVERY (복구 모드)', 9: 'SAFE_STOP2', 10: 'SAFE_OFF2'}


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
            ws, self.grip, self.pen_len, self.grip_msgs = W.setup_grip(ws, cfg, bool(o['vertical']))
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
        lut = w.get('lut')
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

    def plan_portrait(self, job) -> F.Plan:
        """붓 초상화 (12/15 #27): draw_portrait.plan()을 기울여 잡은 붓펜 길이(self.ws)로 부르고, 진행률 묶음으로 나눈다.
        묶음 = draw_portrait가 진행률을 보내는 지점까지의 획들 (초상화 획 하나 = 조각 여러 개일 수 있음, 이름 글자 하나).
        경로는 draw_portrait.run과 같은 stroke_path(lead 0.5, land 0.5, 세로획이면 끝점 바로 위로)."""
        import draw_portrait as DP
        try:
            steps = DP.plan(job, self.ws, self.cfg, glyphs=self.glyphs, start_slope=self.SLOPE, end_hold=self.END_HOLD,
                            end=self.END, needle_mm=self.NEEDLE, line_depth_min=self.LINE_DEPTH)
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


# ---------------------------------------------------------------- 실제 로봇 동작

def _off_segment(p, a, b):
    """점 p가 선분 a→b에서 떨어진 거리 (mm)"""
    ab = [bb - aa for aa, bb in zip(a, b)]
    L2 = sum(c * c for c in ab)
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, sum((pp - aa) * c for pp, aa, c in zip(p, a, ab)) / L2))
    return math.dist(p, [aa + t * c for aa, c in zip(a, ab)])


def _fault(e, code='E9'):
    """기존 스크립트가 던지는 SystemExit·RuntimeError를 FSM 예외로."""
    if isinstance(e, F.RobotFault):
        return e
    if type(e).__name__ == 'DsrNoReply':            # 명령이 실행됐는지 모름 → 자동으로 다시 쓰거나 들지 않는다 (CommLost 아님)
        return F.RobotFault('E3', f'{e} → 관리자 \'로봇 다시 연결\'', can_move=False)
    return F.RobotFault(code, str(e) or type(e).__name__)


def _place_fault(e, state_fault=None):
    """꽂기 중 예외 → FSM 예외. 드라이버 무응답이면 꽂혔는지 모르므로 PlaceFailed(다시 꽂기·자동 들기)로 바꾸지 않는다 (12/17)."""
    if type(e).__name__ == 'DsrNoReply':
        return _fault(e)
    return state_fault or F.PlaceFailed(str(e))


class RealIO:
    smooth_air = False
    force_guard = None                              # (limit N, hold s): options.json force_limit + robot.yaml force_guard.hold_s, 작업마다 다시 읽음 (E5)
    pen_range = (6.5, 13.0)                         # 쥔 붓펜 폭 범위: connect가 robot.yaml gripper.pen_gap_mm로 채움

    def __init__(self, log=print, watcher=None, no_pen_gap_mm=4.0):
        self.log = log
        self.watcher = watcher
        self.no_pen_gap_mm = no_pen_gap_mm          # 닫은 뒤 고무 사이 폭이 이보다 작으면 펜 없음 (빈손으로 닫으면 2.7 mm, 2026-12-12) [기준 확인 필요]
        self.r = self.st = self.writer = None
        self._srv = {}
        self._ratio = 100                           # 로봇 전체 속도 비율 [%], None = 모름 (이어 쓰기만 바꿈)
        self._join_cut = False                      # 이어 쓰는 중 통신이 끊김 → 다시 붙으면 움직이기 전에 세움
        self._sol_home = False                      # 홈에서 팔 자세를 읽었는지 (movejx sol)

    # ------------------------------------------------ 연결 (INIT, FSM 스레드)
    def connect(self):
        try:
            import pen_station as PS
            from dsr_robot import Robot
            self.cfg, self.ws = load_setup()
            self.ps = self.cfg['pen_station']
            self.pad = float((self.cfg.get('gripper') or {}).get('pad_mm', 5))
            self.pen_range = tuple((self.cfg.get('gripper') or {}).get('pen_gap_mm', (6.5, 13.0)))   # 쥔 붓펜 폭 (pen_state, #31)
            fg = self.cfg.get('force_guard') or {}
            hold = float(fg.get('hold_s', 0.1))
            if self.watcher:
                self.watcher.pen_range = self.pen_range
            self.writer = Writer(self.cfg, self.ws, opts=load_opts(self.log))
            self.force_guard = (self.writer.FORCE_LIMIT, hold)     # E5 (write_text_tilt와 같은 값)
            self._log_opts(self.writer)
            if self.writer.JOIN:
                self._ratio = None                             # 지난 노드가 이어 쓰다 죽었으면 낮은 비율이 남음 → 첫 이동 전에 100%로
            gp = self.writer.grip                              # 붓펜 잡는 방식 (12/15 기본 = 기울여 깊게 잡기, robot.yaml tilt_grip)
            for m in self.writer.grip_msgs:
                self.log(m)
            rcfg = {**self.cfg['robot'], 'orientation': gp['ori']}   # 쥔 동안 이 자세 (pen_station·write_text와 같음)
            self.cfg = {**self.cfg, 'robot': rcfg}
            self._sol_home = False
            self.r = Robot(rcfg, 'hanseokbot_dsr', tcps=self.cfg.get('tcps'),
                           last_moved=self.watcher.last_moved if self.watcher else None)
            if self.smooth_air and not all(callable(getattr(self.r.D, name, None))
                                           for name in ('amoveb', 'check_motion')):
                raise RuntimeError('smooth_air: amoveb/check_motion 설치 확인 필요')
            self.st = PS.Station.from_robot(self.r, self.cfg, self.ps['home_speed'])
            self.PS = PS
            hp = PS.holder_pose(self.ws)
            PS.check_tcp(hp.get('tcp_at_measure'), self.cfg['robot']['tcp'])
            # 이름이 grip이면 아래 grip() 메서드를 덮어써서 관리자 '그리퍼 열기·닫기'가 'list' object is not callable로 실패함 (12/15)
            self.grip_xyz = PS.grip_xyz(self.ws)
            if gp['mode'] == 'tilt':                           # x y는 가르친 값, z는 기울여 잡는 높이 (pen_station main과 같음)
                self.grip_xyz = [self.grip_xyz[0], self.grip_xyz[1], gp['grip_z']]
        except BaseException as e:  # noqa: BLE001 - SystemExit 포함
            raise _fault(e, 'E11')
        self._make_clients()

    def _make_clients(self):
        """정지·일시정지·재개 서비스 (래퍼에 함수 없음 → 직접). DSR 노드에 붙이고 FSM 스레드에서만 부른다."""
        try:
            from dsr_msgs2.srv import MovePause, MoveResume, MoveStop
        except ImportError as e:
            raise F.RobotFault('E11', f'dsr_msgs2 없음 ({e}): ws_dsr를 source했는지 확인')
        n = self.r.node
        self._srv = {'stop': (n.create_client(MoveStop, T.SRV_STOP), MoveStop),
                     'pause': (n.create_client(MovePause, T.SRV_PAUSE), MovePause),
                     'resume': (n.create_client(MoveResume, T.SRV_RESUME), MoveResume)}
        from std_srvs.srv import Trigger
        self._auth = {'auth_take': (n.create_client(Trigger, T.SRV_AUTH_TAKE), Trigger),
                      'auth_give': (n.create_client(Trigger, T.SRV_AUTH_GIVE), Trigger)}      # 패치한 드라이버에만 있음 → 기다리지 않음
        for k, (c, _) in self._srv.items():
            if not c.wait_for_service(timeout_sec=5.0):
                self.log(f'경고: {k} 서비스가 5초 안에 안 보임 ({c.srv_name}) — 이름 확인 필요')

    def _call(self, key, timeout=2.0, **req):
        import rclpy
        c, typ = self._srv.get(key) or self._auth[key]
        r = typ.Request()
        for k, v in req.items():
            setattr(r, k, v)
        fut = c.call_async(r)
        rclpy.spin_until_future_complete(self.r.node, fut, timeout_sec=timeout)
        res = fut.result()
        if res is None:
            raise F.RobotFault('E3', f'{c.srv_name} 응답 없음')
        if hasattr(res, 'success') and not res.success:
            raise F.RobotFault('E9', f'{c.srv_name} 실패')
        return res

    def close(self):
        if self.r is not None:
            try:
                self.r.close()
            except Exception:  # noqa: BLE001
                pass

    @property
    def connected(self):
        return self.r is not None and bool(self._srv)

    RESTART_WAIT_S = (30.0, 60.0)               # 드라이버 재시작마다 기다리는 시간 (두 번째가 마지막)

    def reconnect(self):
        """관리자 '로봇 다시 연결' (오류 상태에서만, 로봇은 움직이지 않음): 드라이버가 답하지 않으면 드라이버를 다시 켜고,
        래퍼·TCP·모드를 처음부터 다시 맞춘다. 비상정지·보호정지면 그 이유로 실패한다."""
        import driver_probe as P
        ok, why = P.wait_ready(8.0, log=self.log)
        if ok and self.connected and self.authority_fault():    # 연결을 끊으면 '제어권 가져오기'까지 막힌다 → 그대로 두고 알림
            raise self.authority_fault()
        self.close()
        self.r, self._srv = None, {}
        if not ok and P.NO_REPLY not in why:                # 드라이버는 답함: 로봇이 멈춘 상태일 뿐 → 드라이버를 다시 켜지 않는다
            raise F.RobotFault('E16' if P.NAMES[6] in why else 'E4',
                               f"{why}: 운영 화면에서 상태를 먼저 푼 뒤 '로봇 다시 연결' → '홈 이동'", can_move=False)
        if not ok:
            if not P.request_driver_restart():
                raise F.RobotFault('E3', f'{why}. 드라이버를 다시 켤 수 없음 (bringup_all로 띄운 것이 아님): 전체를 껐다 켜세요',
                                   can_move=False)
            self.log('두산 드라이버가 답하지 않아 다시 켬')
            # 랜선을 뽑았다 꽂은 뒤 첫 재시작은 로봇에 붙고도 컨트롤러를 못 올린 채 멈출 때가 있었다(CPU 200%).
            # 한 번 더 켜면 5초 만에 올라왔다 (12/17 실기 1회) → 30초 안에 안 되면 한 번 더 켬
            for i, wait in enumerate(self.RESTART_WAIT_S):
                time.sleep(3.0)
                ok, why = P.wait_ready(wait, log=self.log)
                if ok or i == len(self.RESTART_WAIT_S) - 1:
                    break
                self.log(f'다시 켠 드라이버가 {wait:.0f}초 안에 준비되지 않음 ({why}) → 한 번 더 켬')
                P.request_driver_restart()
            if not ok:
                raise F.RobotFault('E3', f'드라이버를 두 번 다시 켰지만 준비되지 않음: {why}. 랜선·제어기 전원을 보고, 안 되면 전체를 껐다 켜세요',
                                   can_move=False)
        if self.watcher:
            self.watcher.disconnected = False
        self.connect()
        f = self.robot_state_fault()
        if f:
            raise f
        return '다시 연결됨 (로봇은 움직이지 않음). 주변을 확인하고 홈 이동을 누르세요'

    # ------------------------------------------------ 제어권 (패치한 드라이버에서만, 12/16)
    AUTH_WAIT_S = 20.0                          # 펜던트에서 사람이 허용을 누를 시간
    _auth = {}

    def _auth_state(self):
        return getattr(self.watcher, 'authority', None)

    def _need_auth(self):
        if self._auth_state() is None or not self._auth:
            raise F.Reject('이 드라이버는 제어권 기능이 없음 (scripts/build_driver_patch.sh 실행 뒤 다시 켜기)')

    def _call_auth(self, key, what):
        try:
            self._call(key)
        except F.RobotFault as e:                   # 제어권이 어디 있는지 모름 → 자동 들기를 하지 않는다
            raise F.RobotFault('E19', f'{what}: {e.msg}', can_move=False)

    def authority_take(self):
        self._need_auth()
        if self._auth_state() == 'pc':
            return '이미 PC가 제어권을 갖고 있음'
        self.watcher.authority = 'requesting'
        self._call_auth('auth_take', '제어권 요청을 보내지 못함')
        end = time.monotonic() + self.AUTH_WAIT_S
        while time.monotonic() < end:
            s = self._auth_state()
            if s == 'pc':
                self.reconnect()                # 펜던트에서 TCP·수동 모드로 바꿨을 수 있음 → 처음부터 다시 맞춘다 (12/17)
                return '제어권을 가져옴 (로봇은 움직이지 않음). 주변을 확인하고 홈 이동을 누르세요'
            if s == 'denied':
                raise F.RobotFault('E19', '펜던트가 제어권 요청을 거절함', can_move=False)
            time.sleep(0.1)
        raise F.RobotFault('E19', f'{self.AUTH_WAIT_S:.0f}초 안에 제어권을 받지 못함: 펜던트에서 허용하세요', can_move=False)

    def authority_give(self):
        self._need_auth()
        self._call_auth('auth_give', '펜던트에 넘기기를 보내지 못함')
        return '펜던트에서 제어권을 요청하면 넘어감'

    def authority_fault(self):
        s = self._auth_state()
        if s in (None, 'pc'):
            return None
        return F.RobotFault('E19', '펜던트에 제어권을 넘기는 중' if s == 'handover' else 'PC에 제어권이 없음 (펜던트가 갖고 있음)', can_move=False)

    # ------------------------------------------------ 상태
    def idle_fault(self):
        """쉬는 동안 1초마다 (FSM 스레드): 비상정지·보호정지·서보 꺼짐·드라이버 응답 없음이면 RobotFault, 정상이면 None (12/16)."""
        if self.r is None:
            return F.RobotFault('E3', '로봇에 연결되지 않음', can_move=False)
        try:
            return self.robot_state_fault()             # 제어권 확인 포함 (authority_fault)
        except Exception as e:  # noqa: BLE001
            return _fault(e, 'E3')

    def robot_state_fault(self):
        """보호정지·비상정지면 RobotFault(can_move=False). get_robot_state가 없으면 None."""
        D = self.r.D
        if not hasattr(D, 'get_robot_state'):
            return None
        try:
            s = D.get_robot_state()
        except Exception as e:  # noqa: BLE001
            if type(e).__name__ == 'DsrNoReply':
                return _fault(e)
            raise
        if s in STATE_STOPPED:
            code = 'E16' if s == 6 else 'E4'
            return F.RobotFault(code, f'로봇 상태 {s} {STATE_STOPPED[s]}', can_move=False)
        return self.authority_fault()

    SETTLE_S = 0.5                                    # 멈췄다는 답 뒤에도 마지막 0.5 mm쯤은 아직 가는 중일 수 있음 (12/16 실기 E9 헛경보 2번)
    ARRIVE_MM = 2.0                                   # 이동이 끝났다고 돌아왔을 때 목표와 이만큼 넘게 다르면 이상

    def _arrived(self, target, what, tolerance=None):
        """이동 함수가 돌아온 뒤 실제로 목표에 있는지 본다 (PR #20 2차 QA).
        - 노드 밖(펜던트·다른 프로그램)에서 move_stop하면 movel·movejx가 예외 없이 일찍 돌아온다 → 다음 획을 쓰러 감
        - 컨트롤러 안전 감시(J1 속도 3210·특이점 3205)로 엉뚱한 곳에서 멈춰도 다음 동작을 보냄
        목표와 ARRIVE_MM 넘게 다르면 정지하고 can_move=False로 ERROR (자동 들기도 안 함, 관리자가 확인).
        아직 자리를 잡는 중이면 SETTLE_S까지 다시 읽는다. 그동안 새 이동은 보내지 않는다."""
        t0 = time.monotonic()
        while True:
            p = self.r.current()
            d = math.dist(p, target)
            if d <= (self.ARRIVE_MM if tolerance is None else tolerance):
                return
            if time.monotonic() - t0 > self.SETTLE_S:
                break
            time.sleep(0.02)
        try:
            self.stop_motion()
        except Exception:  # noqa: BLE001
            pass
        f = self.robot_state_fault()
        raise f or F.RobotFault('E9', f'{what}: 목표에서 {d:.1f} mm 떨어져 멈춤 (밖에서 정지했거나 이상 이동, '
                                      f'현재 {tuple(round(v, 1) for v in p)})', can_move=False)

    OFF_LINE_MM = 5.0        # 직선 이동(movel) 중 시작→목표 선분에서 이만큼 벗어나면 이상 이동 (6차 QA: 3210 J1 속도)
    OFF_TRAVEL_MM = 60.0     # 관절 보간 공중 이동(movejx)은 직선이 아니라 넉넉히: 선분에서 이만큼 벗어나면 이상
    OFF_TRAVEL_RATIO = 0.25  # 먼 이동은 더 휜다: 홈 → 종이 왼쪽 끝 382 mm에서 정상인데 62.4 mm (12/16 가상 측정) → 거리의 이 비율까지 허용

    def _watched(self, kind, target, check, what, vel=None, acc=None):
        """이동을 비동기(amovel·amovejx)로 보내고 끝날 때까지 지켜본다 (PR #20 6차 QA FIX_REQUEST_detect_during_motion).
        movel은 블로킹이라 이동 중 3210(J1 속도)·3205(특이점)로 엉뚱하게 가도 끝난 뒤에야 알았다(1.06~1.8초).
        여기서는 20 ms마다 check()(정지·일시정지), 로봇 상태(보호정지), 현재 위치가 시작→목표 선분에서 벗어났는지 본다.
        벗어나면 바로 move_stop → can_move=False ERROR. 래퍼에 amovel/amovejx/check_motion이 없으면 예전처럼 블로킹."""
        r, D = self.r, self.r.D
        name = 'amovel' if kind == 'line' else 'amovejx'
        if not (hasattr(D, name) and hasattr(D, 'check_motion')):
            return (r.line(*target, vel=vel, acc=acc) if kind == 'line' else r.travel(*target))
        start = tuple(r.current())
        pose = r._posx(*target, *r.ori)
        if kind == 'line':
            v, a = r.speeds['fine_l']
            ret = D.amovel(pose, vel=vel or v, acc=acc or a, ref=D.DR_BASE)
            lim, speed = self.OFF_LINE_MM, vel or v
        else:
            v, a = r.speeds['travel_j']
            ret = D.amovejx(pose, vel=v, acc=a, ref=D.DR_BASE, sol=r.sol)
            lim, speed = max(self.OFF_TRAVEL_MM, self.OFF_TRAVEL_RATIO * math.dist(start, target)), 20.0
        if ret is not None and ret < 0:
            raise self.robot_state_fault() or F.RobotFault('E9', f'{what}: {name} 실패 (ret={ret})')
        self._monitor_path((start, target), check, what, lim, speed)

    NO_START_S = 1.5         # 이동 명령 뒤 이 시간 안에 출발하지 않으면 거부된 것으로 봄

    def _monitor_path(self, path, check, what, lim, speed, require_busy=False):
        r, D = self.r, self.r.D
        edges = list(zip(path, path[1:]))
        timeout = 3 * sum(math.dist(a, b) for a, b in edges) / max(speed, 1.0) + 10
        t0, busy = time.monotonic(), False
        end = path[-1]
        while True:
            c0 = time.monotonic()
            check()                                        # 일시정지면 여기서 기다림 → 그 시간은 시간 초과에서 뺌
            t0 += time.monotonic() - c0
            p = r.current()
            off = min(_off_segment(p, a, b) for a, b in edges)
            if not math.isfinite(off) or off > lim:
                try:
                    self.stop_motion()
                except Exception:  # noqa: BLE001
                    pass
                raise self.robot_state_fault() or F.RobotFault(
                    'E9', f'{what}: 이동 중 경로에서 {off:.1f} mm 벗어나 바로 멈춤 (이상 이동, 알람 확인, '
                          f'현재 {tuple(round(c, 1) for c in p)})', can_move=False)
            motion = D.check_motion()
            if require_busy and (motion is None or motion < 0):
                raise RuntimeError(f'check_motion 실패 ({motion})')
            if motion != 0:
                busy = True
            elif busy or (not require_busy and time.monotonic() - t0 > 0.5):
                break
            elif math.dist(p, end) <= r.AIR_ARRIVE_MM:      # 짧은 이동: 움직이는 순간을 못 봤지만 이미 도착
                break
            elif time.monotonic() - t0 > self.NO_START_S:  # 컨트롤러가 거부해도 성공을 돌려줌 (12/16 알람 1205)
                self.stop_motion()
                raise F.RobotFault('E9', f'{what}: 로봇이 출발하지 않음 (명령 거부, 두산 알람 확인)', can_move=False)
            if time.monotonic() - t0 > timeout:
                self.stop_motion()
                raise F.RobotFault('E9', f'{what}: {timeout:.0f} s 안에 안 끝남 (정지함)', can_move=False)
            time.sleep(0.02)
        f = self.robot_state_fault()
        if f:
            raise f

    def _ret(self, ret, what):
        if ret is not None and ret != 0 and ret is not True:
            f = self.robot_state_fault()
            raise f or F.RobotFault('E9', f'{what} 실패 (ret={ret})')

    def gap(self):
        """그리퍼 고무 사이 폭 [mm] (감시 일꾼의 마지막 값). 모르면 None."""
        w = self.watcher.width() if self.watcher else None
        return None if w is None else w - 2 * self.pad

    def pen_in_hand(self):
        """붓펜을 쥐었는지 (#31 pen_state와 같은 판단): 폭을 읽으면 robot.yaml gripper.pen_gap_mm 안이면 쥠,
        못 읽으면 기록 파일 ros2_ws/state/pen_state.json (pen_station·write_text_tilt가 남김). 기록도 모르면 None."""
        import pen_state as PST
        state, _ = PST.decide(self.gap(), getattr(self, 'pen_range', (6.5, 13.0)), PST.load())
        return {'held': True, 'empty': False}.get(state)

    # ------------------------------------------------ 동작 (모두 FSM 스레드)
    def _move_steps(self, steps, check):
        speeds = {'move_speed': self.ps['move_speed'], 'pick_speed': self.ps['pick_speed']}
        for act, arg, note in steps:
            check()
            self.log(f'- {note}')
            try:
                if act == 'home':
                    self.st.home(held=bool(self.pen_in_hand()))   # 쥐었으면 붓펜 쥔 홈 (robot.home_pen_posj, 12/15)
                    self._home_sol()
                elif act == 'open':
                    if self.watcher:                           # 일부러 여는 것: 열기 전에 낙하 감시 끔 (열리는 폭을 E6로 잘못 봄, 12/15)
                        self.watcher.held_gap = None
                    self.st.gripper(close=False)
                elif act == 'close':
                    self.st.gripper(close=True)
                    self._after_close()
                elif act == 'move':
                    xyz, sp = arg
                    self.st.move(xyz, *speeds[sp])
                    self._arrived(xyz, note)
                elif act == 'turn':                            # 돌려 꽂기 (#31): 제자리에서 자세만 바꿔 그 자세를 유지
                    xyz, ori = arg
                    self.st.ori = list(ori)
                    self.st.move(xyz, self.PS.TURN_VEL, self.PS.TURN_ACC)
                elif act == 'insert':
                    self.PS.place_insert(self.st, arg, self.ps, record=True)   # 꽂고 열면 pen_state = empty
            except F.RobotFault:
                raise
            except BaseException as e:  # noqa: BLE001 - pen_station은 SystemExit로 알림
                f = self.robot_state_fault()
                if act == 'insert':
                    raise _place_fault(e, f)
                raise f or _fault(e)

    def _home_sol(self):
        """홈에서 팔 자세(solution space)를 다시 읽는다. 공중 이동 movejx가 이 자세로 간다.
        dsr_robot.Robot.home()은 하지만 pen_station 홈(movej)은 안 해서, 접속할 때 자세(가상은 관절 0, 실기는
        놓아둔 곳)로 movejx가 돌아 팔이 뒤집힌 채 쓰다가 특이점·J1 속도 알람이 났음 (PR #20 가상 QA 2-5)."""
        sol = self.r.D.get_current_solution_space()
        if sol == -1:
            raise F.RobotFault('E9', 'get_current_solution_space 실패')
        self.r.sol, self._sol_home = sol, True

    def _after_close(self):
        time.sleep(0.3)                                    # 폭 토픽이 따라올 시간 [확인 필요]
        g = self.gap()
        import pen_state as PST
        if g is None:
            self.log('그리퍼 폭을 못 읽음 → 파지 확인 못 함 (FSM_DESIGN 3절 확인할 것 1)')
            PST.save('held', 'hanseokbot_node pick', '그리퍼 닫음 (폭 못 읽음)')
            return
        if PST.from_gap(g, self.pen_range) != 'held':          # #31 pen_station run과 같은 판단 (E2)
            PST.save('empty', 'hanseokbot_node pick', f'닫은 뒤 폭 {g:.1f} mm: 빈손으로 닫힘')
            raise F.NoPen(f'거치대에 붓펜 없음 (닫은 폭 {g:.1f} mm, 붓펜 범위 {self.pen_range[0]:g}~{self.pen_range[1]:g})')
        PST.save('held', 'hanseokbot_node pick', f'그리퍼 닫음 (폭 {g:.1f} mm)')
        if self.watcher:
            self.watcher.held_gap = g

    def pick(self, check):
        self._move_steps(self.PS.plan('pick', self.grip_xyz, self.ps), check)

    def place(self, check):
        """pen_station.py place와 같음 (#31): robot.yaml flip_on_place면 180° 돌려 꽂기(flip_offset_mm 보정),
        recover.enabled면 걸렸을 때 찾아 들어가기(place_with_recovery, 단계 사이 check 없음 — 정지는 move_stop으로)."""
        import pen_state as PST
        PS, ps = self.PS, self.ps
        ori = list(self.cfg['robot']['orientation'])
        g, flip = list(self.grip_xyz), None
        if ps.get('flip_on_place'):
            flip = ori
            fo = [float(v) for v in (ps.get('flip_offset_mm') or (0.0, 0.0))]
            g = [g[0] + fo[0], g[1] + fo[1], g[2]]
        rc = dict(ps.get('recover') or {})
        # 꽂을 때는 누른 채 그리퍼를 일부러 연다 → 폭이 붓펜 범위를 벗어나 낙하(E6)로 잘못 뜸 (12/15 실기: 꽂혀 있는데 '붓펜 낙하').
        # 꽂는 동안은 낙하 감시를 끄고, 꽂기에 실패해 아직 쥐고 있으면 다시 켠다.
        held = self.watcher.held_gap if self.watcher else None
        if self.watcher:
            self.watcher.held_gap = None
        try:
            if rc.get('enabled'):
                check()
                try:
                    PS.place_with_recovery(self.st, g, ps, ori, flip is not None,
                                           {'pad': self.pad, 'range': self.pen_range}, rc)
                except BaseException as e:  # noqa: BLE001 - SystemExit
                    raise _place_fault(e, self.robot_state_fault())
                self._home_sol()
            else:
                self._move_steps(PS.plan('place', g, ps, flip=flip), check)
        except BaseException:
            if self.watcher and held is not None and PST.load()['state'] == 'held':
                self.watcher.held_gap = held
            raise
        finally:
            self.st.ori = ori                                  # 다음 이동은 다시 잡는 자세
        if flip is not None:
            PST.flip_side('hanseokbot_node place')
        if self.watcher:
            self.watcher.held_gap = None
        return ('돌려 ' if flip is not None else '') + '꽂음 (판정값: ros2_ws/logs/place_*.csv)'

    # ------------------------------------------------ 설정 다시 읽기 (12/15: PyQt에서 저장하면 다음 글씨부터)
    def _log_opts(self, w):
        import options_lib as O
        ch = O.changed(w.opts)
        self.log('글씨 옵션: ' + (', '.join(f'{k}={v}' for k, v in ch.items()) if ch else '기본값')
                 + f' · 붓 0점 {w.offset:+.2f} mm')

    def reload_writer(self):
        """글씨·초상화 계획 직전에 options.json과 workspace.json을 다시 읽는다 (노드를 다시 켜지 않아도 다음 글씨부터 적용).
        - 붓펜 잡는 방식·높이(grip: 기울기·잡는 z·자세)가 바뀌는 값(붓펜 길이, vertical)은 펜 집기·꽂기와 로봇 자세가
          노드 시작 때 정해지므로 바로 적용하지 않고 '노드를 다시 켜야 적용'으로 알린다(예전 값으로 계속 씀).
        - 파일이 깨졌거나 값이 잘못되면 예전 값으로 계속 쓰고 알린다 (작업을 막지 않음)."""
        old = self.writer
        try:
            cfg, ws = load_setup()
            new = Writer(cfg, ws, glyphs=old.glyphs, opts=load_opts(self.log))
        except Exception as e:  # noqa: BLE001 - RobotFault·파일 오류 모두: 예전 값으로 계속
            self.log(f'⚠ 설정 다시 읽기 실패 → 예전 값으로 씀: {e}')
            return old
        if new.grip != old.grip:
            self.log('⚠ 붓펜 잡는 방식·높이가 바뀜(붓펜 길이 또는 vertical) → 노드를 다시 켜야 적용. 이번 글씨는 예전 값으로 씀')
            return old
        if new.opts != old.opts or new.offset != old.offset or new.ws != old.ws:
            self._log_opts(new)
        self.writer = new
        if self.force_guard:
            self.force_guard = (new.FORCE_LIMIT, self.force_guard[1])     # 과도한 누름 한계도 다음 작업부터
        return new

    def plan(self, text):
        return self.reload_writer().plan(text)

    def plan_portrait(self, job):
        return self.reload_writer().plan_portrait(job)

    def warmup(self, check):
        for s in self.writer.warmup_path():
            self.write_stroke(s, check, guard=False)           # 길들이기 선은 E5 감시 안 함 (write_text_tilt와 같음)

    def smooth_for(self, kind):
        """이 작업에서 획 사이를 부드럽게 이을지 (FSM이 물음). options.json의 글씨 smooth_air, 초상화 portrait_smooth_air로
        따로 켠다. 작업마다 읽으므로 래퍼 함수가 없으면 여기서 예전 방식으로. 노드 파라미터 smooth_air:=true면 글씨는 늘 켬."""
        if kind == 'text' and self.smooth_air:
            return True
        if not (self.writer and (self.writer.opts['smooth_air'] if kind == 'text' else self.writer.PORTRAIT_SMOOTH)):
            return False
        if all(callable(getattr(self.r.D, name, None)) for name in ('amoveb', 'amovel', 'check_motion')):
            return True
        self.log('경고: 래퍼에 amoveb/amovel/check_motion이 없음 → 획 사이는 예전 방식으로 이동')
        return False

    def _near_transfer(self, start, entry, check, air):
        """초상화에서 다음 획이 AIR_MIN_ACROSS_MM보다 가까울 때: 위 → 옆 → 아래 직선 세 번 (매번 멈춤).
        둥글릴 자리가 없는 짧은 이동이라 moveb(알람 1205)를 쓰지 않고 속도·높이만 부드러운 이동과 같게 한다.
        검사는 예전보다 엄격: 세 번 모두 직선 이탈 감시, 도착 0.5 mm."""
        up, vel, acc = air
        for what, p in (('획 끝 들기', (*start[:2], start[2] + up)), ('공중 이동', (*entry[:2], entry[2] + up)), ('내리기', entry)):
            check()
            self._watched('line', p, check, what, vel=vel, acc=acc)
            self._arrived(p, what, self.r.AIR_ARRIVE_MM)
        check()

    def _smooth_transfer(self, start, entry, check, air=None):
        r = self.r
        up, vel, acc = air or (self.writer.safe, 30.0, 100.0)
        try:
            self._arrived(start, '공중 이동 시작', r.AIR_ARRIVE_MM)
            segments, path = r.air_segments(start, entry, up)
            check()
            # 두산 Humble 공개 래퍼 기준. 실습 PC 설치본의 시그니처·반환값 확인 필요.
            ret = r.D.amoveb(segments, vel=vel, acc=acc, ref=r.D.DR_BASE)
            if ret != 0:
                raise RuntimeError(f'amoveb 실패 (ret={ret})')
            # 두 끝점이 가까워도 이동 시작과 종료를 모두 확인한다.
            # 낮게 들면 이탈 한계도 같이 줄여, 종이에 닿을 만큼 벗어나기 전에 멈춤
            self._monitor_path(path, check, '공중 이동', min(self.OFF_LINE_MM, up), vel, require_busy=True)
            self._arrived(entry, '공중 이동', r.AIR_ARRIVE_MM)
            check()
        except Exception as e:
            if isinstance(e, F.RobotFault) and not e.can_move:
                raise
            try:
                self.stop_motion()
            except Exception:
                pass
            if isinstance(e, F.RobotFault):
                e.can_move = False
                raise
            if type(e).__name__ == 'DsrNoReply':        # 드라이버 무응답 = E3 → 화면이 '로봇 다시 연결'을 안내
                raise _fault(e) from e
            raise F.RobotFault('E9', f'공중 이동 실패: {e}', can_move=False) from e

    def _approach(self, previous, entry, check, air):
        """다음 획 진입점까지. previous = 이전 획(이탈점에서 이어 감), None이면 위에서 접근."""
        r, w = self.r, self.writer
        av, aa = w.APPROACH
        above = (entry[0], entry[1], entry[2] + w.safe)
        try:
            near = previous is not None and math.dist(previous[2][:2], entry[:2]) < r.AIR_MIN_ACROSS_MM
            if previous is not None and not near:
                self._smooth_transfer(previous[2], entry, check, air)
            elif near and air:
                self._near_transfer(previous[2], entry, check, air)
            else:
                if near:                                   # 다음 획이 바로 옆: 둥글릴 자리가 없어 위 → 옆 → 아래
                    p0 = previous[2]
                    self._watched('line', (p0[0], p0[1], p0[2] + w.safe), check, '획 끝 들기', vel=av, acc=aa)
                    self._arrived((p0[0], p0[1], p0[2] + w.safe), '획 끝 들기')
                    check()
                self._watched('travel', above, check, '공중 이동')
                self._arrived(above, '공중 이동')
                check()
                self._watched('line', entry, check, '내리기', vel=av, acc=aa)
                self._arrived(entry, '내리기')
        except F.RobotFault:
            raise
        except Exception as e:  # noqa: BLE001
            raise self.robot_state_fault() or _fault(e)

    def _force_base(self):
        """E5 (#31): 진입점(공중)에 멈춘 채 기준 힘을 재고 쓰는 중 ΔFz를 볼 감시를 만든다. 못 하면 None."""
        if not self.force_guard:
            return None
        from dsr_robot import ForceGuard
        base, _ = self.r.force_still()
        if math.isfinite(base[2]):
            return ForceGuard(base[2], self.force_guard[0], self.force_guard[1], '획')
        self.log('경고: 공중 기준 힘을 못 읽음 → 이 획은 과도한 누름 감시 안 함')
        return None

    # ------------------------------------------------ 글씨 획 멈춤 없이 잇기 (12/16, options.json text_join)
    JOIN_OFF_MM = 2.0                                 # 이은 길에서 이만큼 벗어나면 정지 (가상 최대 0.2 mm)
    JOIN_ACC = 150.0                                  # 가상 확인 값

    def join_for(self, kind):
        """이 작업에서 획을 멈춤 없이 이어 쓸지 (FSM이 물음). 글씨 text_join, 초상화 portrait_join."""
        if not (self.writer and (self.writer.JOIN if kind == 'text' else self.writer.PORTRAIT_JOIN)):
            return False
        need = ('change_operation_speed', 'check_motion', 'amovesx', 'amoveb')
        if all(callable(getattr(self.r.D, n, None)) for n in need):
            return True
        self.log('경고: 래퍼에 change_operation_speed·amoveb가 없음 → 획을 하나씩 씀')
        return False

    def _speed_ratio(self, percent):
        """로봇 전체 속도 비율 [%]. 실패하면 예외 (느려지지 않은 채 종이에 닿으면 안 됨)."""
        if percent == self._ratio:
            return
        self._ratio = None                             # 실패하면 모르는 상태 → 다음에 꼭 다시 보냄
        ret = self.r.D.change_operation_speed(int(percent))
        if ret != 0:
            raise RuntimeError(f'속도 비율 {percent}% 변경 실패 (ret={ret})')
        self._ratio = percent

    def _full_speed(self):
        """이어 쓰기가 끊겨 낮은 비율이 남았으면 100%로. 멈춘 상태에서만 부른다."""
        if self._ratio != 100:
            self._speed_ratio(100)

    def write_joined(self, strokes, check, done, *, previous=None):
        """strokes 앞에서부터 이을 수 있는 만큼 한 번에 쓴다. 획 하나가 끝날 때마다 done() 호출.
        → (쓴 획 수, 다음 묶음의 previous). 0이면 이을 수 없음: 부른 쪽이 write_stroke로 쓴다.
        예외면 로봇을 세우고 속도 비율을 되돌린 뒤 올린다. 그때까지 끝난 획은 done()으로 이미 알림."""
        r, w = self.r, self.writer
        ink = getattr(strokes[0], 'speed', None) or w.SPEED                  # 초상화 획은 저마다 속도·이동 값을 들고 있음
        air = getattr(strokes[0], 'air', None)
        height, travel = air[:2] if air else (w.JOIN_UP, w.JOIN_SPEED)
        same = list(itertools.takewhile(lambda s: (getattr(s, 'speed', None) or w.SPEED) == ink, strokes))
        path = J.join(same, height, tol=J.DRAW_TOL_MM if air else 0.0)                    # 속도 비율이 묶음에 하나라 획 속도가 같은 것끼리만
        if path is None:
            return 0, previous
        check()
        self._after_cut()
        if not self._sol_home:
            self.log('- 팔 자세 확인을 위해 먼저 홈')
            self.home(check)
        first, last = path.points[0], path.points[-1]
        self._approach(previous, first, check, air)
        guard = self._force_base()                     # 묶음마다 한 번 (멈추지 않으므로 획마다 못 잼)
        fast = max(travel, ink)
        low = max(1, int(100 * ink / fast))
        try:
            self._speed_ratio(low)                     # 느리게 출발 (첫 획이 바로 앞)
            check()
            self._follow(path, fast, low, check, guard, done)
            self._arrived(last, '이어 쓰기 끝', r.AIR_ARRIVE_MM)
            self._full_speed()
        except F.CommLost:
            self._ratio, self._join_cut = None, True
            try:
                self.stop_motion()                     # 시간 제한이 있는 호출만 (나머지는 드라이버가 없으면 안 돌아옴)
            except Exception:  # noqa: BLE001
                pass
            raise
        except BaseException as e:
            try:                                       # 반드시 세운 다음에 비율을 올린다
                self.stop_motion()
                self._wait_still()
                self._full_speed()
            except Exception as se:  # noqa: BLE001
                self.log(f'경고: 정지 뒤 속도 비율 되돌리기 실패 ({se}) → 다음 동작 전에 다시 함')
            if isinstance(e, F.RobotFault) or not isinstance(e, Exception):
                raise
            raise self.robot_state_fault() or _fault(e)
        if len(path.strokes) == len(strokes):          # 남은 획을 다 씀 → 위로
            self._lift_up(last, check)
        return len(path.strokes), (last, [], last)

    def _after_cut(self):
        """이어 쓰는 중 통신이 끊겼다 다시 붙음: 로봇이 남은 획을 계속 긋고 있을 수 있어 먼저 세운다 [실기 확인 필요]."""
        if self._join_cut:
            self.stop_motion()
            self._wait_still()
            self._join_cut = False
        self._full_speed()

    def _wait_still(self, timeout_s=2.0):
        end = time.monotonic() + timeout_s
        while self.r.D.check_motion() != 0:
            if time.monotonic() > end:
                raise RuntimeError('로봇이 아직 움직임')
            time.sleep(0.02)

    def _follow(self, path, fast, low, check, guard, done):
        """이은 길을 한 번에 보내고 끝날 때까지 본다: 정지·일시정지, 길 이탈, 과도한 누름, 속도 비율, 끝난 획."""
        from dsr_robot import OverPress
        D, r = self.r.D, self.r
        ret = D.amovesx([r._posx(*p, *r.ori) for p in path.points[1:]], vel=fast, acc=self.JOIN_ACC,
                        ref=D.DR_BASE, vel_opt=D.DR_MVS_VEL_CONST)
        if ret is not None and ret < 0:
            raise self.robot_state_fault() or F.RobotFault('E9', f'이어 쓰기 amovesx 실패 (ret={ret})')
        track, n, busy, braked = J.Tracker(path), 0, False, 0
        t0 = last = sped = time.monotonic()
        slow_v = fast * low / 100
        timeout = 3 * path.dist[-1] / (fast * low / 100) + 10
        while True:
            c0 = time.monotonic()
            check()                                    # 일시정지면 여기서 기다림
            wait = time.monotonic() - c0
            t0, last, sped = t0 + wait, last + wait, sped + wait          # 멈춰 있던 시간은 시간 초과·갈 수 있는 거리에서 뺌
            p, now = r.current(), time.monotonic()
            s, off = track.update(p, 1.5 * fast * (now - last) + 2.0)
            last = now
            if off > self.JOIN_OFF_MM:
                raise self.robot_state_fault() or F.RobotFault(
                    'E9', f'이어 쓰기: 길에서 {off:.1f} mm 벗어나 멈춤 (이상 이동, 알람 확인)', can_move=False)
            while n < len(path.strokes) and s > path.strokes[n][1] + 0.5:
                n += 1
                done()
            if self._ratio == 100:                     # 빨라지는 중이면 그때까지 오른 속도로 제동 거리를 잡는다
                v = slow_v + (fast - slow_v) * min(1.0, (now - sped) / J.RAMP_S)
                if J.slow(path, s, v, slow_v):
                    self._speed_ratio(low)
                    braked = n                         # 이 획을 다 쓸 때까지 다시 올리지 않음 (오락가락하면 덜 늦춰짐)
            elif n != braked and not J.slow(path, s, slow_v + (fast - slow_v) * 0.6, slow_v):    # 곧 다시 늦춰야 할 짧은 틈이면 그대로 (붓 닿기 전 떨림)
                self._speed_ratio(100)
                sped = now
            if guard is not None:
                if n < len(path.strokes) and path.strokes[n][0] - 1.0 <= s:     # 종이 근처에서만
                    try:
                        guard.check(time.monotonic(), r.force_or_nan()[2], p)
                    except OverPress as e:
                        raise F.RobotFault('E5', str(e))
                else:
                    guard.since = None
            motion = D.check_motion()
            if motion is None or motion < 0:
                raise RuntimeError(f'check_motion 실패 ({motion})')
            if motion != 0:
                busy = True
            elif busy or math.dist(p, path.points[-1]) <= r.AIR_ARRIVE_MM:
                break
            elif time.monotonic() - t0 > self.NO_START_S:
                raise F.RobotFault('E9', '이어 쓰기: 로봇이 출발하지 않음 (명령 거부, 두산 알람 확인)', can_move=False)
            if time.monotonic() - t0 > timeout:
                raise F.RobotFault('E9', f'이어 쓰기가 {timeout:.0f} s 안에 안 끝남 (정지함)')
            time.sleep(0.005)
        f = self.robot_state_fault()
        if f:
            raise f
        self._arrived(path.points[-1], '이어 쓰기 끝', r.AIR_ARRIVE_MM)   # 중간에 멈춘 것을 끝난 획으로 세지 않게
        while n < len(path.strokes):
            n += 1
            done()

    def write_stroke(self, stroke, check, guard=True, *, previous=None, lift=True):
        """연속 이동(smooth_for)은 이전 획 이탈점에서 진입하고 마지막 획에서만 수직으로 든다."""
        entry, pts, exit_ = stroke
        check()
        self._after_cut()
        if not self._sol_home:                             # 접속 뒤 아직 홈에 안 갔음 → 팔 자세를 모름: 먼저 홈
            self.log('- 팔 자세 확인을 위해 먼저 홈')
            self.home(check)
        self._approach(previous, entry, check, getattr(stroke, 'air', None))
        fg = self._force_base() if guard else None
        if len(pts) == 1 and entry[:2] == pts[0][:2] == exit_[:2]:      # 수직으로만 = 점
            self._dot(pts[0], exit_, check, fg)
        else:
            self._spline(pts + [exit_], check, fg, speed=getattr(stroke, 'speed', None))
        self._arrived(exit_, '획 끝')
        check()
        if not lift:
            return
        self._lift_up(exit_, check)

    def _lift_up(self, p, check):
        av, aa = self.writer.APPROACH
        up = (p[0], p[1], p[2] + self.writer.safe)
        try:
            self._watched('line', up, check, '획 끝 들기', vel=av, acc=aa)
            self._arrived(up, '획 끝 들기')
        except F.RobotFault:
            raise
        except Exception as e:  # noqa: BLE001
            raise self.robot_state_fault() or _fault(e)

    def _dot(self, pt, exit_, check, guard=None):
        """점 (초상화 얼굴 점, 12/16): 긋지 않고 수직으로 눌렀다 든다. 누르는 동안 E5 감시는 획과 같음. 실기 확인 전."""
        def watch():
            check()
            if guard is not None:
                from dsr_robot import OverPress
                try:
                    guard.check(time.monotonic(), self.r.force_or_nan()[2], self.r.current())
                except OverPress as e:
                    self.stop_motion()
                    raise F.RobotFault('E5', str(e))
        av, aa = self.writer.APPROACH
        try:
            self._watched('line', pt, watch, '점 찍기', vel=av, acc=aa)
            self._arrived(pt, '점 찍기')
            self._watched('line', exit_, check, '점 들기', vel=av, acc=aa)
        except F.RobotFault:
            raise
        except Exception as e:  # noqa: BLE001
            raise self.robot_state_fault() or _fault(e)

    def _spline(self, pts, check, guard=None, speed=None):
        """Robot._movesx_logged와 같은 폴링에 check()와 로봇 상태 확인을 더함 (인계 4절 첫 위험)."""
        D, r, w = self.r.D, self.r, self.writer
        vel = speed or w.SPEED
        for i in range(0, len(pts), 100):
            part = pts[i:i + 100]
            chunk = [r._posx(x, y, z, *r.ori) for x, y, z in part]
            check()  # 첫 구간과 100점 경계 모두 전송 직전에 확인
            if len(chunk) == 1:
                r.line(*part[0], vel=vel, acc=w.ACC)
                continue
            plen = sum(math.dist(a, b) for a, b in zip(part, part[1:]))
            timeout = 3 * plen / vel + 10
            ret = D.amovesx(chunk, vel=vel, acc=w.ACC, ref=D.DR_BASE, vel_opt=D.DR_MVS_VEL_CONST)
            if ret is not None and ret < 0:
                raise self.robot_state_fault() or F.RobotFault('E9', f'amovesx 실패 (ret={ret})')
            t0, busy = time.monotonic(), False
            while True:
                c0 = time.monotonic()
                check()                                    # 정지·일시정지·감시 깃발 (일시정지면 여기서 기다림)
                t0 += time.monotonic() - c0                # 일시정지한 시간은 시간 초과에서 뺌
                if guard is not None:                      # E5: write_text_tilt(dsr_robot._movesx_logged)와 같은 판정
                    from dsr_robot import OverPress
                    try:
                        guard.check(time.monotonic(), r.force_or_nan()[2], r.current())
                    except OverPress as e:
                        self.stop_motion()
                        raise F.RobotFault('E5', str(e))   # can_move=True → FSM이 들어 올림 (공통 규칙 1)
                if D.check_motion() != 0:
                    busy = True
                elif busy or time.monotonic() - t0 > 0.5:
                    break
                if time.monotonic() - t0 > timeout:
                    self.stop_motion()
                    raise F.RobotFault('E9', f'스플라인이 {timeout:.0f} s 안에 안 끝남 (정지함)')
                time.sleep(0.02)
            f = self.robot_state_fault()                   # '끝남'이 보호정지 때문인지
            if f:
                raise f

    def lift_if_touching(self):
        """붓이 종이 가까이(안전 높이 아래)면 그 자리에서 위로 든다 (공통 규칙 1). 보호정지면 부르지 않음(FSM)."""
        if self.r is None:
            return
        self._after_cut()
        x, y, z = self.r.current()
        top = self.writer.ink_z(x, y) + self.writer.safe
        if z < top:
            self.r.line(x, y, top + 20.0, vel=10.0, acc=30.0)

    def home(self, check):
        check()
        try:
            self.lift_if_touching()
            check()
            held = bool(self.pen_in_hand())
            check()
            self.st.home(held=held)                       # 쥐었으면 붓펜 쥔 홈 (robot.home_pen_posj, 12/15)
            check()
            self._home_arrived(held)
            self._home_sol()
        except F.RobotFault:
            raise
        except BaseException as e:  # noqa: BLE001
            raise self.robot_state_fault() or _fault(e)

    HOME_ARRIVE_DEG = 1.0                             # 홈(movej)이 끝났다고 돌아왔을 때 관절이 이만큼 넘게 다르면 이상

    def _home_arrived(self, held):
        """홈 movej가 돌아온 뒤 정말 홈 관절에 있는지 (12/15 가상 QA: 관리자 정지(move_stop)로 중간에 멈춰도
        movej가 예외 없이 돌아와 '홈 도착'으로 보고하고 IDLE이 됨). get_current_posj는 실패하면 -1(DSR_ROBOT2.py 917줄)."""
        q = self.r.D.get_current_posj()
        if not isinstance(q, (list, tuple)) or len(q) < 6:
            self.log('홈 도착 확인 못 함 (get_current_posj 실패)')
            return
        target = self.st.home_joints(held)
        d = max(abs(float(a) - float(b)) for a, b in zip(q[:6], target[:6]))
        if d <= self.HOME_ARRIVE_DEG:
            return
        try:
            self.stop_motion()
        except Exception:  # noqa: BLE001
            pass
        f = self.robot_state_fault()
        raise f or F.RobotFault('E9', f'홈 이동: 홈 관절에서 최대 {d:.1f}° 떨어져 멈춤 (정지했거나 이상 이동)', can_move=False)

    def lift(self, mm, check):
        check()
        D = self.r.D
        v, a = self.ps['pick_speed']
        p0 = self.r.current()
        self._ret(D.movel(self.r._posx(0, 0, mm, 0, 0, 0), vel=v, acc=a, ref=D.DR_BASE, mod=D.DR_MV_MOD_REL),
                  f'movel(+{mm:g} mm)')
        # 12/15 가상 QA: 올리는 중 관리자 정지(move_stop)로 7 mm에서 멈췄는데 '100 mm 올림'으로 보고하고 IDLE이 됨.
        # 또 팔이 이미 높아(가상 시작 자세 z 1035) 목표에 못 가면 movel이 움직이지 않고 0을 돌려줌 → 그때는 오류가 아니라 안내
        check()
        p1 = self.r.current()
        if math.dist(p0, p1) < 0.5 and p1[2] >= self.writer.ink_z(p1[0], p1[1]) + self.writer.safe:
            return f'이미 높아서 더 올리지 않음 (z {p1[2]:.0f} mm)'
        self._arrived([p0[0], p0[1], p0[2] + mm], f'위로 올리기(+{mm:g} mm)')
        return f'{mm:g} mm 올림'

    def grip(self, close):
        import pen_state as PST
        if not close and self.watcher:                     # 관리자 '그리퍼 열기': 열기 전에 낙하 감시 끔 (열리는 폭을 E6로 잘못 봄, 12/15)
            self.watcher.held_gap = None
        try:
            self.st.gripper(close=close)
        except BaseException as e:  # noqa: BLE001
            raise _fault(e)
        if not close:                                      # 열었으면 붓펜은 손에 없음 → 기록도 맞춤 (안 하면 폭을 못 읽을 때
            PST.save('empty', 'hanseokbot_node grip', '관리자 그리퍼 열기')   #  예전 기록 'held'로 펜 없이 쓰러 감)
        if close:
            time.sleep(0.3)
            g = self.gap()
            if g is not None:
                PST.save(PST.from_gap(g, self.pen_range), 'hanseokbot_node grip', f'관리자 그리퍼 닫기 (폭 {g:.1f} mm)')
            # 붓펜 범위 안일 때만 감시 시작 (예전 기준 4 mm는 범위 6.5~13과 달라, 4~6.5 mm로 닫히면 바로 낙하로 뜸)
            if self.watcher and g is not None and self.pen_range[0] <= g <= self.pen_range[1]:
                self.watcher.held_gap = g

    def stop_motion(self):
        self._call('stop', stop_mode=1)                    # DR_QSTOP (화면 정지 버튼과 같은 값)

    def pause_motion(self):
        self._call('pause')

    def resume_motion(self):
        self._call('resume')

    def wait_reconnect(self, timeout_s):
        """드라이버 끊김(E3) 뒤 다시 붙을 때까지. 감시 일꾼이 끊김 토픽을 못 보면 상태 조회가 되는지로 판단 [확인 필요]."""
        end = time.monotonic() + timeout_s
        while time.monotonic() < end:
            try:
                if self.r.D.get_robot_state() not in (None, -1):   # [확인 필요] 끊긴 동안 이 호출이 멈추지 않는지
                    if self.watcher:
                        self.watcher.disconnected = False
                    return True
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.5)
        return False


# ---------------------------------------------------------------- 감시 일꾼

class Watcher:
    """토픽만 읽고 '멈춰야 함' 깃발만 세운다 (서비스는 부르지 않음, FSM_DESIGN 6절).
    - /onrobot_joint_states: 그리퍼 폭 (구독 하나를 계속 둠). 쥔 폭보다 drop_mm 넘게 줄면 붓펜 낙하(E6)
    - 드라이버 끊김 토픽: 받으면 disconnected = True (FSM은 다음 동작 실패로 E3을 만남) [토픽 이름·타입 확인 필요]
    """
    pen_range = None                       # RealIO.connect가 robot.yaml gripper.pen_gap_mm로 채움 (범위 밖 = 빠짐, #31)
    drop_hold_s = 0.3                      # 낙하 조건이 이 시간 넘게 이어질 때만 E6 (폭 토픽 한 번 튄 값으로 멈추지 않게, 12/15)
    _bad_since = None

    def __init__(self, node, drop_mm=1.5, joint_topic='/onrobot_joint_states',
                 disconnect_topic=f'{T.DSR_NS}/robot_disconnection'):
        self.node = node
        self.drop_mm = drop_mm
        self._w = None
        self._t = 0.0
        self.held_gap = None
        self.disconnected = False
        self.fsm = None
        self._lock = threading.Lock()
        self._q = self._moved_t = None
        try:
            from sensor_msgs.msg import JointState as _JS
            node.create_subscription(_JS, f'{T.DSR_NS}/joint_states', self._on_arm, 10)
        except ImportError:
            pass
        try:
            from sensor_msgs.msg import JointState
            node.create_subscription(JointState, joint_topic, self._on_joint, 10)
        except ImportError:
            node.get_logger().warn('sensor_msgs 없음: 그리퍼 폭 감시 끔')
        try:
            from dsr_msgs2.msg import RobotDisconnection        # [확인 필요] 타입 이름
            node.create_subscription(RobotDisconnection, disconnect_topic, self._on_disc, 10)
        except Exception as e:  # noqa: BLE001
            node.get_logger().warn(f'끊김 토픽 구독 못 함 ({e}) — 끊김은 서비스 응답 없음으로만 앎')

        try:
            from rclpy.qos import DurabilityPolicy, QoSProfile
            from std_msgs.msg import String
            node.create_subscription(String, T.AUTHORITY_TOPIC, self._on_authority,
                                     QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))
        except ImportError:
            pass

    authority = None                       # 제어권: None(드라이버가 알려 주지 않음)·pc·pendant·requesting·denied·handover

    def _on_authority(self, msg):
        self.authority = msg.data

    def attach(self, fsm):
        self.fsm = fsm

    MOVED_RAD = 0.0005                     # 이만큼 넘게 바뀌면 '움직임' (약 0.03°, 멈춰 있을 때 흔들림보다 크게) [확인 필요: 실기 잡음]

    def _on_arm(self, msg):
        q = {k: v for k, v in zip(msg.name, msg.position) if not k.startswith('rg2_')}   # 그리퍼 폭 떨림은 팔 움직임이 아님
        if self._q is None or any(abs(v - self._q.get(k, v)) > self.MOVED_RAD for k, v in q.items()):
            if self._q is not None:
                self._moved_t = time.monotonic()
            self._q = q

    def last_moved(self):
        """팔 관절이 마지막으로 움직인 시각(monotonic). 모르면 None (dsr_robot.BoundedRclpy)"""
        return self._moved_t

    @staticmethod
    def joint_to_width(j):
        L1, L3, t1, t3, dy = 0.108505, 0.055, 1.41371, 0.76794, -0.0144     # gripper.width_now와 같은 RG2 값
        return (math.cos(j + t3) * L3 + dy + L1 * math.cos(t1)) * 2 * 1000

    def width(self, max_age=2.0):
        with self._lock:
            if self._w is None or time.monotonic() - self._t > max_age:
                return None
            return self._w

    def _on_joint(self, msg):
        if not msg.position:
            return
        w = self.joint_to_width(msg.position[0])
        with self._lock:
            self._w, self._t = w, time.monotonic()
        self.check_drop(w)

    def check_drop(self, w, pad=5.0, now=None):
        fsm, held = self.fsm, self.held_gap
        if fsm is None or held is None or fsm.pen_at != F.PenAt.HAND or fsm.pen_dropped:
            self._bad_since = None
            return
        g = w - 2 * pad
        # 붓펜 범위(robot.yaml gripper.pen_gap_mm)가 있으면 범위 밖일 때만 빠짐 (빠지면 빈손 2.7 mm까지 닫힘).
        # '쥔 폭보다 drop_mm 줄면' 규칙은 범위를 모를 때만: 쥔 채 붓펜이 조금 밀려 폭이 1.5 mm 줄어도 낙하로 뜨던 것 (12/15)
        if self.pen_range is not None:
            bad = not (self.pen_range[0] <= g <= self.pen_range[1])
        else:
            bad = g < held - self.drop_mm
        if not bad:
            self._bad_since = None
            return
        now = time.monotonic() if now is None else now
        if self._bad_since is None:                        # 처음 본 이상한 값: 이어지는지 본다
            self._bad_since = now
            return
        if now - self._bad_since < self.drop_hold_s:
            return
        self._bad_since = None
        self.held_gap = None
        try:
            import pen_state as PST
            PST.save('empty', 'hanseokbot_node', f'붓펜 빠짐: 폭 {held:.1f} → {g:.1f} mm')
        except Exception:  # noqa: BLE001
            pass
        fsm.raise_fault(F.RobotFault('E6', f'붓펜 낙하 (폭 {held:.1f} → {g:.1f} mm)'))

    def _on_disc(self, msg):
        self.disconnected = True
        if self.fsm is not None:
            self.fsm.raise_fault(F.CommLost('드라이버 끊김 토픽'))
