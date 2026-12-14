"""Add glyphs from a hangul-writer reference (all 11,172 syllables) to the adopted reference.

usage: python3 merge_reference.py BASE.strokes.json HW.strokes.json CHARS OUT.strokes.json
Existing glyphs in BASE are kept; only CHARS missing from BASE are taken from HW (print-form medians).
"""
import json
import sys

base_p, hw_p, chars, out_p = sys.argv[1:5]
base = json.load(open(base_p, encoding='utf-8'))
hw = json.load(open(hw_p, encoding='utf-8'))['glyphs']
added = [c for c in chars if c not in base['glyphs']]
for c in added:
    base['glyphs'][c] = hw[c]
base['name'] = base.get('name', '') + '+hw-ext'
base['description'] = (base.get('description', '') + f' | +{len(added)} glyphs from hangul-writer cb82afa (MIT): {"".join(added)}').strip(' |')
json.dump(base, open(out_p, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
print(f'{len(base["glyphs"])} glyphs, added {len(added)}: {"".join(added)}')
