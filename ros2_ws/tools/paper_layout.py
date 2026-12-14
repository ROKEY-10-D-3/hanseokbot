"""paper_layout.py — A5 화선지 위 글자 칸 배치(정렬) 계산. 순수 함수, 표준 라이브러리만 씀.

입력: 문구, 이름(서명, 없어도 됨), 칸 설정(PaperSpec) → 출력: 글자마다 칸 좌표 [mm].
화면(관람객 미리보기·관리자 앱)과 로봇(write_text.py)은 이 결과를 그대로 가져다 쓴다.

  python3 ros2_ws/tools/paper_layout.py "사랑해 대한민국" --name 한석봇              # 추천 배치(center), JSON
  python3 ros2_ws/tools/paper_layout.py "사랑해 대한민국" --name 한석봇 --mode top_left
  python3 ros2_ws/tools/paper_layout.py 동해물과 --robot-yaml ros2_ws/config/robot.yaml   # 칸 설정을 robot.yaml에서

좌표계 (paper.py·paper.js와 같음): 종이 왼쪽 위가 원점, x 오른쪽, y 아래 [mm]. 각 칸의 x·y는 칸 왼쪽 위.
로봇 write_text.layout()의 (u_left, v_top)는 아래가 원점이라 u = x, v_top = 종이 세로 − y (to_robot()).
글자 위쪽(em −880)이 칸 위에 오고, 먹은 칸 위에서 ink_bottom × 칸(1.02)까지 내려온다(write_text.INK_BOTTOM).

정렬 방식(mode)
  top_left  지금 방식. 왼쪽 위 칸부터 6칸씩 채우고 줄을 넘김(띄어쓰기도 한 칸, 줄 처음의 띄어쓰기도 칸 차지).
            문구 칸 좌표가 write_text.layout()과 똑같다. 이름은 쓰기 영역 오른쪽 아래.
  center    [추천] 어절(띄어쓰기) 단위로 줄을 나누고 줄마다 가로 가운데, 문구+이름 덩어리를 세로 가운데.
            이름은 마지막 줄 아래, 문구 덩어리 오른쪽 끝에 맞춤(낙관 자리).
  block     center처럼 줄을 나누되 줄은 왼쪽 맞춤, 덩어리 전체를 가로·세로 가운데. 이름은 덩어리 오른쪽 아래.

줄 나누기(center·block): 한 줄 폭이 쓰기 영역 가로(170 mm)를 넘지 않게 어절 단위로 나누되, 줄 수가 가장 적고
줄 길이가 고른 나누기를 고름(마지막 줄에 한 글자만 남지 않게). 줄 안 띄어쓰기는 반 칸. 한 줄보다 긴 어절은 고르게 자름. 어절 단위로 3줄을 넘으면 글자 단위(top_left처럼 6칸씩, 줄 끝 띄어쓰기는 버림)로 다시 나눔.
→ 띄어쓰기 포함 18칸 이하 문구는 어느 방식이든 들어간다(HMI 최대 칸 수 검사 layout.json max_cells는 그대로 유효).
"""
from __future__ import annotations

import argparse
import json
import math
from dataclasses import asdict, dataclass, replace
from pathlib import Path

MODES = ('top_left', 'center', 'block')
EPS = 1e-6


@dataclass(frozen=True)
class PaperSpec:
    """칸 설정. 기본값 = robot.yaml(writing·paper) = hmi/static/layout.json (A5 210×148, 여백 20, 칸 25)."""
    paper_w: float = 210.0
    paper_h: float = 148.0
    margin: float = 20.0         # 상하좌우 같음 (robot.yaml paper.margin_mm)
    cell: float = 25.0           # 문구 글자 칸 [mm] (writing.cell_mm)
    line_ratio: float = 1.15     # 줄 간격 = 칸 × 이 값 (writing.line_ratio) → 28.75 mm
    ink_bottom: float = 1.02     # 먹이 칸 위에서 이 배수만큼 내려옴 (write_text.INK_BOTTOM)
    space_ratio: float = 0.5     # 줄 안 띄어쓰기 폭 = 칸 × 이 값 (center·block만. top_left는 늘 한 칸)
    name_ratio: float = 0.8      # 이름 칸 = 문구 칸 × 이 값 → 20 mm (실기 최소 경험 크기. 더 작게는 확인 필요)
    name_gap: float = 4.0        # 문구 마지막 줄 먹 아래 ~ 이름 칸 위 [mm]

    @property
    def line(self):
        return self.cell * self.line_ratio

    @property
    def name_cell(self):
        return self.cell * self.name_ratio

    @property
    def area(self):
        """쓰기 영역 (x, y, w, h)"""
        m = self.margin
        return m, m, self.paper_w - 2 * m, self.paper_h - 2 * m

    @property
    def cols(self):
        return max(0, int(self.area[2] // self.cell + 1e-9))

    @property
    def rows(self):
        """write_text.grid()와 같은 식"""
        h = self.area[3]
        return max(0, int((h - self.ink_bottom * self.cell) // self.line + 1 + 1e-9))

    @property
    def max_cells(self):
        return self.cols * self.rows


def spec_from_robot_yaml(path, **over):
    """robot.yaml의 writing·paper로 PaperSpec (export_layout.layout_info()와 같은 값)"""
    import yaml
    cfg = yaml.safe_load(Path(path).read_text(encoding='utf-8'))
    w, p = cfg.get('writing') or {}, cfg['paper']
    pw, ph = p['size_mm']
    return replace(PaperSpec(paper_w=float(pw), paper_h=float(ph), margin=float(p['margin_mm']),
                             cell=float(w.get('cell_mm', 25.0)), line_ratio=float(w.get('line_ratio', 1.15))), **over)


def spec_from_layout_json(path, **over):
    """hmi/static/layout.json으로 PaperSpec (화면 쪽에서 쓰는 값)"""
    d = json.loads(Path(path).read_text(encoding='utf-8'))
    pw, ph = d['paper_mm']
    return replace(PaperSpec(paper_w=float(pw), paper_h=float(ph), margin=float(d['margin_mm']),
                             cell=float(d['cell_mm']), line_ratio=float(d['line_mm']) / float(d['cell_mm'])), **over)


def clean(text):
    """앞뒤 공백 제거, 연속 공백은 하나로 (HMI word.js·paper.py clean_text와 같은 규칙)"""
    return ' '.join(str(text or '').split())


# ───────── 줄 나누기 ─────────

def _width(s, spec):
    return sum(spec.cell * (spec.space_ratio if ch == ' ' else 1.0) for ch in s)


def _split_long(words, n):
    """한 줄(n칸)보다 긴 어절은 고르게 자른 조각으로 (8자 → 4+4, 18자 → 6+6+6)"""
    out = []
    for w in words:
        size = math.ceil(len(w) / math.ceil(len(w) / n)) if w else 1
        out += [w[i:i + size] for i in range(0, len(w), size)]
    return out


def _wrap_words(text, spec):
    """어절 단위 줄 나누기. 줄 수가 가장 적은 나누기 중에서 가장 긴 줄이 가장 짧은(줄 길이가 고른) 것을 고른다.
    (앞에서부터 채우면 '하늘과 / 바람과 별과 / 시'처럼 마지막 줄에 한 글자만 남는 일이 생김)"""
    aw = spec.area[2] + EPS
    words = _split_long(text.split(' '), max(1, spec.cols))
    n = len(words)
    best = {n: (0, 0.0, 0.0, None)}          # i → (줄 수, 가장 긴 줄, 줄 폭 제곱합, 다음 줄 시작) : words[i:]를 나눈 최선
    for i in range(n - 1, -1, -1):
        cand = None
        for j in range(i + 1, n + 1):
            w = _width(' '.join(words[i:j]), spec)
            if w > aw and j > i + 1:
                break
            k, mx, sq, _ = best[j]
            key = (k + 1, max(mx, w), sq + w * w)   # 줄 수 ↓, 가장 긴 줄 ↓, 줄 폭 제곱합 ↓(고르게)
            if cand is None or key < cand[:3]:
                cand = (*key, j)
        best[i] = cand
    lines, i = [], 0
    while i < n:
        j = best[i][3]
        lines.append(' '.join(words[i:j]))
        i = j
    return lines


def _wrap_chars(text, spec):
    """글자 단위로 cols칸씩 (줄 처음·끝의 띄어쓰기는 버림)"""
    n = max(1, spec.cols)
    lines = [text[i:i + n].strip(' ') for i in range(0, len(text), n)]
    return [s for s in lines if s]


def wrap(text, spec):
    """center·block 줄 나누기: 어절 단위 → 줄 수를 넘으면 글자 단위. → (줄 목록, 'word' | 'char')"""
    text = clean(text)
    if not text:
        return [], 'word'
    lines = _wrap_words(text, spec)
    if len(lines) <= spec.rows:
        return lines, 'word'
    return _wrap_chars(text, spec), 'char'


# ───────── 배치 ─────────

def _line_cells(s, x0, y, spec, line_no, role='text', size=None):
    size = spec.cell if size is None else size
    out, x = [], x0
    for ch in s:
        w = size * (spec.space_ratio if ch == ' ' else 1.0)
        if ch != ' ':
            out.append({'ch': ch, 'role': role, 'line': line_no, 'x': x, 'y': y, 'size': size})
        x += w
    return out


def _text_block_height(n_lines, spec):
    return 0.0 if n_lines == 0 else (n_lines - 1) * spec.line + spec.ink_bottom * spec.cell


def _name_height(name, spec):
    return 0.0 if not name else spec.ink_bottom * spec.name_cell


def _overlap(a, b, spec):
    """두 칸 목록의 먹 범위(칸 × ink_bottom)가 겹치는지"""
    def box(c):
        return c['x'], c['y'], c['x'] + c['size'], c['y'] + spec.ink_bottom * c['size']
    for p in map(box, a):
        for q in map(box, b):
            if p[0] < q[2] - EPS and q[0] < p[2] - EPS and p[1] < q[3] - EPS and q[1] < p[3] - EPS:
                return True
    return False


def arrange(text, name='', spec=None, mode='center'):
    """문구·이름의 칸 배치.

    → {'mode', 'spec', 'text', 'name', 'lines', 'wrap', 'cells', 'bbox', 'ok', 'errors'}
      cells: [{'ch', 'role': 'text'|'name', 'line', 'x', 'y', 'size'}]  (띄어쓰기는 칸을 비우므로 목록에 없음)
             x·y = 칸 왼쪽 위 [mm, 종이 왼쪽 위 원점, y 아래], size = 칸 한 변 [mm]
      bbox:  먹이 닿는 범위 (x0, y0, x1, y1) [mm]
      ok:    모든 칸이 쓰기 영역 안이면 True. 아니면 errors에 이유 (로봇은 ok가 False면 거절해야 함)
    """
    spec = spec or PaperSpec()
    if mode not in MODES:
        raise ValueError(f'정렬 방식 {mode!r}는 없음 ({", ".join(MODES)})')
    if spec.cols < 1 or spec.rows < 1:
        raise ValueError(f'칸 {spec.cell} mm가 쓰기 영역 {spec.area[2]}×{spec.area[3]} mm보다 큼')
    name = clean(name).replace(' ', '')
    ax, ay, aw, ah = spec.area
    errors = []

    if mode == 'top_left':
        raw = str(text or '')               # 지금 방식: 입력 그대로 (공백도 칸), write_text.layout()과 같음
        n = spec.cols
        lines = [raw[i:i + n] for i in range(0, len(raw), n)]
        how = 'cell'
        cells = []
        for i, s in enumerate(lines):
            for j, ch in enumerate(s):
                if ch != ' ':
                    cells.append({'ch': ch, 'role': 'text', 'line': i + 1,
                                  'x': ax + j * spec.cell, 'y': ay + i * spec.line, 'size': spec.cell})
        if name:                             # 쓰기 영역 오른쪽 아래 (칸 격자 오른쪽 끝에 맞춤)
            nc = spec.name_cell
            right = ax + spec.cols * spec.cell
            y = ay + ah - spec.ink_bottom * nc
            cells += _line_cells(name, right - len(name) * nc, y, spec, len(lines) + 1, 'name', nc)
    else:
        lines, how = wrap(text, spec)
        th = _text_block_height(len(lines), spec)
        nh = _name_height(name, spec)
        total = th + (spec.name_gap if lines and name else 0.0) + nh
        top = ay + (ah - total) / 2
        widths = [_width(s, spec) for s in lines]
        bw = max(widths, default=0.0)
        bx = ax + (aw - bw) / 2                              # 덩어리 왼쪽
        cells = []
        for i, (s, w) in enumerate(zip(lines, widths)):
            x0 = ax + (aw - w) / 2 if mode == 'center' else bx
            cells += _line_cells(s, x0, top + i * spec.line, spec, i + 1)
        if name:
            nc = spec.name_cell
            nw = len(name) * nc
            if lines:
                right = bx + bw                               # 문구 덩어리 오른쪽 끝에 맞춤
                nx = right - nw if nw <= bw else ax + (aw - nw) / 2   # 이름이 문구보다 넓으면 가운데
                ny = top + th + spec.name_gap
            else:
                nx, ny = ax + (aw - nw) / 2, top
            cells += _line_cells(name, nx, ny, spec, len(lines) + 1, 'name', nc)

    if len(lines) > spec.rows:
        errors.append(f'문구가 {len(lines)}줄: 최대 {spec.rows}줄 (띄어쓰기 포함 최대 {spec.max_cells}칸)')
    if name and len(name) * spec.name_cell > aw + EPS:
        errors.append(f'이름 {len(name)}자가 한 줄({int(aw // spec.name_cell)}자)을 넘음')
    for c in cells:
        x1, y1 = c['x'] + c['size'], c['y'] + spec.ink_bottom * c['size']
        if c['x'] < ax - EPS or c['y'] < ay - EPS or x1 > ax + aw + EPS or y1 > ay + ah + EPS:
            errors.append(f"{c['ch']}({c['role']} {c['line']}줄)이 쓰기 영역 밖")
            break
    if _overlap([c for c in cells if c['role'] == 'text'], [c for c in cells if c['role'] == 'name'], spec):
        errors.append('이름이 문구와 겹침')

    if cells:
        bbox = (min(c['x'] for c in cells), min(c['y'] for c in cells),
                max(c['x'] + c['size'] for c in cells), max(c['y'] + spec.ink_bottom * c['size'] for c in cells))
    else:
        bbox = None
    for c in cells:
        c['x'], c['y'] = round(c['x'], 3), round(c['y'], 3)
    return {'mode': mode, 'spec': asdict(spec), 'text': str(text or ''), 'name': name, 'lines': lines, 'wrap': how,
            'cells': cells, 'bbox': None if bbox is None else tuple(round(v, 3) for v in bbox),
            'ok': not errors, 'errors': errors}


def to_robot(cell, spec=None):
    """칸 하나 → write_text 좌표 (u_left, v_top, size) [mm, 종이 왼쪽 아래 원점, v 위]"""
    spec = spec or PaperSpec()
    return cell['x'], spec.paper_h - cell['y'], cell['size']


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('text', help='문구 (띄어쓰기 포함)')
    ap.add_argument('--name', default='', help='이름(서명). 문구보다 작은 칸으로 씀')
    ap.add_argument('--mode', choices=MODES, default='center')
    ap.add_argument('--robot-yaml', help='칸 설정을 robot.yaml(writing·paper)에서 읽음')
    ap.add_argument('--layout-json', help='칸 설정을 hmi/static/layout.json에서 읽음')
    ap.add_argument('--name-ratio', type=float, help='이름 칸 / 문구 칸 (기본 0.8)')
    a = ap.parse_args()
    over = {'name_ratio': a.name_ratio} if a.name_ratio else {}
    if a.robot_yaml:
        spec = spec_from_robot_yaml(a.robot_yaml, **over)
    elif a.layout_json:
        spec = spec_from_layout_json(a.layout_json, **over)
    else:
        spec = PaperSpec(**over)
    print(json.dumps(arrange(a.text, a.name, spec, a.mode), ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
