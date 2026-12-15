"""Write hmi/static/layout.json: how many cells fit on the paper at the current glyph size.

  python3 ros2_ws/tools/export_layout.py                 # robot.yaml writing.cell_mm (25 → 6 × 3 = 18 cells)
  python3 ros2_ws/tools/export_layout.py --cell-mm 25    # try another size (does not change robot.yaml)

The HMI limits input to max_cells (spaces count: write_text.py leaves a space's cell empty). Same formula as
write_text.grid(), paper and margin from robot.yaml paper. Run again whenever writing.cell_mm or the paper changes.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
import sys  # noqa: E402

sys.path.insert(0, str(HERE))
import write_text_tilt as T  # noqa: E402


def layout_info(cfg, cell=None):
    w, p = cfg.get('writing') or {}, cfg['paper']
    cell = float(cell if cell is not None else w.get('cell_mm', 30.0))
    line = cell * float(w.get('line_ratio', 1.15))
    ncol, nrow = T.grid(p['size_mm'], p['margin_mm'], cell, line)
    return {'note': '로봇이 한 장에 쓸 수 있는 칸 수. ros2_ws/tools/export_layout.py가 만듦 — 직접 고치지 말 것. '
                    '띄어쓰기도 한 칸을 차지함.',
            'cell_mm': cell, 'line_mm': round(line, 2), 'cols': ncol, 'rows': nrow, 'max_cells': ncol * nrow,
            'paper_mm': p['size_mm'], 'margin_mm': p['margin_mm']}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cell-mm', type=float, help='칸 크기 [mm] (기본 robot.yaml writing.cell_mm)')
    ap.add_argument('--out', default=str(ROOT / 'hmi/static/layout.json'))
    a = ap.parse_args()
    cfg = yaml.safe_load((T.CONFIG / 'robot.yaml').read_text(encoding='utf-8'))
    info = layout_info(cfg, a.cell_mm)
    Path(a.out).write_text(json.dumps(info, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(f"{a.out}: 칸 {info['cell_mm']:g} mm → {info['cols']}칸 × {info['rows']}줄 = 최대 {info['max_cells']}칸")


if __name__ == '__main__':
    main()
