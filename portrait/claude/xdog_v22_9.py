"""v22.9: v22.8(사이트 기본, xdog_default.py) + 눈만 큰 사진에서 다시 계산하고 더 가는 선으로. 나머지는 v22.8과 같다.

왜: 카메라로 찍으면 미리보기(640 px)의 먹을 키워 쓰는데, 눈동자가 눈꺼풀에 붙어 획에서 빠지고, 가장 가는 선 0.9 mm가 눈(높이 2~3 mm)에 굵다.
  ① 눈 자리의 먹만 원본 사진에서 1440 px로 다시 딴다 (v22 먹 방식 그대로, 새 모양을 만들지 않음).
  ② 눈에 절반 넘게 걸친 획은 EYE_MM까지 가늘게. 그 밖의 획은 부르는 쪽이 준 굵기 그대로.
  ③ 안광: 사진의 눈동자 안에 실제로 밝은 점이 있으면 그 자리를 비우고 눈동자를 둘레로 긋는다 (먹은 지울 수 없으므로).
     자리는 사진 그대로, 크기는 붓으로 남길 수 있게 적어도 LIGHT_MM. 밝은 점이 없으면 만들지 않음.
xdog_default와 같은 함수 이름(convert, live, paint, ...). v22 단독(xdog_portrait)과 한 프로세스에서 같이 쓰지 말 것.
"""
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

import xdog_default as M

X = M.X
EYE_MM = .70        # 눈 획의 가장 가는 굵기 [mm] (측정표에서 깊이 약 0.3 mm. 0.58은 0.1 mm라 끊길 수 있음)
LIGHT_MM = .6       # 안광으로 비울 지름 [mm]
LIGHT_UP = .18      # 눈동자보다 이만큼 밝아야 안광 (사진 밝기 0~1)
EYES_AGAIN = False  # 찍은 뒤 눈 둘레 선을 사진에서 다시 크게 뽑을지. 끔 = 미리보기에 보인 선 그대로 (12/17 사용자)
OPEN = .16          # 뜬 높이/폭이 이보다 작으면 감은 눈: 새로 계산하지 않음
PAD = .03           # 눈 자리 여유 [얼굴 폭]
EYES = [[33, 246, 161, 160, 159, 158, 157, 173, 133, 155, 154, 153, 145, 144, 163, 7],
        [263, 466, 388, 387, 386, 385, 384, 398, 362, 382, 381, 380, 374, 373, 390, 249]]
_ink_strokes = X.ink_strokes


def shut(p):
    """감은 눈인지 (p = 눈 둘레 점 EYES 순서)"""
    return np.linalg.norm(p[4] - p[12]) < OPEN * np.linalg.norm(p[0] - p[7])


def zone(lm, shape):
    z = np.zeros(shape, np.uint8)
    for e in EYES:
        if shut(lm[e]):
            continue
        cv2.fillConvexPoly(z, cv2.convexHull(np.rint(lm[e]).astype(np.int32)), 1)
    return cv2.dilate(z, X.disk(PAD * np.ptp(lm[:, 0]))) > 0


def lights(c, lm, m, box):
    """사진의 안광 → [(가운데 px)], 안광이 있는 눈은 눈동자 속 어두운 곳을 먹으로 채운 m. 눈동자 자리 = 얼굴 인식 홍채, 판단 = 사진 밝기."""
    out, m = [], m.copy()
    g = cv2.GaussianBlur(cv2.cvtColor(c, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255, (0, 0), max(.8, .002 * np.ptp(lm[:, 0])))
    for e, i in zip(EYES, (468, 473)):
        if shut(lm[e]):
            continue
        o = lm[i]; R = np.linalg.norm(lm[i + 1:i + 5] - o, axis=1).mean()
        yy, xx = np.indices(g.shape)
        open_ = cv2.fillConvexPoly(np.zeros(g.shape, np.uint8), cv2.convexHull(np.rint(lm[e]).astype(np.int32)), 1) > 0
        d = np.hypot(xx - o[0], yy - o[1]); iris = open_ & (d < .95 * R); core = open_ & (d < .7 * R)
        if core.sum() < 30:
            continue
        dark = np.median(g[core]); n, lb, cs, cen = cv2.connectedComponentsWithStats(((g > dark + LIGHT_UP) & iris).astype(np.uint8))
        ok = [k for k in range(1, n) if cs[k, 4] < .2 * np.pi * R * R and np.hypot(*(cen[k] - o)) < .7 * R]
        if not ok:
            continue
        k = max(ok, key=lambda k: g[lb == k].max())
        m |= iris & (g < dark + .5 * LIGHT_UP)
        far = max(0., R - (LIGHT_MM / 2 + EYE_MM) * X.W / box); v = cen[k] - o; l = np.hypot(*v)
        out.append(o + v * min(1, far / max(l, 1e-6)))            # 가장자리 안광은 둘레를 그을 수 있게 조금 안쪽으로
    return out, m


def keep_lights(st, holes, r):
    """안광에 걸리는 획을 둘레로 밀어낸다. 안광을 가로지르면 거기서 끊음."""
    for o in holes:
        new = []
        for q, w, t in st:
            w = np.broadcast_to(w, len(q)).astype(float)
            if not near(q, o, 2 * r + w.max()):
                new.append((q, w, t)); continue
            l = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
            a = np.union1d(l, np.arange(0, l[-1], r / 3))
            z = np.column_stack([np.interp(a, l, q[:, j]) for j in (0, 1)]); v = np.interp(a, l, w)
            d = z - o; h = np.linalg.norm(d, axis=1); need_ = r + v / 2
            z = np.where((h < need_)[:, None], o + d / np.maximum(h, 1e-6)[:, None] * need_[:, None], z)
            cut = np.flatnonzero(np.linalg.norm(np.diff(z, axis=0), axis=1) > 1.2 * r) + 1
            new += [(x, y, t) for x, y in zip(np.split(z, cut), np.split(v, cut)) if len(x) > 1 and np.linalg.norm(np.diff(x, axis=0), axis=1).sum() > r]
        st = new
    return st


def near(q, o, r):
    a, b = q[:-1], q[1:]; v = b - a
    t = np.clip(((o - a) * v).sum(1) / np.maximum((v * v).sum(1), 1e-9), 0, 1)
    return (np.linalg.norm(a + v * t[:, None] - o, axis=1) < r).any()


def big_eyes(im, seen, box):
    """→ 미리보기 먹 크기(긴 변 W)에 맞춘 (눈 자리, 그 자리의 새 먹). 얼굴이 없으면 None."""
    fw, (y0, y1, x0, x1) = seen[2], seen[3]
    h, w = seen[0].shape; k = X.W / M.X.LIVE_W
    c = im[y0:y1, x0:x1]; size = (round(round(w) * k), round(round(h) * k))
    c = cv2.resize(c, size, interpolation=cv2.INTER_AREA if size[0] < c.shape[1] else cv2.INTER_CUBIC)
    lm = X.locate(c)
    if lm is None:
        return None
    if not EYES_AGAIN:                                            # 자리만 알려 주고(눈 획은 더 가늘게) 먹은 미리보기 것
        return zone(lm, c.shape[:2]), None, []
    Z = X.W / 960
    # 눈 둘레만 잘라 계산 (밝기 범위는 사진 전체 값). 12/17: 전체를 계산하느라 찍은 뒤가 느렸음
    conf = X.segment(c); g = cv2.cvtColor(c, cv2.COLOR_BGR2GRAY)
    z = zone(lm, c.shape[:2])
    if not z.any():                                               # 두 눈 다 감음
        return None
    ys, xs = np.nonzero(z); pad = int(.3 * fw * k)
    s = np.s_[max(0, ys.min() - pad):ys.max() + pad, max(0, xs.min() - pad):xs.max() + pad]
    m = np.zeros(c.shape[:2], bool)
    X.TONE = tuple(np.percentile(g[X.biggest(X.blur(1 - conf[0], 3) > .5)], (1, 99)))
    try:
        m[s] = M.V5._ink_map(c[s], conf[(slice(None), *s)], np.zeros(c[s].shape[:2], np.float32), fw * k, Z)[0]
    finally:
        X.TONE = None
    holes, m = lights(c, lm, m, box)
    return zone(lm, m.shape), m, holes


def convert(im, box=X.BOX, widths=X.W_MM, shown=False, scope='face', **kw):
    if shown is True and scope != X.PICTURE:                      # 미리보기 계산이 남아 있지 않으면 다시
        out = M.live(im, scope); shown = out[1] if out else True
    if scope == X.PICTURE or (shown and not isinstance(shown, tuple)):
        return M.convert(im, box, widths, shown, scope=scope, **kw)
    got = {}
    if shown:
        try:
            got['eyes'] = big_eyes(im, shown, box)
        finally:
            M.clear()

    def ink_strokes(m, u, lo, hi):
        eyes = got.get('eyes')
        if eyes is None and not shown:
            eyes = got.get('file')
        if eyes is None or eyes[0].shape != m.shape:
            return _ink_strokes(m, u, lo, hi)
        z, big, got['holes'] = eyes
        m = got['ink'] = m if big is None else np.where(z, big, m)
        thin = min(lo, EYE_MM * X.W / box)

        def share(q):
            i = np.rint(q).astype(int)
            return z[i[:, 1].clip(0, z.shape[0] - 1), i[:, 0].clip(0, z.shape[1] - 1)].mean()
        with ThreadPoolExecutor(2) as ex:                         # 둘을 같이 계산 (미리보기도 획까지 뽑아서, 12/17)
            wide, fine = ex.map(lambda low: _ink_strokes(m, u, low, hi), (lo, thin))
        return [s for s in wide if share(s[0]) <= .5] + [s for s in fine if share(s[0]) > .5]

    draw = X.draw

    def draw_keep(im_, size, fast=False, scope='face'):           # 사진 파일: 이미 큰 계산이라 눈 자리만 알아 둠
        r = draw(im_, size, fast, scope)
        lm = X.locate(r[0]); M.clear()
        if lm is not None:
            holes, big = lights(r[0], lm, r[1], box)
            got['file'] = zone(lm, r[1].shape), big, holes
        return r
    X.ink_strokes = ink_strokes
    if not shown:
        X.draw = draw_keep
    try:
        c, m, st, hair, mm = M.convert(im, box, widths, shown, scope=scope, **kw)
        holes, r, w = got.get('holes', []), LIGHT_MM / 2 / mm, EYE_MM / mm
        st = keep_lights(st, holes, r)
        for o in holes:                                           # 안광 둘레: 사진에서 어두운 눈동자 자리만 한 획으로
            a = np.linspace(0, 2 * np.pi, 49); q = o + (r + w / 2) * np.column_stack([np.sin(a), -np.cos(a)])
            i = np.rint(q).astype(int); on = got['ink'][i[:, 1].clip(0, c.shape[0] - 1), i[:, 0].clip(0, c.shape[1] - 1)]
            if on.all():
                st.append((q, np.full(len(q), w), 'line')); continue
            k = int(np.argmin(on)); q, on = np.roll(q[:-1], -k, 0), np.roll(on[:-1], -k)
            for x, y in np.flatnonzero(np.diff(np.r_[False, on, False])).reshape(-1, 2):
                if y - x > 12:
                    st.append((q[x:y], np.full(y - x, w), 'line'))
        return c, m, st, hair, mm
    finally:
        X.ink_strokes, X.draw = _ink_strokes, draw


live, paint, paint_ink, save, BOX, PICTURE = M.live, M.paint, M.paint_ink, M.save, M.BOX, M.PICTURE
