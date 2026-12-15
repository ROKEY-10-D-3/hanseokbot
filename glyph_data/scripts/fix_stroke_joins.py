"""획 경계 바로잡기 (smooth_v16, 2026-12-15) — 획 개수·순서·방향은 그대로, 어느 먹이 어느 획에 붙는지만 고친다.

772자를 모두 그려 보고 찾은 v15의 문제. fit_shape_v3.py가 첫 맞춤 뒤에 부르고, 바뀐 글자만 다시 맞춘다.
규칙 (repair):
  R1 앞머리 겹침: 뒤 획이 앞 획을 따라가며 시작 → 앞 획에서 갈라지는 곳에서 시작. 뒤 획이 더 앞에서 시작하면 그 머리는 앞 획에 준다
     (ㄷ·ㅌ·ㄹ의 ㄴ, 즐 됐 짜 …)
  R2 꼬리 겹침: 앞 획의 끝이 뒤 획을 따라감 → 만나는 곳에서 끝냄 (달 닐 삶의 기둥, 렸)
  R3 ㅇ이 꼭대기에서 시작하지 않음 → 시작점을 꼭대기로 돌림 (에 엔 엘 예 옛 웠 혜 홀 훌)
  R4 ㅏ·ㅑ 곁획이 기둥에서 떨어져 시작 → 기둥에서 시작 (남 났 낮 과 왕 판 …)
  R5 기둥 왼쪽에서 오는 획이 기둥을 지나쳐 끝남 → 기둥에서 끝냄 (헬 쳤 과 왕 …)
  R6 가로획 끝이 갈고리처럼 꺾임 → 꺾인 곳에서 끝냄 (호 효 료 표 많 잖 찮 …)
  R7 ㅗ·ㅛ 세로가 가로에 안 닿음 → 가로까지 내림 (볼 록 롤 톨)
글자별: 됩 됐 된 될 됨 퇴(ㅗ 세로 = '되' 모양), 족 최(ㅈ·ㅊ 다리 = 조·초 모양), 궁(ㄱ/ㅜ 나눔), 쇄(ㅅ 머리), 톰(ㅌ 둘째 가로 = 통), 면 팔 꿈 렸(빈 곳을 지나는 점 빼기)
"""
import numpy as np
from gungseo_strokes.hangul import COMPOUND, VERT, VOWEL_STROKES, consonant_strokes, decompose, vowel_strokes

ST = 4.0


def rs(p, st=ST):
    p = np.asarray(p, float); d = np.r_[0, np.cumsum(np.hypot(*np.diff(p[:, :2], axis=0).T))]
    t = np.linspace(0, d[-1], max(2, int(round(d[-1] / st)) + 1))
    return np.column_stack([np.interp(t, d, p[:, k]) for k in range(3)])


def length(p):
    return float(np.hypot(*np.diff(p[:, :2], axis=0).T).sum())


def dist(p, q):
    return np.hypot(*(p[:, None, :2] - q[None, :, :2]).transpose(2, 0, 1))


def closed(p):
    return length(p) > 300 and np.hypot(*(p[0, :2] - p[-1, :2])) < .2 * length(p) and np.hypot(*np.ptp(p[:, :2], axis=0)) < .55 * length(p)


def flat(p):
    """가로에 가까운, 거의 곧은 획."""
    v = p[-1, :2] - p[0, :2]; c = np.hypot(*v)
    return v[0] > 40 and abs(v[1]) < .5 * v[0] and c > .85 * length(p)


def ring_top(p):
    """겹친 꼬리를 자르고 꼭대기에서 시작하게 돌린다(도는 방향은 그대로)."""
    n = len(p); m = int(n * .7); q = p[:m + 1 + int(np.hypot(*(p[m:, :2] - p[0, :2]).T).argmin())]
    cx = (q[:, 0].min() + q[:, 0].max()) / 2; k = int(np.hypot(q[:, 0] - cx, q[:, 1] - q[:, 1].min()).argmin())
    r = np.vstack([q[k:], q[:k + 1]])
    return r


def repair(c, strokes, ref):
    """(고친 획들, 적용한 규칙). strokes·ref[글자] = 획별 점 배열(x, y, 폭)."""
    P = [rs(s) for s in strokes]; log = []
    ini, v, fin = decompose(c); a = consonant_strokes(ini); b = a + vowel_strokes(v)
    base = COMPOUND.get(v, v); pre = VOWEL_STROKES[base[0]] if len(base) == 2 else 0
    vert = base[-1] if base[-1] in VERT else ''
    pillar = None if not vert else a + pre + {'ㅏ': 0, 'ㅑ': 0, 'ㅐ': 0, 'ㅒ': 0, 'ㅣ': 0, 'ㅓ': 1, 'ㅔ': 1, 'ㅕ': 2, 'ㅖ': 2}[vert]

    # ---- 글자별
    def stem(k, bar, top):                       # ㅗ 세로를 '되' 모양으로: 발 자리는 그대로, 머리는 윗자음 바닥(top)까지
        t = rs(ref['되'][2]); foot = t[-1, :2]; p = P[k]; x = p[-1, 0]
        yb = P[bar][np.abs(P[bar][:, 0] - x).argmin(), 1]
        for s in np.arange(1., .3, -.02):
            q = t.copy(); q[:, :2] = (t[:, :2] - foot) * s + (x, yb); q[:, 2] *= .5 + s / 2
            yt = P[top][np.abs(P[top][:, 0] - q[0, 0]).argmin(), 1]
            if q[0, 1] >= yt + 12:
                break
        P[k] = q; log.append('ㅗ 세로')

    def legs(src, i, k):                         # ㅈ·ㅊ 삐침·파임을 바른 글자에서 옮겨 온다 (i: 원본 삐침 번호, k: 이 글자)
        z2, z3, t2, t3 = rs(ref[src][i]), rs(ref[src][i + 1]), P[k], P[k + 1]
        bar = P[k - 1]; t3 = t3.copy(); t3[0, 1] = bar[np.abs(bar[:, 0] - t3[0, 0]).argmin(), 1]   # 시작은 가로 위
        X = np.array([[*z2[0, :2], 1], [*z2[-1, :2], 1], [*z3[-1, :2], 1]]); M = np.linalg.solve(X, np.array([t3[0, :2], t2[-1, :2], t3[-1, :2]]))
        w = np.sqrt(abs(np.linalg.det(M[:2])))
        for j, z in ((k, z2), (k + 1, z3)):
            P[j] = np.column_stack([np.column_stack([z[:, :2], np.ones(len(z))]) @ M, z[:, 2] * w])
        log.append('ㅈ 다리')

    def cut(k, i0=None, i1=None):
        P[k] = P[k][i0:i1]; log.append(f'자름 {k + 1}획')
    near = lambda k, x, y: int(np.hypot(P[k][:, 0] - x, P[k][:, 1] - y).argmin())  # noqa: E731
    if c in '됩됐된될됨': stem(2, 3, 1)
    if c == '퇴': stem(3, 4, 2)
    if c == '족': legs('조', 1, 1)
    if c == '최': legs('초', 2, 2)
    if c == '궁':
        k = int(dist(P[0], P[1]).min(1).argmin()); P[2] = np.vstack([P[0][k:], P[2]]); P[0] = P[0][:k + 1]; log.append('ㄱ/ㅜ 나눔')
    if c == '쇄': P[0] = np.vstack([[268, -682, 40], [305, -668, 60], [340, -645, 85], P[0][near(0, 318, -615):]]); log.append('ㅅ 머리')
    if c == '톰': P[1] = rs(ref['통'][1]); log.append('ㅌ 머리')
    if c == '면': cut(4, near(4, 497, -412))
    if c == '팔': cut(1, near(1, 192, -548))
    if c == '꿈': cut(3, near(3, 577, -415), near(3, 581, -237) + 1)
    if c == '렸': cut(7, None, near(7, 470, -48) + 1)

    # ---- 규칙
    for k, p in enumerate(P):                                                        # R3
        if closed(p) and (p[0, 1] - p[:, 1].min() > .18 * np.ptp(p[:, 1]) or np.hypot(*(p[0, :2] - p[-1, :2])) > 30):
            P[k] = ring_top(p); log.append(f'R3 {k + 1}')
    bounds = ((0, a), (a, b), (b, len(P)))
    for lo, hi in bounds:                                                            # R1: 같은 자모 묶음 안에서만
        for j in range(lo + 1, hi):
            for i in range(lo, j):
                A, B = P[i], P[j]
                if closed(A) or closed(B) or lo == a: continue
                n = dist(B, A).min(1) < 14; s = int(np.argmax(n))
                head = flat(A) and np.hypot(*(B[s, :2] - A[0, :2])) < 30                  # 뒤 획의 앞부분 = 앞 획의 머리
                if not n.any() or s * ST > (110 if head else 45): continue
                e = s + (int(np.argmin(n[s:])) if not n[s:].all() else len(n) - s - 1)
                if (e - s) * ST < 28 or e > .75 * len(B): continue
                if s * ST > 8 and head: P[i] = A = np.vstack([B[:s], A])   # 머리를 앞 획에
                P[j] = np.vstack([A[dist(B[e:e + 1], A)[0].argmin()], B[e + 1:]]); log.append(f'R1 {i + 1}-{j + 1}')
    for i in range(len(P)):                                                          # R2
        for j in range(i + 1, len(P)):
            A, B = P[i], P[j]
            if closed(A) or closed(B): continue
            n = dist(A, B).min(1) < 14; r = len(n) if n.all() else int(np.argmin(n[::-1]))
            if r * ST >= 44 and r < .6 * len(A): P[i] = A[:len(A) - r + 3]; log.append(f'R2 {i + 1}-{j + 1}')
    if pillar is not None:
        Z = P[pillar]; px = lambda y: Z[np.abs(Z[:, 1] - y).argmin(), 0]  # noqa: E731
        if vert in 'ㅏㅑ':                                                            # R4
            for k in range(pillar + 1, b):
                x = px(P[k][0, 1])
                if P[k][0, 0] - x > 8:
                    P[k] = np.vstack([[x, P[k][0, 1], P[k][0, 2]], P[k]]); log.append(f'R4 {k + 1}')
        for k in range(pillar):                                                      # R5
            q = P[k]
            if closed(q) or not (Z[:, 1].min() < q[-1, 1] < Z[:, 1].max()): continue
            o = [x > px(y) + 2 for x, y in q[:, :2]]
            if o[-1] and not o[0]: P[k] = q[:o.index(True)]; log.append(f'R5 {k + 1}')
    for k, p in enumerate(P):                                                        # R6
        if not flat(p) or length(p) < 70: continue
        t = np.unwrap(np.arctan2(*(p[3:, :2] - p[:-3, :2]).T[::-1])); m = len(t); body = np.median(t[m // 3:max(m // 3 + 1, m - 15)])
        bad = np.abs(t - body) > np.radians(32); w = [i for i in range(max(0, m - 18), m) if bad[i:].all()]
        if w: P[k] = p[:w[0] + 2]; log.append(f'R6 {k + 1}')
    if base[0] in 'ㅗㅛ':                                                             # R7
        n = VOWEL_STROKES[base[0]]; bar = P[a + n - 1]
        for k in range(a, a + n - 1):
            x, y, w = P[k][-1]; i = np.abs(bar[:, 0] - x).argmin(); yb = bar[i, 1]
            if yb - y > 14: P[k] = np.vstack([P[k], [x, yb, w]]); log.append(f'R7 {k + 1}')
    return P, log
