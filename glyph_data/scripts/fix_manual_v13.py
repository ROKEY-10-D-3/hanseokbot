"""v13 획 편집 (2026-12-14, 후보): smooth_v12에서 남은 획순 문제를 원래 점만 자르고·뒤집고·잇고·순서를 바꿔 고친다.

usage: cd glyph_data && python3 scripts/fix_manual_v13.py outputs/smooth_v12/glyphData_best.json outputs/<새 실행명>
결과: OUT/glyphData_best.json, OUT/glyphData_best_hangul.json, OUT/fixes.json, OUT/RUN.txt

1) 규칙 ㅅ 머리 (SIOT): ㅅ·ㅈ·ㅊ의 머리(꼭대기~이음점)가 파임에 붙어, 삐침은 이음점에서 시작하고 파임이 꼭대기에서
   내려오는 것(쓰의 첫 ㅅ, 갔·있의 ㅆ, 갖·찾의 받침 ㅈ). 파임의 머리 조각을 삐침 앞으로 옮긴다 → [머리+삐침] [이음점에서 파임].
   자르는 점은 삐침 시작에 가장 가까운 파임 점, 8 fu보다 멀면 그 바로 위 점(아래 점이면 되돌아가는 꺾임이 생김).
   찾는 조건: 삐침(왼쪽 아래로 40 이상) 시작이 파임(오른쪽 아래로 40 이상)의 가운데 점과 30 fu 안이고, 파임 시작이 25 fu 이상 위.
   획 자리(순서)는 그대로 둔다. 손 편집(EDITS) 글자에는 쓰지 않는다.
2) 손 편집 (EDITS): 글자 -> 새 획 목록, 새 획 = 조각 목록, 조각 = (원래 획 번호 1부터, 시작 점, 끝 점(포함, None = 끝까지), 뒤집기).
   DROP: 버리는 점 (획 번호, 점 번호) — 다른 획과 겹치는 이음점·되짚는 조각·글자 사이 이음 조각만. 나머지 원래 점은 모두 한 번 이상 쓴다.
점은 옮기거나 새로 만들지 않는다. 붓 도장(n)은 점 번호를 새 획에 맞춰 옮기고, d·a는 새 획 첫 조각의 원래 획 값을 쓴다.
"""
import hashlib, json, subprocess, sys
from datetime import datetime
from pathlib import Path
import numpy as np

N = None
T = True
R = lambda *ks: [[(k, 0, N, False)] for k in ks]


def P(*pieces):
    """조각 (k, a, b[, rev]) 줄임 표기."""
    return [p if len(p) == 4 else (*p, False) for p in pieces]


EDITS = {
    # A. 모음 기둥이 받침 ㄱ 세로까지 내려감 → 기둥을 ㄱ 가로 높이에서 자르고 아래 조각을 ㄱ 가로 뒤에 붙임
    '렉': R(1, 2, 3, 4, 5) + [P((6, 0, 15)), P((7, 0, N), (6, 16, N))],
    '젝': R(1, 2, 3, 4, 5) + [P((6, 0, 15)), P((7, 0, N), (6, 16, N))],
    '텍': R(1, 2, 3, 4, 5) + [P((6, 0, 15)), P((7, 0, N), (6, 16, N))],
    '획': R(1, 2, 3, 4, 5) + [P((6, 0, 15)), P((7, 0, N), (6, 16, N))],
    '학': R(1, 2, 3) + [P((4, 0, 15))] + R(5) + [P((6, 0, N), (4, 16, N))],
    '확': R(1, 2, 3, 4, 5) + [P((6, 0, 14))] + R(7) + [P((8, 0, N), (6, 15, N))],
    # 먹: 같은 문제 + ㅁ이 [왼 세로+아래 가로][ㄱ][왼 세로 끝 조각] → [왼 세로][ㄱ][아래 가로]
    '먹': [P((1, 0, 4), (3, 1, N)), P((2, 0, N)), P((1, 4, N))] + R(4) + [P((5, 0, 12)), P((6, 0, 8), (5, 13, N))],
    # B. ㅜ·ㅗ 세로가 받침과 한 획 / ㅇ과 한 획
    # 룹: ㅜ 세로가 받침 ㅂ 오른 세로까지 → ㅜ 세로 / ㅂ [왼][오른][가운데][아래]
    '룹': R(1, 2, 3, 4) + [P((5, 0, 7)), P((6, 0, N)), P((5, 7, N))] + R(7, 8),
    # 품: ㅜ 세로 끝이 ㅁ 위 가로를 되짚음 → 되짚는 조각 뺌
    '품': R(1, 2, 3, 4, 5) + [P((6, 0, 7))] + R(7, 8, 9),
    # 홈: ㅗ 세로(아래→위) + ㅇ(시계 방향) 한 획 → [ㅇ 꼭대기에서 왼쪽으로 한 바퀴] [ㅗ 세로 위→아래]
    '홈': R(1, 2) + [P((3, 5, 18, T), (3, 19, 32, T)), P((3, 0, 4, T))] + R(4, 5, 6, 7),
    # C. 겹받침 — 왼쪽 자음을 다 쓰고 오른쪽 자음 (ㅂ = 왼 세로, 오른 세로, 가운데 가로, 아래 가로)
    # 값: ㅂ [왼 세로+아래 가로][오른][ㅅ 삐침][가운데 가로] → ㅂ 4획 다음 ㅅ
    '값': R(1, 2, 3) + [P((4, 0, 10)), P((5, 0, N)), P((7, 0, N)), P((4, 11, N))] + R(6, 8),
    # 없: ㅂ [오른][ㅅ][왼 세로 머리+가운데 가로][왼 세로+아래 가로] → ㅂ 4획 다음 ㅅ
    '없': R(1, 2, 3) + [P((6, 0, 5), (7, 1, 5)), P((4, 0, N)), P((6, 5, N)), P((7, 5, N))] + R(5, 8),
    # 않: ㅎ 꼭지가 모음 앞 + ㅎ의 ㅇ이 세 조각 → [ㅇ][기둥][곁획][ㄴ][꼭지][가로][ㅇ 한 바퀴]
    '않': R(1, 3, 4, 5, 2, 6) + [P((7, 0, N), (9, 1, N), (8, 0, 8, T))],
    # 밖: 기둥이 받침 ㄲ 둘째 ㄱ 세로까지 → 기둥 / 둘째 ㄱ = 가로 + 세로
    '밖': R(1, 2, 3, 4) + [P((5, 0, 12))] + R(7, 8) + [P((9, 0, N), (6, 0, N))],
    # D. ㅁ·ㅂ
    # 면: ㅁ 오른 세로와 ㅕ 아래 곁획이 한 획 → [ㅁ 왼][ㅁ ㄱ][ㅁ 아래][ㅕ 위][ㅕ 아래(ㅁ 모서리에서 이어진 먹부터)][기둥][ㄴ]
    '면': [P((1, 0, N), (4, 1, N)), P((2, 0, N), (3, 1, 8)), P((5, 0, N)), P((6, 0, N)), P((3, 9, N))] + R(7, 8),
    # 보: ㅂ이 [점 조각][오른][왼 세로 머리+가운데 가로][왼 세로 아래+아래 가로] → ㅂ 4획
    '보': [P((1, 0, N), (3, 3, 8), (4, 0, 2)), P((2, 0, N)), P((3, 8, N)), P((4, 2, N))] + R(5, 6),
    # 캠: ㅁ [아래 가로+오른 세로+위 가로](거꾸로) → [ㅁ ㄱ(위→오른 아래)][아래 가로]
    '캠': R(1, 2, 3, 4, 5, 6) + [P((7, 4, N, T)), P((7, 0, 4))],
    # 웹: ㅣ 기둥이 받침 ㅂ 오른 세로까지, ㅂ 왼 세로가 두 획에 나뉨 → 기둥 / ㅂ [왼][오른][가운데][아래]
    '웹': R(1, 2, 3, 4, 5) + [P((6, 0, 14)), P((8, 0, 7), (9, 0, 4)), P((7, 0, N), (6, 15, N)), P((8, 7, N)), P((9, 4, N))],
    # 됨: ㅁ 왼 세로 끝 점이 아래 가로에 붙음 → 왼 세로로
    '됨': R(1, 2, 3, 4, 5) + [P((6, 0, N), (8, 1, 1))] + R(7) + [P((8, 1, N))],
    # 료: ㅛ 오른 다리 끝이 ㅡ를 왼쪽으로 되짚음 → 되짚는 조각 뺌
    '료': R(1, 2, 3, 4) + [P((5, 0, 8))] + R(6),
    # E. 또: ㄸ 두 위 가로가 한 획 + ㄴ 아래가 따로 한 번 더 → [ㄷ 위][ㄷ ㄴ][ㄷ 위][ㄷ ㄴ][ㅗ 세로][ㅡ]
    '또': [P((1, 0, 6)), P((2, 0, 8), (3, 0, N), (2, 11, N)), P((1, 7, N)), P((5, 0, 6), (4, 0, N), (5, 9, N))] + R(6, 7),
    # F. ㅇ 시계 방향(ㅛ 다리로 이어지는 이음 조각에서 시작) → 꼭대기에서 왼쪽으로 한 바퀴
    '욕': [P((1, 3, 20, T), (1, 21, N, T))] + R(2, 3, 4, 5),
    '용': [P((1, 1, 16, T), (1, 17, N, T))] + R(2, 3, 4, 5),
    # G. ㅈ·ㅊ + ㅕ: 폰트에서 파임이 V자로 꺾여 ㅕ 아래 곁획으로 이어짐 → 파임은 가장 낮은 점까지, 꺾여 오르는 이음 조각은 뺌
    '졌': R(1, 2) + [P((3, 0, 41))] + R(4, 5, 6, 7, 8, 9, 10),
    '쳐': R(1, 2, 3) + [P((4, 0, 39))] + R(5, 6, 7),
    # H. 남은 것 (12/14 추가)
    # 준: ㅡ 왼쪽 반 + ㅜ 세로가 한 획, ㅡ 오른쪽 반이 따로 → [ㅡ 한 획][ㅡ에서 ㅜ 세로]
    '준': R(1, 2, 3) + [P((4, 0, 7), (5, 0, N)), P((4, 8, N))] + R(6),
    # 쪽: ㅗ 세로가 첫 ㅈ 파임 끝에 붙어 있음(폰트에서 이어짐) → 파임은 꺾이는 곳까지, 나머지는 ㅈ·ㅈ 다음 ㅗ 세로로
    '쪽': R(1, 2) + [P((3, 0, 6))] + R(4, 5, 6) + [P((3, 7, N))] + R(7, 8),
    # 탑: ㅂ 오른 세로가 머리 뒤에 기둥 끝 점으로 올라갔다 내려옴(지그재그) → 기둥 끝과 겹치는 점 뺌
    '탑': R(1, 2, 3, 4, 5, 6) + [P((7, 0, 2), (7, 6, N))] + R(8, 9),
}
DROP = {
    '먹': [(3, 0), (6, 9), (6, 10), (6, 11)],      # = 왼 세로 끝 / ㄱ 가로 끝이 기둥 위로 되짚는 조각
    '품': [(6, i) for i in range(8, 15)],           # ㅁ 위 가로를 되짚는 조각(8획이 덮음)
    '없': [(7, 0)],                                 # = 6획 5번 점
    '않': [(9, 0), (8, 9)],                         # ㅇ 조각 이음점
    '밖': [(5, i) for i in range(13, 18)],          # 기둥 끝 ~ ㄱ 모서리 이음 조각
    '면': [(4, 0), (3, 0)],                         # 이음점
    '보': [(3, 0), (3, 1), (3, 2)],                 # 왼 세로 모서리·머리와 같은 점
    '됨': [(8, 0)],                                 # = 6획 끝
    '료': [(5, 9), (5, 10), (5, 11)],               # ㅡ를 되짚는 조각(6획이 덮음)
    '또': [(2, 9), (2, 10), (5, 7), (5, 8)],        # ㄴ 모서리를 건너뛰는 점(3·4획 곡선이 대신)
    '욕': [(1, 0), (1, 1), (1, 2)],                 # ㅇ에서 ㅛ 다리로 가는 이음 조각
    '용': [(1, 0)],
    '졌': [(3, i) for i in range(42, 62)],          # 파임 끝에서 ㅕ 아래 곁획으로 올라가는 이음 조각
    '쳐': [(4, i) for i in range(40, 56)],
    '탑': [(7, 3), (7, 4), (7, 5)],                 # 기둥 끝(4획 13번)과 같은 자리로 올라가는 점
}


def siot_heads(g, R_=30):
    """[(삐침 획, 파임 획, 파임에서 이음점 번호)] — 번호는 0부터."""
    S = [np.asarray(s['p'], float)[:, :2] for s in g['s']]
    hits = []
    for i, a in enumerate(S):
        d = a[-1] - a[0]
        if len(a) < 2 or not (d[0] < -40 and d[1] > 40):
            continue
        for j, b in enumerate(S):
            e = b[-1] - b[0]
            if j == i or len(b) < 4 or not (e[0] > 40 and e[1] > 40) or b[0][1] > a[0][1] - 25:
                continue
            dist = np.hypot(*(b - a[0]).T)
            k = int(np.argmin(dist[1:-1])) + 1
            if dist[k] < R_:
                if dist[k] > 8 and k > 1:   # 이음점이 삐침 시작보다 아래면 되돌아가는 꺾임이 생김 → 바로 위 점에서 자름
                    k -= 1
                hits.append((i, j, k))
    return hits


def siot_plan(g, hits):
    plan = [[(k + 1, 0, N, False)] for k in range(len(g['s']))]
    for i, j, k in hits:
        plan[i] = [(j + 1, 0, k, False), (i + 1, 0, N, False)]
        plan[j] = [(j + 1, k, N, False)]
    return plan


def apply(c, g, plan, drop=()):
    S = g['s']
    used = [[0] * len(s['p']) for s in S]
    out = []
    for pieces in plan:
        pts, nib, first = [], [], S[pieces[0][0] - 1]
        for k, a, b, rev in pieces:
            src = S[k - 1]; b = len(src['p']) - 1 if b is None else b
            idx = list(range(a, b + 1))[::-1] if rev else list(range(a, b + 1))
            pos = {i: len(pts) + n for n, i in enumerate(idx)}
            for i in idx:
                used[k - 1][i] += 1
            pts += [list(src['p'][i]) for i in idx]
            nib += [[pos[e[0]], *e[1:]] for e in src.get('n', []) if e[0] in pos]
        st = {key: first[key] for key in ('d', 'a') if key in first}
        if nib:
            st['n'] = sorted({e[0]: e for e in nib}.values())
        st['p'] = pts
        out.append(st)
    miss = [(k + 1, i) for k, u in enumerate(used) for i, n in enumerate(u) if n == 0 and (k + 1, i) not in drop]
    if miss:
        raise SystemExit(f'{c}: 안 쓴 점 {miss}')
    bad = [(k, i) for k, i in drop if used[k - 1][i]]
    if bad:
        raise SystemExit(f'{c}: DROP인데 쓴 점 {bad}')
    return {**g, 's': out}


def main():
    src, outd = Path(sys.argv[1]), Path(sys.argv[2])
    if outd.exists():
        sys.exit(f'{outd} 이미 있음 — 새 실행명을 쓰세요')
    d = json.loads(src.read_text()); res = dict(d); fixes = {}
    for c, g in d.items():
        if not (len(c) == 1 and '가' <= c <= '힣') or c in EDITS:
            continue
        hits = siot_heads(g)
        if hits:
            res[c] = apply(c, g, siot_plan(g, hits)); fixes[c] = f'ㅅ 머리 {[(i + 1, j + 1, k) for i, j, k in hits]}'
    n_siot = len(fixes)
    for c, plan in EDITS.items():
        res[c] = apply(c, d[c], plan, DROP.get(c, ())); fixes[c] = '손 편집'
    outd.mkdir(parents=True)
    (outd / 'glyphData_best.json').write_text(json.dumps(res, ensure_ascii=False))
    han = [c for c in res if len(c) == 1 and '가' <= c <= '힣']
    (outd / 'glyphData_best_hangul.json').write_text(json.dumps({c: res[c] for c in han}, ensure_ascii=False))
    (outd / 'fixes.json').write_text(json.dumps(fixes, ensure_ascii=False, indent=1))
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    commit = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True).stdout.strip()
    (outd / 'RUN.txt').write_text(
        f'실행: {outd.name} ({datetime.now():%Y-%m-%d %H:%M}, 커밋 {commit})\n입력: {src} sha256 {sha(src)}…\n'
        f'명령: python3 scripts/fix_manual_v13.py {src} {outd}\n'
        f'설정: ㅅ 머리 규칙 {n_siot}자 {"".join(c for c in fixes if c not in EDITS)} + 손 편집 {len(EDITS)}자 {"".join(EDITS)}'
        f' (원래 점만, DROP = 이음점·되짚는 조각·이음 조각)\n'
        f'출력: glyphData_best.json sha256 {sha(outd / "glyphData_best.json")}…\n')
    print(f'{outd}: ㅅ 머리 {n_siot}자, 손 편집 {len(EDITS)}자')


if __name__ == '__main__':
    main()
