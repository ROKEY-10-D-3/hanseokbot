"""Assemble the demo-glyph patch: hand fixes first, otherwise the best candidate by the
team checker (통과 > 검토 > 오류, then IoU). Writes:
  demo_glyphData.json        glyphData entries for the demo glyphs (merge into the adopted glyphData)
  demo_reference.strokes.json  the same strokes as a Tegaki stroke-order reference
  demo_status.md             team-checker status table
"""
import json
import sys

sys.path.insert(0, "/home/claude/demo")
sys.argv = ["x", "/mnt/user-data/uploads/unknown/unknown.ttf"]
from eval_demo import DEMO, iou, score  # noqa: E402
import gungseo_strokes.hangul as HG  # noqa: E402
from gungseo_strokes.hangul import standard_strokes  # noqa: E402
HG.CONSONANT_STROKES.update({"ㅈ": 3, "ㅊ": 4})  # team convention adopted 2026-12-11: ㅈ 3획, ㅊ 4획

cands = {
    "final": json.load(open("/home/claude/check/out/glyphData_final.json", encoding="utf-8")),
    "studio": json.load(open("/home/claude/check/studio/glyphData_studio.json", encoding="utf-8")),
    "orig": json.load(open("/mnt/user-data/uploads/unknown/glyphData.json", encoding="utf-8")),
}
fixed = json.load(open("/home/claude/demo/demo_fixed.json", encoding="utf-8"))
fixed.update(json.load(open("/home/claude/add/added_refined.json", encoding="utf-8")))
RANK = {"통과": 0, "검토": 1, "오류": 2}

out, rows = {}, []
for ch in DEMO:
    if ch not in cands["orig"] and ch not in fixed:
        rows.append((ch, "없음", "-", "-", "-", "650자 세트에 없음 → Tegaki 생성 필요", ""))
        continue
    if ch in fixed:
        g, src = fixed[ch], ("외곽선 추적(신규)" if fixed[ch].get("source") == "outline-trace" else "수동 수정")
    else:
        best = None
        for n, d in cands.items():
            st, e, r = score(ch, d[ch])
            key = (RANK[st], len(e), -iou(ch, d[ch]))
            if best is None or key < best[0]:
                best = (key, n)
        g, src = cands[best[1]][ch], {"final": "자동(rebuilt 계열)", "studio": "스튜디오 출력", "orig": "Tegaki 원본"}[best[1]]
    st, e, r = score(ch, g)
    v = iou(ch, g)
    out[ch] = g
    rows.append((ch, st, f"{len(g['s'])}/{standard_strokes(ch)}", f"{v:.4f}", src, "<br>".join(e + r) or "-", ""))

json.dump(out, open("/home/claude/demo/demo_glyphData.json", "w", encoding="utf-8"), ensure_ascii=False)
ref = {"format": "tegaki-stroke-order", "version": 1, "name": "hanseokbot-demo-fix",
       "description": "Demo glyph stroke order, hand-checked (2026-12-11).",
       "glyphs": {c: [[[round(q[0], 1), round(q[1], 1)] for q in s["p"]] for s in g["s"]] for c, g in out.items()}}
json.dump(ref, open("/home/claude/demo/demo_reference.strokes.json", "w", encoding="utf-8"), ensure_ascii=False)

cnt = {}
for r in rows:
    cnt[r[1]] = cnt.get(r[1], 0) + 1
lines = ["| 글자 | 판정 | 획 수(결과/기준) | IoU | 출처 | 남은 지적 |", "|---|---|---|---|---|---|"]
for ch, st, n, v, src, msg, _ in rows:
    lines.append(f"| {ch} | {st} | {n} | {v} | {src} | {msg} |")
open("/home/claude/demo/demo_status.md", "w", encoding="utf-8").write("\n".join(lines) + "\n")
print(cnt)
print("\n".join(lines))
