"""Robot-friendly clean-up of a glyphData (src/gungseo_strokes/smooth.py) + motion metrics before/after.

usage: python3 scripts/smooth_strokes.py IN_glyphData.json outputs/<새 실행명> [--slope 0.8] [--xy-sigma 0]
writes OUT/glyphData_best.json (all chars), OUT/glyphData_best_hangul.json (Hangul only), OUT/motion.md, OUT/RUN.txt
motion metrics (resampled every 60 fu ≈ 1.5 mm at 25 mm cells):
  turn90 / turn150 = strokes with a turn > 90° / > 150° (back-tracking), wzero = strokes with interior width < 0.2 × median,
  wjump = strokes whose width changes > 40 fu within 60 fu of path (depth jump),
  slope_p99 = 99th percentile over strokes of the largest width change per path length (fu/fu, over 60 fu).
  Rough robot scale (25 mm cell, brush_lut 2026-12-13, 추정): slope 1 ≈ 0.55 mm depth per mm of path ≈ 11 mm/s up/down at 20 mm/s
"""
import hashlib, json, subprocess, sys
from datetime import datetime
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from gungseo_strokes.smooth import clean_glyph  # noqa: E402


def motion(data, step=60.0):
    n = t90 = t150 = wz = wj = 0; sl = []
    for G in data.values():
        for s in G['s']:
            p = np.asarray(s['p'], float); n += 1
            if len(p) < 2:
                continue
            d = np.r_[0, np.cumsum(np.hypot(*np.diff(p[:, :2], axis=0).T))]
            med = np.median(p[:, 2])
            if med > 0 and len(p) > 2 and (p[1:-1, 2] < 0.2 * med).any():
                wz += 1
            if d[-1] < step:
                continue
            t = np.arange(0, d[-1], step); q = np.stack([np.interp(t, d, p[:, k]) for k in range(3)], 1)
            if len(q) >= 3:
                v = np.diff(q[:, :2], axis=0); nv = np.linalg.norm(v, axis=1)
                c = (v[:-1] * v[1:]).sum(1) / np.maximum(nv[:-1] * nv[1:], 1e-9)
                a = np.degrees(np.arccos(np.clip(c, -1, 1)))
                t90 += (a > 90).any(); t150 += (a > 150).any()
            if len(q) >= 2:
                dw = np.abs(np.diff(q[:, 2]))
                wj += bool((dw > 40).any()); sl.append(dw.max() / step)
    return dict(strokes=n, turn90=int(t90), turn150=int(t150), wzero=int(wz), wjump=int(wj),
                slope_p99=round(float(np.percentile(sl, 99)), 2))


def is_hangul(c):
    return 0xAC00 <= ord(c) <= 0xD7A3


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    opt = lambda k, v: float(sys.argv[sys.argv.index(k) + 1]) if k in sys.argv else v
    slope, xys = opt('--slope', 0.8), opt('--xy-sigma', 0.0)
    if out.exists():
        sys.exit(f'{out} 이미 있음 — 새 실행명을 쓰세요')
    out.mkdir(parents=True)
    d = json.loads(src.read_text())
    res, nh, nt, nc = {}, 0, 0, 0
    for c, g in d.items():
        res[c], h, t, k = clean_glyph(g, slope=slope, xy_sigma=xys)
        if is_hangul(c):
            nh += h; nt += t; nc += k
    (out / 'glyphData_best.json').write_text(json.dumps(res, ensure_ascii=False))
    han = {c: g for c, g in res.items() if is_hangul(c)}
    (out / 'glyphData_best_hangul.json').write_text(json.dumps(han, ensure_ascii=False))
    before = motion({c: g for c, g in d.items() if is_hangul(c)}); after = motion(han)
    rows = ['| 지표 | 전 | 후 |', '|---|---|---|'] + [f'| {k} | {before[k]} | {after[k]} |' for k in before]
    sp = getattr(clean_glyph, 'splits', 0)
    (out / 'motion.md').write_text(f'# 동선 지표 (한글 {len(han)}자)\n\n기둥→받침 ㄱ 가로 나눔 {sp}곳, 머리 되짚기 자름 {nh}획, 꼬리 {nt}획, 중간 짧은 되짚기 {nc}곳\n\n' + '\n'.join(rows) + '\n')
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    commit = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    (out / 'RUN.txt').write_text(
        f'실행: {out.name} ({datetime.now():%Y-%m-%d %H:%M}, 커밋 {commit})\n입력: {src} sha256 {sha(src)}…\n'
        f'명령: python3 scripts/smooth_strokes.py {src} {out} --slope {slope} --xy-sigma {xys}\n'
        f'설정: smooth.py 기둥→받침 ㄱ 가로 나눔(S0), 머리·꼬리 되짚기(150 fu 안, 150°) 자름, 중간 짧은 되짚기(cut_once) 자름, 폭 0 메움·기울기 {slope}(위·아래 포락선 평균), 중심선 가우스 {xys} fu(0 = 안 함, 50° 꺾임 유지), Douglas-Peucker 1 fu(폭 3)\n'
        f'출력: glyphData_best.json sha256 {sha(out / "glyphData_best.json")}…\n')
    print(f'{out}: 기둥→ㄱ 나눔 {getattr(clean_glyph, "splits", 0)}곳, 머리 {nh}획·꼬리 {nt}획·중간 {nc}곳 자름'); print('\n'.join(rows))


if __name__ == '__main__':
    main()
