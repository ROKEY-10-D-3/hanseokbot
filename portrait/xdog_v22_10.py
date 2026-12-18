"""v22.10: v22.9 + 눈동자를 사진에서 보이는 영역만큼 채우고, 안광은 사진의 실제 밝은 점을 비움 (12/17 사용자).

왜: v22.9의 눈동자는 0.7 mm · 1~2 mm 길이 토막이라, 로봇의 시작 깊이 경사(start_slope)가 다 들어가기 전에 획이 끝나 평균 깊이가 0.16 mm뿐이었다.
  ① 뜬 눈이고 눈동자가 흰자보다 실제로 어두우면, 눈꺼풀 사이로 보이는 홍채 영역을 한 바퀴 도는 획으로 채운다. 크기를 키우지 않는다.
  ② 안광은 사진의 홍채 안에서 둘레보다 뚜렷하게 밝은 작은 점을 찾아 그 자리·그 크기로 비운다. 없으면 만들지 않는다.
     (크기나 자리를 정해 두고 넣으면 도넛처럼 인위적으로 보임. 붓이 돌 수 있는 최소 반지름 때문에 작은 눈의 안광은 사진보다 조금 커질 수 있음)
  ③ 눈동자에 덮이는 토막은 뺀다. 눈꺼풀·쌍꺼풀 선은 그대로 (토막과 이어진 획은 눈동자 밖만 남김).
  ④ 미리보기에도 같은 눈동자가 보인다.
  ⑤ 앞머리 사이로 보이는 눈썹은 큰 크기에서 찾아 한쪽이 빠지지 않게 한다.
캐릭터·그림, 감은 눈, 선글라스처럼 눈동자가 안 보이는 눈은 v22.9 그대로.
"""
import cv2
import numpy as np
from scipy.interpolate import CubicSpline

import xdog_v22_9 as N

X, M = N.X, N.M
DARKER = .08         # 눈동자가 눈 안의 밝은 곳(흰자)보다 이만큼은 어두워야 함 (밝기 0~1)
GLINT = .12          # 안광: 바로 둘레보다 이만큼은 밝아야 함 (밝기 0~1)
GLINT_R = .28        # 안광으로 볼 가장 큰 반지름 [홍채 반지름]
THIN, WIDE = .52, 1.9  # 붓으로 낼 수 있는 가장 가는·굵은 폭 [mm] (붓 측정표)
TURN_MM = .65        # 붓이 도는 가장 작은 반지름 [mm]. 점 간격 STEP_MM을 지키며 세 점으로 도는 크기
GRID, SIDE = .06, 110  # 눈동자 획을 고를 때 그려 보는 작은 판: 칸 크기 [mm], 한 변 칸 수
DEEPER = [0, .2, .4, .6, .8, 1., 1.2, 1.4, 1.6, 1.8, 2.], [.52, .65, .73, .80, .86, .96, 1.06, 1.28, 1.46, 1.69, 1.85]  # 깊이(=획을 시작해 간 길이) [mm] → 먹 폭 [mm], 붓 측정표
STROKES = 3          # 눈동자 하나에 쓰는 획 수의 위 한계
GAIN = .25           # 획을 더할 만한 나아짐 [mm²]
SPILL, LIT = .8, 6.  # 영역 밖으로 나간 먹, 안광을 덮은 먹의 벌점 (못 채운 곳 = 1)
STEP_MM = 1.1        # 고리 점 간격의 아래 한계 [mm] (로봇 한계 1.05)
BIG = X.W            # 앞머리 사이 눈썹을 찾는 크기 [px]
COVER = .55          # 획의 이만큼이 눈동자 안이면 눈동자 토막으로 보고 뺌


_brow_lines = M.V5.brow_lines


def glint(g, o, R, iris):
    """홍채 안 사진의 안광 → (가운데 px, 반지름 px). 없으면 None. 흰자에 붙은 밝은 곳은 크기 때문에 빠진다."""
    k = 2 * max(1, int(round(GLINT_R * R))) + 1
    f = cv2.GaussianBlur(g, (0, 0), max(.6, .04 * R))
    top = f - cv2.morphologyEx(f, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    yy, xx = np.indices(g.shape)
    at = iris & (np.hypot(xx - o[0], yy - o[1]) < .85 * R)
    if not at.any() or top[at].max() < GLINT:
        return None
    y, x = np.unravel_index(np.where(at & (top >= GLINT), top * (1 - .6 * (np.hypot(xx - o[0], yy - o[1]) / R) ** 2), 0).argmax(), g.shape)   # 여럿이면 밝고 가운데에 가까운 것
    _, lb = cv2.connectedComponents((top > top[y, x] / 2).astype(np.uint8))
    spot = (lb == lb[y, x]) & iris
    return np.array([np.average(xx[spot], weights=top[spot]), np.average(yy[spot], weights=top[spot])]), float(np.sqrt(spot.sum() / np.pi))


def eyes(c, lm, mm):
    """자른 사진 c의 눈동자 → [(보이는 홍채 영역 mask, 가운데 px, 넓이가 같은 동그라미 지름 px, 안광 (px, 반지름 px) 또는 None)]. mm = 1 px가 몇 mm."""
    out = []
    g = cv2.cvtColor(c, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255
    yy, xx = np.indices(g.shape)
    for e, i in zip(N.EYES, (468, 473)):
        if N.shut(lm[e]):
            continue
        o = lm[i]; R = np.linalg.norm(lm[i + 1:i + 5] - o, axis=1).mean()
        eye = cv2.fillConvexPoly(np.zeros(g.shape, np.uint8), cv2.convexHull(np.rint(lm[e]).astype(np.int32)), 1) > 0
        iris = eye & (np.hypot(xx - o[0], yy - o[1]) < R)
        white = eye & ~iris
        if iris.sum() < 6 or white.sum() < 6 or np.percentile(g[white], 75) - np.median(g[iris]) < DARKER:
            continue
        out.append((iris, np.array([xx[iris].mean(), yy[iris].mean()]), float(2 * np.sqrt(iris.sum() / np.pi)), glint(g, o, R, iris)))
    return out


def curve(q, w, fine=.15):
    """로봇이 잇는 곡선(점을 지나는 매끄러운 곡선)과 먹 폭 [mm]. 첫머리는 아직 덜 눌려 가늘다 (start_slope: 간 길이만큼만 깊어짐)"""
    l = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
    t = np.linspace(0, l[-1], max(8, int(l[-1] / fine)))
    z = CubicSpline(l, q)(t); g = np.r_[0, np.cumsum(np.linalg.norm(np.diff(z, axis=0), axis=1))]
    return z, np.minimum(np.interp(t, l, w), np.interp(g, *DEEPER))


def stamp(q, w):
    """획 [칸 = GRID mm] → 먹이 묻는 칸"""
    z, v = curve(q, w); m = np.zeros((SIDE, SIDE), np.uint8)
    pt = np.rint(z / GRID * 16).astype(int); v = np.maximum(1, np.rint(v / GRID)).astype(int)
    for p0, p1, k in zip(pt, pt[1:], v[1:]):
        cv2.line(m, (int(p0[0]), int(p0[1])), (int(p1[0]), int(p1[1])), 1, int(k), cv2.LINE_8, 4)
    return m > 0


def fill(iris, p, light, mm):
    """보이는 홍채 영역을 채우고 안광은 남기는 획 1~STROKES개 [(점 px, 폭 px)].
    로봇은 1.05 mm보다 가까운 점을 버리므로(write_text resample) 점 몇 개로 도는 고리 여러 가지를 실제 곡선으로 그려 보고, 영역과 가장 잘 맞는 것을 고른다."""
    zero = p - SIDE * GRID / 2 / mm                                          # 작은 판의 왼쪽 위 [px]
    yy, xx = np.indices((SIDE, SIDE)) * GRID
    z = np.rint(np.stack([xx, yy], -1) / mm + zero).astype(int)
    ok = ((z >= 0) & (z < iris.shape[::-1])).all(-1); want = np.zeros((SIDE, SIDE), bool); want[ok] = iris[z[ok][:, 1], z[ok][:, 0]]
    mid = (p - zero) * mm; hole = np.zeros_like(want)
    if light:
        o, h = (light[0] - zero) * mm, light[1] * mm; hole = np.hypot(xx - o[0], yy - o[1]) <= h; want &= ~hole
    a = np.linspace(0, 2 * np.pi, 73)[:-1]; t = np.arange(0, SIDE * GRID / 2, GRID / 2)
    ways = []
    for c, h_ in [(o, h), ((o + mid) / 2, h)] if light else [(mid, 0.)]:
        u = np.column_stack([np.cos(a), np.sin(a)])
        z = np.clip(np.rint((c + u[:, None] * t[None, :, None]) / GRID).astype(int), 0, SIDE - 1)
        far = t[np.argmin((want | hole)[z[..., 1], z[..., 0]], axis=1)]
        for wide in (.6, .8, 1., 1.25, 1.5, 1.8):
            for grow in (0., .12):
                w = np.clip(far - h_ + grow, THIN, wide); r = np.maximum(far + grow - w / 2, TURN_MM)
                path = c + u * r[:, None]
                for n in range(3, 9):
                    for k in range(0, 72, 9):
                        i = (k + np.rint(72 / n * np.r_[np.arange(n + 1), 1]).astype(int)) % 72
                        if np.linalg.norm(np.diff(path[i], axis=0), axis=1).min() >= STEP_MM:
                            ways.append((path[i], w[i]))
    ink = [stamp(q, w) for q, w in ways]
    area = GRID ** 2; done = np.zeros_like(want); out = []
    cost = lambda m: ((want & ~m).sum() + SPILL * (m & ~want & ~hole).sum() + LIT * (m & hole).sum()) * area
    now = cost(done)
    for _ in range(STROKES):
        if not ways:
            break
        c = [cost(done | m) for m in ink]; k = int(np.argmin(c))
        if now - c[k] < GAIN:
            break
        now = c[k]; done |= ink[k]; out.append((ways[k][0] / mm + zero, ways[k][1] / mm))
    return out


def brow_lines(g, lm, u):
    """v22.5의 앞머리 사이 눈썹 선을 큰 크기에서 찾는다 (12/17: 미리보기 640 px에서는 한쪽 눈썹을 놓치는 사진이 있음)"""
    k = max(1., BIG / max(g.shape))
    if k > 1:
        g = cv2.resize(g, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
    return [q / k for q in _brow_lines(g, lm * k, u * k)]


M.V5.brow_lines = brow_lines


def inside(q, p, r):
    """획 q의 길이 중 점(가운데 p, 반지름 r) 안에 든 비율"""
    q = np.asarray(q, float)
    n = max(2, int(np.linalg.norm(np.diff(q, axis=0), axis=1).sum()))
    l = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
    a = np.linspace(0, l[-1], n)
    z = np.column_stack([np.interp(a, l, q[:, j]) for j in (0, 1)])
    return (np.linalg.norm(z - p, axis=1) < r).mean()


def outside(s, p, r, short):
    """획 s에서 눈동자(가운데 p, 반지름 r) 밖에 남는 부분만. 눈꺼풀이 눈동자 토막과 한 획으로 이어진 경우. short px보다 짧으면 버림"""
    q, w, t = s
    q = np.asarray(q, float); w = np.broadcast_to(w, len(q))
    l = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
    a = np.linspace(0, l[-1], max(2, int(l[-1]) + 1))
    z = np.column_stack([np.interp(a, l, q[:, j]) for j in (0, 1)]); v = np.interp(a, l, w)
    on = np.linalg.norm(z - p, axis=1) >= r
    runs = np.flatnonzero(np.diff(np.r_[False, on, False])).reshape(-1, 2)
    return [(z[i:j], v[i:j], t) for i, j in runs if j - i > short]


def convert(im, box=X.BOX, widths=X.W_MM, shown=False, scope='face', **kw):
    if scope == X.PICTURE:
        return N.convert(im, box, widths, shown, scope=scope, **kw)
    keep, N.lights = N.lights, lambda c, lm, m, box: ([], m)           # 안광 비우기 끔 (점으로 채움)
    try:
        c, m, st, hair, mm = N.convert(im, box, widths, shown, scope=scope, **kw)
    finally:
        N.lights = keep
    lm = X.locate(c); M.clear()
    if lm is None:
        return c, m, st, hair, mm
    got = eyes(c, lm, mm)
    for _, p, d, _ in got:
        r = d / 2 + .15 / mm
        st = [k for s in st for k in (outside(s, p, r, 1.2 / mm) if inside(s[0], p, r) > COVER else [s])]
    for *_, light in got:
        if light:
            st = N.keep_lights(st, [light[0]], light[1])                      # 눈꺼풀 선이 안광을 지나지 않게
    return c, m, st + [(*k, 'line') for iris, p, _, light in got for k in fill(iris, p, light, mm)], hair, mm


def live(im, scope='face'):
    """미리보기 먹 그림. 눈은 찍은 뒤와 같은 눈동자·안광으로 칠한다"""
    out = M.live(im, scope)
    if out is None or scope == X.PICTURE:
        return out
    pic, seen = out
    y0, y1, x0, x1 = seen[3]
    c = cv2.resize(im[y0:y1, x0:x1], pic.shape[1::-1], interpolation=cv2.INTER_AREA)
    lm = X.locate(c); M.clear()
    if lm is not None:
        tone = pic.reshape(-1, 3).sum(1); ink, paper = pic.reshape(-1, 3)[tone.argmin()].copy(), pic.reshape(-1, 3)[tone.argmax()].copy()
        for iris, _, _, light in eyes(c, lm, X.BOX / max(c.shape[:2])):
            a = X.blur(iris, .7)
            lit = cv2.circle(np.zeros_like(a), tuple(int(round(v * 16)) for v in light[0]), int(round(light[1] * 16)), 1., -1, cv2.LINE_AA, 4) if light else a * 0
            for v, col in ((a, ink), (lit, paper)):
                pic[:] = np.rint(pic * (1 - v[..., None]) + col * v[..., None])
    return pic, seen


paint, paint_ink, save, BOX, PICTURE, EYE_MM = N.paint, N.paint_ink, N.save, N.BOX, N.PICTURE, N.EYE_MM
