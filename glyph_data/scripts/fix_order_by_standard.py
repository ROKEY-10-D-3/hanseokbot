"""표준 획순(hangul-writer)에 맞춰 획 순서·방향을 고치기 (2026-12-14, 후보).

usage: python3 scripts/fix_order_by_standard.py IN_glyphData.json outputs/<새 실행명> [--only 글자들]
  --only: 그림으로 확인한 글자만 쓴다(나머지는 시도만 기록). 규칙이 조각난 획(ㅁ 머리 조각, 이어 쓴 획)을 섞을 수 있어서.

글자마다 표준(data/references/hangul-writer-650)과 획을 짝짓는다: 글자 상자로 정규화한 시작·끝·가운데 점 거리(뒤집어도 봄),
헝가리안. 위치·비율은 궁서체와 달라도 되고 '몇 번째 획이 어느 획인가'만 본다.
  1) ㅅ 거꾸로: 앞 획이 짧은 머리 조각이고 다음 획이 왼쪽 아래에서 꼭대기로 올라갔다 오른쪽 아래로 내려가는(∧) 획이면
     [머리 + 꼭대기에서 왼쪽 아래로(뒤집음)] [꼭대기에서 오른쪽 아래로] 로 나눈다(슈와 같은 손 편집을 규칙으로).
  2) 순서: 짝지은 표준 순서대로 획을 다시 놓는다.
  3) 방향: 짝의 시작→끝 방향이 120° 넘게 다르면 그 획을 뒤집는다(닫힌 획 ㅇ 제외).
원래 점만 쓴다(잉크 보존). 고친 뒤 다시 짝지어 표준과 같고 획 수가 그대로일 때만 쓰고, 아니면 원래 글자를 둔다.
결과: OUT/glyphData_best.json, OUT/glyphData_best_hangul.json, OUT/fixes.json, OUT/RUN.txt
"""
import hashlib, json, math, subprocess, sys
from datetime import datetime
from pathlib import Path
import numpy as np
from scipy.optimize import linear_sum_assignment

ROOT = Path(__file__).resolve().parents[1]
HW = ROOT / 'data/references/hangul-writer-650.strokes.json'
REV_DEG = 120.0


def norm(strokes):
    P = [np.asarray(p, float)[:, :2] for p in strokes]
    a = np.concatenate(P); lo = a.min(0); sz = np.maximum(a.max(0) - lo, 1)
    return [(p - lo) / sz for p in P]


def _cost(a, b):
    m, n = a[len(a) // 2], b[len(b) // 2]
    same = np.hypot(*(a[0] - b[0])) + np.hypot(*(a[-1] - b[-1]))
    flip = np.hypot(*(a[0] - b[-1])) + np.hypot(*(a[-1] - b[0]))
    return min(same, flip) + np.hypot(*(m - n))


def _ang(p):
    d = p[-1] - p[0]; return math.degrees(math.atan2(d[1], d[0])), float(np.hypot(*d))


def assign(std, ours):
    """-> (perm, reversed): perm[i] = standard index of our stroke i; reversed = our strokes drawn backwards."""
    H, O = norm(std), norm(ours)
    ri, ci = linear_sum_assignment(np.array([[_cost(a, b) for b in H] for a in O]))
    rev = set()
    for i, j in zip(ri, ci):
        ta, la = _ang(O[i]); tb, lb = _ang(H[j])
        if la > 0.15 and lb > 0.15 and abs((ta - tb + 180) % 360 - 180) > REV_DEG:
            rev.add(int(i))
    return [int(j) for j in ci[np.argsort(ri)]], rev


def split_siot(S):
    """[tick, ∧] -> [tick + left half reversed (삐침 ↙), right half (파임 ↘)] for every such pair. Returns (S, done)."""
    out, i, done = [], 0, False
    while i < len(S):
        if i + 1 < len(S):
            t, v = np.asarray(S[i], float), np.asarray(S[i + 1], float)
            k = int(np.argmin(v[:, 1]))            # 꼭대기 (y 위가 음수)
            tick = np.hypot(*(t[-1, :2] - t[0, :2])) < 220 and len(t) <= 12
            caret = 0 < k < len(v) - 1 and v[0, 0] < v[k, 0] < v[-1, 0] and v[0, 1] - v[k, 1] > 80 and v[-1, 1] - v[k, 1] > 40
            near = np.hypot(*(t[-1, :2] - v[k, :2])) < 90
            if tick and caret and near:
                out += [list(S[i]) + list(reversed(S[i + 1][:k])), list(S[i + 1][k:])]
                i += 2; done = True; continue
        out.append(S[i]); i += 1
    return out, done


def fix(std, S):
    S = [list(p) for p in S]
    S, siot = split_siot(S)
    if len(S) != len(std):
        return None, 'ㅅ 나누기 뒤 획 수가 표준과 다름'
    perm, rev = assign(std, S)
    S = [list(reversed(p)) if i in rev else p for i, p in enumerate(S)]
    new = [None] * len(S)
    for i, j in enumerate(perm):
        new[j] = S[i]
    perm2, rev2 = assign(std, new)
    if perm2 != list(range(len(new))) or rev2:
        return None, '고친 뒤에도 표준과 다름'
    what = (['ㅅ 나눔'] if siot else []) + (['순서'] if perm != list(range(len(perm))) else []) + (['뒤집음'] if rev else [])
    return new, '·'.join(what) or '원래 같음'


def main():
    src, outd = Path(sys.argv[1]), Path(sys.argv[2])
    only = sys.argv[sys.argv.index('--only') + 1] if '--only' in sys.argv else None
    if outd.exists():
        sys.exit(f'{outd} 이미 있음 — 새 실행명을 쓰세요')
    d = json.loads(src.read_text()); hw = json.loads(HW.read_text())['glyphs']
    res, log = dict(d), {}
    for c in hw:
        if c not in d or not ('가' <= c <= '힣'):
            continue
        S = [q['p'] for q in d[c]['s']]
        if len(S) != len(hw[c]):
            continue                               # 획 수가 다른 글자는 이 규칙으로 안 고침
        perm, rev = assign(hw[c], S)
        if perm == list(range(len(S))) and not rev:
            continue
        new, why = fix(hw[c], S)
        if new is not None and only is not None and c not in only:
            new, why = None, why + ' (그림 확인에서 뺌)'
        log[c] = {'use': new is not None, 'why': why}
        if new is not None:
            res[c] = {**d[c], 's': [{'p': p} for p in new]}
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
        f'명령: python3 scripts/fix_order_by_standard.py {src} {outd}' + (f' --only {only}' if only else '') + '\n'
        f'설정: 표준 {HW.name} 짝짓기(시작·끝·가운데, 헝가리안), ㅅ 머리+∧ 나누기, 순서 다시 놓기, {REV_DEG:.0f}° 넘게 다르면 뒤집기. '
        f'고친 뒤 표준과 같을 때만 씀\n'
        f'출력: glyphData_best.json sha256 {sha(outd / "glyphData_best.json")}… 고친 글자 {len(used)}: {used}\n')
    print(f'{outd}: 시도 {len(log)}자, 고침 {len(used)}자 {used}')
    for c, r in log.items():
        if not r['use']:
            print(' 못 고침', c, r['why'])


if __name__ == '__main__':
    main()
