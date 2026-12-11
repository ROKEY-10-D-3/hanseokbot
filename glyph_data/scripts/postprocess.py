"""Post-process a Tegaki glyphData outside Tegaki (see src/gungseo_strokes/postprocess.py).

usage: python3 scripts/postprocess.py IN_glyphData.json OUT_glyphData.json [--no-drop] [--no-cut]
adopted setting: --no-drop (keep zero-width corner tips, cut short retraces only)
"""
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from gungseo_strokes.postprocess import process  # noqa: E402


def main():
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    drop, cut = '--no-drop' not in sys.argv, '--no-cut' not in sys.argv
    d = json.loads(src.read_text())
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps({c: process(g, drop, cut) for c, g in d.items()}, ensure_ascii=False))
    print('wrote', dst)


if __name__ == '__main__':
    main()
