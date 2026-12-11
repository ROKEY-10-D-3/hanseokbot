"""Build a rule-fixed tegaki-stroke-order reference from a Tegaki glyphData output.

usage: python3 scripts/build_reference.py glyphData.json OUT.strokes.json NAME
also writes OUT.strokes.glyphData.json (same strokes with widths) for checking before Tegaki.
"""
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from gungseo_strokes.reference import build  # noqa: E402


def main():
    src, dst, name = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    glyphs = json.loads(src.read_text())
    out, log, full = build(glyphs)
    dst.with_suffix('.glyphData.json').write_text(json.dumps(full, ensure_ascii=False))
    dst.write_text(json.dumps({'format': 'tegaki-stroke-order', 'version': 1, 'name': name,
                               'description': f'Rule-fixed stroke order from {src.name} (scripts/build_reference.py)',
                               'glyphs': out}, ensure_ascii=False))
    print('glyphs', len(out), 'split', sum(v['split'] for v in log.values()),
          'reversed', sum(v['reversed'] for v in log.values()), 'reordered', sum(v['reordered'] for v in log.values()))


if __name__ == '__main__':
    main()
