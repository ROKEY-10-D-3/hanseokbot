"""Export the syllables the HMI should block although glyph data exists (checker errors of the adopted run).

available_chars.json (export_available_chars.py) = syllables the robot CAN write (has strokes).
blocked_chars.json  (this script)                = of those, the ones the checker marks '오류' (wrong stroke
                                                   count / reversed strokes) → the HMI refuses them like missing ones.
'검토' (needs a human look) is NOT blocked, only listed in the file (review) so people can check it by eye.

Source: data/adopted.json "scores" (evaluate.py CSV of the adopted run, column status = 통과 / 검토 / 오류).
Run again whenever the adopted candidate or its scores change (same time as export_available_chars.py):
  python3 scripts/export_blocked_chars.py              # -> ../hmi/static/blocked_chars.json
  python3 scripts/export_blocked_chars.py --check      # exit 1 if the exported file is out of date

The HMI's DB exceptions (관리자 '문구 관리 > 예외 글자') stay separate: those are for staff to block a character
on site. This file is regenerated from data, so do not edit it by hand.
"""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT.parent / 'hmi' / 'static' / 'blocked_chars.json'


def build(adopted_path):
    adopted = json.loads(adopted_path.read_text())
    if not adopted.get('scores'):
        raise SystemExit(f'{adopted_path}: "scores" (evaluate.py CSV) 경로가 없음')
    scores_path = ROOT / adopted['scores']
    raw = scores_path.read_bytes()
    rows = list(csv.DictReader(raw.decode('utf-8').splitlines()))

    def pick(status):
        # 글자 → 검사기가 남긴 이유 (사람이 왜 막혔는지 볼 수 있게)
        return {r['char']: '; '.join(x for x in (r.get('errors'), r.get('reviews')) if x)
                for r in rows if r.get('status') == status}

    blocked, review = pick('오류'), pick('검토')
    return {
        'note': ('로봇 글자 데이터는 있지만 자동 검사기가 오류로 본 글자(획 수·방향이 틀림). HMI가 "아직 쓸 수 없는 글자"로 막는다. '
                 'review는 사람이 봐야 하는 글자로 막지 않는다. glyph_data/scripts/export_blocked_chars.py가 만든 파일이니 직접 고치지 말 것. '
                 '현장에서 손으로 막을 글자는 관리자 문구 관리 > 예외 글자(DB)에.'),
        'adopted': adopted.get('name', ''),
        'source': str(scores_path.relative_to(ROOT.parent)),
        'source_sha256': hashlib.sha256(raw).hexdigest(),
        'count': len(blocked),
        'chars': ''.join(sorted(blocked)),
        'reasons': dict(sorted(blocked.items())),
        'review': dict(sorted(review.items())),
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
            print(f'{a.out}: out of date ({data["count"]} blocked) -> run without --check', file=sys.stderr)
            return 1
        print(f'{a.out}: up to date ({data["count"]} blocked)')
        return 0
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(text)
    print(f'wrote {a.out} ({data["count"]} blocked: {data["chars"]}, review {len(data["review"])}: '
          f'{"".join(data["review"])})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
