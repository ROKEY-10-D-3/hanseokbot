"""Overlay the hand-checked stroke patch onto a Tegaki glyphData file.
Usage: python3 apply_patch.py BASE_glyphData.json glyphData_patch.json OUT_glyphData.json
Each patched glyph replaces the base glyph whole (strokes, timing, "manual": true). Others are kept as they are."""
import json, sys
base = json.load(open(sys.argv[1], encoding="utf-8"))
patch = json.load(open(sys.argv[2], encoding="utf-8"))
out = dict(base)
replaced = [c for c in patch if c in base]; added = [c for c in patch if c not in base]
out.update(patch)
json.dump(out, open(sys.argv[3], "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print(f"base {len(base)} glyphs, replaced {len(replaced)}, added {len(added)} ({''.join(added)}), out {len(out)}")
