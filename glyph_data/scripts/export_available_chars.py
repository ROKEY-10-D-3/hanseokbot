"""Export the Hangul syllables the robot can write (adopted glyphData) for the HMI input check.

The HMI blocks any syllable that is not in this list ("아직 쓸 수 없는 글자예요").
Run again whenever the adopted candidate (data/adopted.json -> robot_glyphs) changes:
  python3 scripts/export_available_chars.py                 # -> ../hmi/static/available_chars.json
  python3 scripts/export_available_chars.py --check         # exit 1 if the exported file is out of date
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT.parent / 'hmi' / 'static' / 'available_chars.json'


def is_syllable(ch):
    return len(ch) == 1 and 0xAC00 <= ord(ch) <= 0xD7A3


def build(adopted_path):
    adopted = json.loads(adopted_path.read_text())
    glyph_path = ROOT / adopted['robot_glyphs']
    raw = glyph_path.read_bytes()
    glyphs = json.loads(raw)
    chars = ''.join(sorted(k for k, v in glyphs.items() if is_syllable(k) and v.get('s')))
    return {
        'note': '로봇이 쓸 수 있는 한글 글자(채택 glyphData 기준). glyph_data/scripts/export_available_chars.py가 만든 파일이니 직접 고치지 말 것.',
        'adopted': adopted.get('name', ''),
        'source': str(glyph_path.relative_to(ROOT.parent)) if glyph_path.is_relative_to(ROOT.parent) else str(glyph_path),
        'source_sha256': hashlib.sha256(raw).hexdigest(),
        'count': len(chars),
        'chars': chars,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--adopted', type=Path, default=ROOT / 'data' / 'adopted.json')
    ap.add_argument('--out', type=Path, default=DEFAULT_OUT)
    ap.add_argument('--check', action='store_true', help='compare with the existing file instead of writing')
    a = ap.parse_args()

    data = build(a.adopted)
    text = json.dumps(data, ensure_ascii=False, indent=1) + '\n'
    if a.check:
        cur = a.out.read_text() if a.out.exists() else ''
        if cur != text:
            print(f'{a.out}: out of date (adopted {data["count"]} chars) -> run without --check', file=sys.stderr)
            return 1
        print(f'{a.out}: up to date ({data["count"]} chars)')
        return 0
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(text)
    print(f'wrote {a.out} ({data["count"]} chars from {data["source"]})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
