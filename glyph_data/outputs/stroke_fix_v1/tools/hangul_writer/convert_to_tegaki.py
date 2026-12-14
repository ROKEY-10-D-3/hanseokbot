"""hw_medians.json (from dump.ts: node dump.js) -> Tegaki tegaki-stroke-order reference.
hangul-writer: 1024 box, y up, baseline ~0  ->  Tegaki: 1000/em, y down, baseline 0."""
import json, sys
d = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "hw_medians.json"))
S = 1000 / 1024
g = {c: [[[round(x * S, 1), round(-y * S, 1)] for x, y in m] for m in v["medians"]] for c, v in d.items() if "가" <= c <= "힣"}
json.dump({"format": "tegaki-stroke-order", "version": 1, "name": "hangul-writer-11172",
           "description": "mirodn/hangul-writer (MIT) jamo medians composed by its syllable rules; print-form order, ㅈ3 ㅊ4.",
           "glyphs": g}, open("hangul-writer.strokes.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print(len(g))
