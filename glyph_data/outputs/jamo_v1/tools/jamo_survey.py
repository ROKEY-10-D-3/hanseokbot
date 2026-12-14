"""Survey how one jamo is written across all glyphs (design M0 input, 2026-12-12).

  python3 outputs/jamo_v1/tools/jamo_survey.py GLYPHDATA.json SCORES.csv OUT_DIR [JAMO, default ㄹㅌ]

For ㄹ and ㅌ as initial (초성) and final (받침): take the jamo's strokes by region (final = stroke centroid below
62 % of the glyph height, as checker R3; initial = before the vowel: centroid left of 45 % with a vertical vowel,
above 45 % with a horizontal vowel, not final), write each stroke as a direction code (→ ↓ ← ↑, runs shorter
than 60 fu dropped, ↘↙ counted by the larger component) and group glyphs by the joined code ('|' = pen lift).
Region split is approximate (joined strokes, ㅢ-type layouts): a survey for choosing the standard form, not a rule.
Writes survey.md (groups, counts, checker verdicts) and one picture per jamo/position with up to 6 glyphs per group.
"""
import csv, json, os, subprocess, sys
from collections import defaultdict
from pathlib import Path
import numpy as np
GD = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(GD / 'src'))
from gungseo_strokes.checker import resample  # noqa: E402
from gungseo_strokes.hangul import decompose, VERT, HORI  # noqa: E402

ARROW = {0: '→', 1: '↓', 2: '←', 3: '↑'}


def code(p, min_run=60.0):
    q = resample(np.asarray(p, float)[:, :2], 10.0)
    if len(q) < 2:
        return '·'
    d = np.diff(q, axis=0)
    k = np.where(np.abs(d[:, 0]) >= np.abs(d[:, 1]), np.where(d[:, 0] >= 0, 0, 2), np.where(d[:, 1] >= 0, 1, 3))
    runs = []
    for v, s in zip(k, np.linalg.norm(d, axis=1)):
        if runs and runs[-1][0] == v: runs[-1][1] += s
        else: runs.append([v, s])
    out = []
    for v, s in runs:
        if s >= min_run and (not out or out[-1] != v): out.append(v)
    return ''.join(ARROW[v] for v in out) or '·'


def jamo_strokes(c, g, where):
    S = [s['p'] for s in g['s']]
    pts = np.concatenate([np.asarray(p, float)[:, :2] for p in S]); lo = pts.min(0); sz = np.maximum(pts.max(0) - lo, 1)
    cen = [((np.asarray(p, float)[:, :2].mean(0) - lo) / sz) for p in S]
    ini, vow, fin = decompose(c)
    F = [i for i in range(len(S)) if fin and cen[i][1] > 0.62]
    if where == 'final':
        return [S[i] for i in F]
    if vow in VERT: pick = [i for i in range(len(S)) if i not in F and cen[i][0] < 0.45]
    elif vow in HORI: pick = [i for i in range(len(S)) if i not in F and cen[i][1] < 0.45]
    else: return None
    return [S[i] for i in pick]


def main():
    gpath, spath, out = sys.argv[1], sys.argv[2], Path(sys.argv[3]); out.mkdir(parents=True, exist_ok=True)
    data = json.load(open(gpath)); verdict = {r['char']: r['status'] for r in csv.DictReader(open(spath))}
    md = ['# 자모 쓰기 방식 조사 (설계 M0 자료)', '', f'입력 `{gpath}`, 판정 `{spath}`. 방향 부호: 획마다 → ↓ ← ↑ (60 fu 미만 무시), `|` = 붓 들기.',
          '영역 나누기는 근사(획이 이어진 글자는 섞일 수 있음). 그림: 묶음마다 최대 6자.', '']
    for jamo in (sys.argv[4] if len(sys.argv) > 4 else 'ㄹㅌ'):
        for where, name in (('initial', '초성'), ('final', '받침')):
            groups = defaultdict(list)
            for c, g in data.items():
                if not ('가' <= c <= '힣'): continue
                ini, vow, fin = decompose(c)
                if (where == 'initial' and ini != jamo) or (where == 'final' and fin != jamo): continue
                st = jamo_strokes(c, g, where)
                if st is None: continue
                groups[' | '.join(code(p) for p in st)].append(c)
            tot = sum(len(v) for v in groups.values())
            if not tot: continue
            md += [f'## {jamo} {name} ({tot}자, {len(groups)}가지)', '', '| 묶음 | 쓰기 방식 | 글자 수 | 통과/검토/오류 | 글자 |', '|---|---|---|---|---|']
            order = sorted(groups.items(), key=lambda kv: -len(kv[1]))
            pick = ''
            for n, (sig, cs) in enumerate(order, 1):
                v = [verdict.get(c, '?') for c in cs]
                md.append(f'| {n} | `{sig}` | {len(cs)} | {v.count("통과")}/{v.count("검토")}/{v.count("오류")} | {"".join(cs[:20])}{"…" if len(cs) > 20 else ""} |')
                if n <= 6: pick += ''.join(cs[:6])
            md.append('')
            png = out / f'{jamo}_{name}.png'
            tmp = str(png) + '.col.png'
            subprocess.run(['python3', 'scripts/plot_glyphs.py', tmp, pick, 'g=' + gpath], cwd=GD,
                           env={**os.environ, 'PLOT_DPI': '60'}, stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL, check=True)
            from PIL import Image
            im = Image.open(GD / tmp); w, h = im.size; th = h // len(pick)
            rows, col_of = [], []
            for n, (sig, cs) in enumerate(order[:6]):
                rows.append(cs[:6])
            o = Image.new('RGB', (w * 6, th * len(rows)), 'white'); k = 0
            for r, cs in enumerate(rows):
                for j in range(len(cs)):
                    o.paste(im.crop((0, k * th, w, (k + 1) * th)), (j * w, r * th)); k += 1
            o.save(GD / png); os.remove(GD / tmp)
            md += [f'그림 `{png.name}`: 줄 = 묶음 1~{len(rows)}', '']
    (out / 'survey.md').write_text('\n'.join(md), encoding='utf-8')
    print('\n'.join(md))


if __name__ == '__main__':
    main()
