"""plot_paper_layout.py — 정렬 방식(top_left·center·block)을 같은 문구로 나란히 그린 비교 그림(SVG)

  python3 ros2_ws/tools/plot_paper_layout.py                       # docs/2026-12-14/img/paper_layout_compare.svg
  python3 ros2_ws/tools/plot_paper_layout.py --name "" --out /tmp/x.svg   # 이름 없이
  python3 ros2_ws/tools/plot_paper_layout.py --case "봇" --case "사랑해 대한민국"

좌표는 paper_layout.arrange() 결과 그대로(viewBox 단위 = mm). 글꼴은 조선궁서체 원본(glyph_data/data/chosun_gs/chosun.ttf)을
상대 경로로 불러온다(브라우저에서 열 때). 화면 글꼴과 로봇 획은 굵기가 달라 위치만 근사.
"""
from __future__ import annotations

import argparse
import os
from html import escape
from pathlib import Path

import paper_layout as P

ROOT = Path(__file__).resolve().parents[2]
FONT = ROOT / 'glyph_data/data/chosun_gs/chosun.ttf'
DEFAULT_CASES = [('1자', '봇'), ('6자', '대한민국만세'), ('띄어쓰기 8칸', '사랑해 대한민국'),
                 ('띄어쓰기 12칸', '하늘과 바람과 별과 시'), ('18자 (최대)', '동해물과백두산이마르고닳도록하느님이')]
TITLES = {'top_left': '① 왼쪽 위 시작 (지금 방식)', 'center': '② 가운데 정렬 (추천)', 'block': '③ 덩어리 가운데 + 줄 왼쪽 맞춤'}
GAP, LEFT, TOP = 14.0, 46.0, 22.0


def panel(r, spec, ox, oy):
    ax, ay, aw, ah = spec.area
    out = [f'<g transform="translate({ox:g},{oy:g})">',
           f'<rect x="0" y="0" width="{spec.paper_w:g}" height="{spec.paper_h:g}" class="paper"/>',
           f'<rect x="{ax:g}" y="{ay:g}" width="{aw:g}" height="{ah:g}" class="area"/>',
           f'<line x1="{spec.paper_w / 2:g}" y1="0" x2="{spec.paper_w / 2:g}" y2="{spec.paper_h:g}" class="mid"/>',
           f'<line x1="0" y1="{spec.paper_h / 2:g}" x2="{spec.paper_w:g}" y2="{spec.paper_h / 2:g}" class="mid"/>']
    for c in r['cells']:
        s = c['size']
        out.append(f'<rect x="{c["x"]:g}" y="{c["y"]:g}" width="{s:g}" height="{s:g}" class="cell {c["role"]}"/>')
        out.append(f'<text x="{c["x"] + s / 2:g}" y="{c["y"] + 0.88 * s:g}" font-size="{s:g}" '
                   f'class="ch {c["role"]}">{escape(c["ch"])}</text>')
    if r['bbox']:
        x0, y0, x1, y1 = r['bbox']
        l, rt = x0 - ax, ax + aw - x1
        t, b = y0 - ay, ay + ah - y1
        out.append(f'<text x="{spec.paper_w / 2:g}" y="{spec.paper_h - 6:g}" class="dim">'
                   f'남는 여백 좌 {l:.0f} · 우 {rt:.0f} · 위 {t:.0f} · 아래 {b:.0f} mm</text>')
    if not r['ok']:
        out.append(f'<text x="{spec.paper_w / 2:g}" y="12" class="err">{escape(r["errors"][0])}</text>')
    out.append('</g>')
    return out


def make_svg(cases, name, spec, out_path):
    w = LEFT + len(P.MODES) * (spec.paper_w + GAP)
    h = TOP + len(cases) * (spec.paper_h + GAP)
    font = os.path.relpath(FONT, Path(out_path).resolve().parent)
    lines = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:g} {h:g}" width="{w * 3:g}" height="{h * 3:g}">',
             '<style>',
             f"@font-face{{font-family:'ChosunGs';src:url('{font}')}}",
             '.paper{fill:#fbf7ee;stroke:#c9bfa8;stroke-width:.5}.area{fill:none;stroke:#b9ad92;stroke-width:.4;'
             'stroke-dasharray:2 1.5}.mid{stroke:#e0d6c2;stroke-width:.3;stroke-dasharray:1 1}'
             '.cell{fill:none;stroke-width:.3}.cell.text{stroke:#d8cdb5}.cell.name{stroke:#c98b7a}'
             ".ch{font-family:'ChosunGs',serif;text-anchor:middle;fill:#1d1a16}.ch.name{fill:#3a2a22}"
             '.dim,.lbl,.ttl,.err{font-family:sans-serif;text-anchor:middle}.dim{font-size:5px;fill:#8a806c}'
             '.err{font-size:6px;fill:#d9534f}.ttl{font-size:8px;font-weight:700;fill:#333}'
             '.lbl{font-size:6.5px;fill:#333}.bg{fill:#fff}',
             '</style>', f'<rect class="bg" width="{w:g}" height="{h:g}"/>']
    for j, mode in enumerate(P.MODES):
        lines.append(f'<text x="{LEFT + j * (spec.paper_w + GAP) + spec.paper_w / 2:g}" y="{TOP - 8:g}" '
                     f'class="ttl">{escape(TITLES[mode])}</text>')
    for i, (label, text) in enumerate(cases):
        oy = TOP + i * (spec.paper_h + GAP)
        lines.append(f'<text x="{LEFT / 2:g}" y="{oy + spec.paper_h / 2:g}" class="lbl">{escape(label)}</text>')
        for j, mode in enumerate(P.MODES):
            lines += panel(P.arrange(text, name, spec, mode), spec, LEFT + j * (spec.paper_w + GAP), oy)
    lines.append('</svg>')
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text('\n'.join(lines) + '\n', encoding='utf-8')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--name', default='한석봇', help='이름(서명). ""이면 이름 없이')
    ap.add_argument('--case', action='append', help='비교할 문구 (여러 번). 없으면 1자·6자·띄어쓰기·18자')
    ap.add_argument('--out', default=str(ROOT / 'docs/2026-12-14/img/paper_layout_compare.svg'))
    a = ap.parse_args()
    cases = [(f'{len(t)}칸', t) for t in a.case] if a.case else DEFAULT_CASES
    make_svg(cases, a.name, P.PaperSpec(), a.out)
    print(a.out)


if __name__ == '__main__':
    main()
