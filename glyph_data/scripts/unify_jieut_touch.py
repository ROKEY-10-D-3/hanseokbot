"""초성 ㅈ·ㅊ: 삐침(가로 다음 획)이 가로에 닿게 통일 (2026-12-14, 후보).

usage: python3 scripts/unify_jieut_touch.py IN_glyphData.json outputs/<새 실행명>

통일할 모양: [가로 →] [가로에서 시작하는 삐침 ↙] [삐침 가운데(이음점)에서 파임 ↘] (ㅊ은 앞에 점).
v11에서 다른 모양 두 가지:
 (A) 이음 위치 바뀜 (준 중 좋 촌 추 …): 파임이 가로에서 시작해 이음점까지 내려온 뒤 ↘, 삐침은 이음점에서 시작
     → 파임의 [가로 ~ 이음점] 조각을 삐침 앞에 옮긴다. 원래 점만 씀(이음점은 두 획이 같이 씀).
 (B) ∧ (축 충 측 층 촉 총) 또는 주: 삐침이 가로 아래에서 시작하고 가로와 삐침 시작 사이를 긋는 획이 없음
     → 꼭대기 바로 위 가로 점을 삐침 맨 앞에 하나 더한다. 그 사이가 폰트 먹 안일 때만(점 1개 추가, 그 외 점은 그대로).
'닿음' = 삐침 시작점과 가로 획(선분) 거리 TOUCH fu 이하. ㅉ(짜 째 쪽)은 이 스크립트에서 다루지 않음.
결과: OUT/glyphData_best.json, OUT/glyphData_best_hangul.json, OUT/fixes.json, OUT/RUN.txt
"""
import hashlib, json, subprocess, sys
from datetime import datetime
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from gungseo_strokes.hangul import decompose  # noqa: E402

FONT = ROOT / 'data/chosun_gs/chosun.ttf'
TOUCH = 30.0      # 삐침 시작 ~ 가로 거리(fu)가 이 이하면 닿은 것으로 봄
JOIN = 30.0       # (A) 파임 위 점과 삐침 시작점이 이 안이면 같은 이음점


def seg_dist(pt, P):
    best, foot = 1e9, None
    for a, b in zip(P[:-1], P[1:]):
        ab = b - a; t = float(np.clip(np.dot(pt - a, ab) / max(np.dot(ab, ab), 1e-9), 0, 1))
        q = a + t * ab; dd = float(np.hypot(*(pt - q)))
        if dd < best:
            best, foot = dd, q
    return best, foot


def ink_ok(c, a, b):
    """a→b 선분이 폰트 먹 안인가 (2 fu 격자)."""
    from fontTools.ttLib import TTFont
    from hangeul_audit.geometry import glyph_bounds, make_grid, target_mask
    font = TTFont(FONT); gs = font.getGlyphSet(); name = font.getBestCmap()[ord(c)]
    grid = make_grid(glyph_bounds(gs, name), [], 2.0)
    m = target_mask(gs, name, grid)
    for t in np.linspace(0, 1, 40):
        x, y = a + t * (b - a)
        r, k = int((y - grid.y0) / grid.step), int((x - grid.x0) / grid.step)
        if not (0 <= r < m.shape[0] and 0 <= k < m.shape[1]) or not m[r, k]:
            return False
    return True


def fix(c, S):
    ini = decompose(c)[0]
    k = 0 if ini == 'ㅈ' else 1
    bar, L, R = (np.asarray(S[i], float) for i in (k, k + 1, k + 2))
    dl, _ = seg_dist(L[0, :2], bar[:, :2])
    if dl <= TOUCH:
        return None, None
    dr, _ = seg_dist(R[0, :2], bar[:, :2])
    if dr <= TOUCH:                                            # (A)
        dj = np.hypot(*(R[:, :2] - L[0, :2]).T); j = int(np.argmin(dj))
        if not (0 < j < len(R) - 1 and dj[j] < JOIN):
            return None, f'손 확인: 파임이 삐침 시작점을 지나지 않음 (삐침-가로 {dl:.0f})'
        new = list(S)
        new[k + 1] = [list(q) for q in S[k + 2][:j + 1]] + [list(q) for q in S[k + 1][1:]]
        new[k + 2] = [list(q) for q in S[k + 2][j:]]
        return new, f'(A) 파임 {k + 3}획 앞 {j + 1}점(가로~이음점)을 삐침 {k + 2}획 앞으로 옮김 (삐침 시작점 1개는 이음점과 겹쳐 뺌)'
    if True:                                                   # (B) 사이가 먹 안이면 점 1개로 이음
        _, foot = seg_dist(L[0, :2], bar[:, :2])
        top = np.array([L[0, 0], foot[1]])
        if not ink_ok(c, top, L[0, :2]):
            return None, f'손 확인: 가로~꼭대기 사이가 폰트 먹 밖 ({dl:.0f} fu)'
        new = list(S)
        new[k + 1] = [[float(top[0]), float(top[1]), S[k + 1][0][2]]] + [list(q) for q in S[k + 1]]
        return new, f'(B) 삐침 {k + 2}획 앞에 가로 위 점 ({top[0]:.0f},{top[1]:.0f}) 1개 추가, {dl:.0f} fu 이음'


def main():
    src, outd = Path(sys.argv[1]), Path(sys.argv[2])
    if outd.exists():
        sys.exit(f'{outd} 이미 있음 — 새 실행명을 쓰세요')
    d = json.loads(src.read_text()); res = dict(d); log = {}
    for c, g in d.items():
        if not (len(c) == 1 and '가' <= c <= '힣') or decompose(c)[0] not in 'ㅈㅊ':
            continue
        new, why = fix(c, [q['p'] for q in g['s']])
        if why is None:
            continue
        log[c] = {'use': new is not None, 'why': why}
        if new is not None:
            res[c] = {**g, 's': [{'p': p} for p in new]}
    outd.mkdir(parents=True)
    (outd / 'glyphData_best.json').write_text(json.dumps(res, ensure_ascii=False))
    han = [c for c in res if len(c) == 1 and '가' <= c <= '힣']
    (outd / 'glyphData_best_hangul.json').write_text(json.dumps({c: res[c] for c in han}, ensure_ascii=False))
    (outd / 'fixes.json').write_text(json.dumps(log, ensure_ascii=False, indent=1))
    used = ''.join(c for c, r in log.items() if r['use'])
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    commit = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True).stdout.strip()
    (outd / 'RUN.txt').write_text(
        f'실행: {outd.name} ({datetime.now():%Y-%m-%d %H:%M}, 커밋 {commit})\n입력: {src} sha256 {sha(src)}…\n'
        f'명령: python3 scripts/unify_jieut_touch.py {src} {outd}\n'
        f'설정: 초성 ㅈ·ㅊ 삐침이 가로에 닿게 (TOUCH {TOUCH:.0f} fu, JOIN {JOIN:.0f} fu), (A) 조각 옮김 (B) 먹 안일 때 점 1개 추가\n'
        f'출력: glyphData_best.json sha256 {sha(outd / "glyphData_best.json")}… 고친 글자 {len(used)}: {used}\n')
    print(f'{outd}: 고침 {len(used)}자 {used}')
    for c, r in log.items():
        print(' ', c, r['why'])


if __name__ == '__main__':
    main()
