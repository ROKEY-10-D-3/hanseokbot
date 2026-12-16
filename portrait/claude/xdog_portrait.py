"""사진 → 먹선 초상화 (v22, 2026-12-16 사용자 선택: v21 '먹 그대로').

선은 모두 사진에서 나온다: XDoG 먹을 윤곽 방향으로 고르게 한 모양 + 결을 따라가는 머리카락. 배경은 사람 분할로 지운다.
얼굴 인식은 자리를 찾는 데만 쓴다 (입 = 더 촘촘하게, 턱 = 그림자 두 줄을 한 줄로, 눈 밑 = 애교살 그늘 줄이기).
  convert(im)  → 로봇용 획: 먹 모양을 붓 굵기(W_MM) 획으로 덮은 것     live(im) → 카메라 미리보기용 먹 그림 (획 없이 빠르게)
사이트: hmi/portrait.py.   손으로: python3 xdog_portrait.py 사진 ... --out 새폴더
모델: models/face_landmarker.task, models/selfie_multiclass_256x256.tflite (MediaPipe)
"""
import argparse, hashlib, json, sys, time
from pathlib import Path
import cv2, numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hairflow, headwear                                                   # noqa: E402
from photoline import _smooth, along, paths, tangent              # noqa: E402
from vectorize import simplify                                    # noqa: E402

W = 1440                     # 긴 변 계산 크기 [px]
LIVE_W = 640                 # 미리보기 계산 크기 [px]
W_MM = (.58, 2.0)            # 획 굵기 [mm]. 붓펜 측정표에서 0.52 = 깊이 0(닿기 직전) → 깊이 약 0.1 mm인 0.58부터
BOX = 98.0                   # 초상화 칸 [mm] (hmi/portrait.py와 같은 정사각 칸)
SIGMA = 1.7                  # 얼굴 폭 400 px일 때 XDoG 크기 [px]
PAPER, INK = np.array([236, 247, 251.]), np.array([23, 26, 29.])
blur = lambda a, s: cv2.GaussianBlur(a.astype(np.float32), (0, 0), s)
_seg = _lmk = None


def segment(im):
    """→ 배경·머리·몸 피부·얼굴 피부·옷·소품 확률 (6, h, w)"""
    global _seg
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision
    if _seg is None:
        _seg = vision.ImageSegmenter.create_from_options(vision.ImageSegmenterOptions(
            base_options=BaseOptions(model_asset_path=str(HERE / 'models/selfie_multiclass_256x256.tflite')),
            output_confidence_masks=True))
    r = _seg.segment(mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(im, cv2.COLOR_BGR2RGB)))
    return np.stack([m.numpy_view().squeeze().copy() for m in r.confidence_masks])


def biggest(m):
    n, lb, st, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))
    return lb == 1 + st[1:, 4].argmax() if n > 1 else m


def frame(im):
    """분할만으로 자를 곳 정하기: 얼굴·머리·머리 장식이 다 들어가고 가슴 위까지. → (자른 사진, 장식 마스크, 얼굴 폭 비율, 자른 자리, 자른 곳의 거친 분할)"""
    k = min(1, 640 / max(im.shape[:2]))
    sm = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    c = segment(sm)
    a = c.argmax(0)
    face = biggest(a == 3)
    if face.sum() < 200:
        raise ValueError('얼굴을 찾지 못함')
    ys, xs = np.nonzero(face)
    x0, x1 = np.percentile(xs, (1, 99)); y0, y1 = np.percentile(ys, (1, 99))
    fw = x1 - x0
    box = np.zeros((478, 2)); box[:] = (x0 + x1) / 2, (y0 + y1) / 2       # headwear가 보는 것은 폭·가운데·위 끝뿐
    box[454], box[234], box[10] = (x1, box[0, 1]), (x0, box[0, 1]), (box[0, 0], y0)
    hat = headwear.find(sm, box, a == 5, a == 1, 1 - c[0])
    near = cv2.dilate(face.astype(np.uint8), np.ones((int(.25 * fw) | 1,) * 2, np.uint8)) > 0
    n, lb = cv2.connectedComponents(((a == 1) | (a == 3) | (a == 5) | (hat if hat is not None else False)).astype(np.uint8))
    head = np.isin(lb, np.setdiff1d(np.unique(lb[near]), [0]))            # 얼굴에 이어진 머리만 (뒷사람 빼기)
    hy, hx = np.nonzero(head)
    top, bot = hy.min() - .12 * fw, y1 + .62 * fw
    l, r = min(hx.min() - .1 * fw, x0 - .45 * fw), max(hx.max() + .1 * fw, x1 + .45 * fw)
    l, r = max(l, x0 - .9 * fw), min(r, x1 + .9 * fw)
    H = bot - top
    if r - l < .86 * H:                                                   # 너무 길쭉하면 어깨 쪽으로 넓힘
        g = (.86 * H - (r - l)) / 2; l, r = l - g, r + g
    l, r, top, bot = max(0, l), min(a.shape[1], r), max(0, top), min(a.shape[0], bot)
    if hat is None:
        hat = np.zeros(a.shape, bool)
    at = [int(v / k) for v in (top, bot, l, r)]
    s = np.s_[at[0]:at[1], at[2]:at[3]]
    hat = cv2.resize(hat.astype(np.float32), im.shape[1::-1])
    at[1], at[3] = min(at[1], im.shape[0]), min(at[3], im.shape[1])
    small = c[:, int(top):max(int(top) + 2, int(bot)), int(l):max(int(l) + 2, int(r))]
    return im[s], hat[s], fw / (r - l), at, small


def components(m, area, span):
    _, lb, st, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))
    ok = (st[:, 4] >= area) & (st[:, 2:4].max(1) >= span)
    ok[0] = False
    return ok[lb]


def xdog(g, sigma, p, eps=.02, phi=10.):
    a, b = blur(g, sigma), blur(g, 1.6 * sigma)
    d = a + p * (a - b)
    return np.where(d >= eps, 0, -np.tanh(phi * (d - eps))).astype(np.float32)        # 1 = 먹


def loops(raw, person, conf, fw):
    """옆얼굴에서 배경 위로 나온 안경테: 사람 밖으로 나갔다가 떨어진 두 곳에서 다시 만나는 선만 사람으로 친다."""
    u = fw / 400
    face = biggest(blur(conf[3], 3) > .5).astype(np.uint8)
    near = cv2.distanceTransform(1 - face, cv2.DIST_L2, 5) < .22 * fw
    body = person.astype(np.uint8)
    out = (blur(raw, 1.2 * u) > .3) & near & (cv2.dilate(body, disk(5 * u)) == 0)
    touch = cv2.dilate(body, disk(9 * u)) > 0
    n, lb, st, _ = cv2.connectedComponentsWithStats(out.astype(np.uint8))
    add = np.zeros(person.shape, np.uint8)
    for i in range(1, n):
        if not 40 * u < st[i, 3] < .6 * fw or st[i, 2] < 14 * u:
            continue
        c = lb == i
        k, _, _, cen = cv2.connectedComponentsWithStats((c & touch).astype(np.uint8))
        if k > 2 and np.ptp(cen[1:, 1]) > 35 * u:
            add |= c.astype(np.uint8)
    return cv2.dilate(add, disk(7 * u)) > 0 if add.any() else add > 0


def disk(r):
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * max(1, round(r)) + 1,) * 2)




MOUTH = [61, 291, 0, 17, 37, 267, 84, 314, 40, 270, 91, 321]


def area(lm, ids, shape, r):
    a = cv2.fillConvexPoly(np.zeros(shape, np.uint8), cv2.convexHull(lm[ids]).astype(np.int32), 1)
    return cv2.dilate(a, disk(r)) if r else a


def locate(im):
    """눈·눈썹·입 자리만 (선은 모두 사진에서). 못 찾으면 None → 얼굴 전체를 기본 XDoG로."""
    global _lmk
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision
    if _lmk is None:
        _lmk = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(HERE / 'models/face_landmarker.task')), num_faces=1))
    r = _lmk.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(im, cv2.COLOR_BGR2RGB)))
    if not r.face_landmarks:
        return None
    return np.array([[p.x * im.shape[1], p.y * im.shape[0]] for p in r.face_landmarks[0]], np.float32)


JAW = [132, 58, 172, 136, 150, 149, 176, 148, 152, 377, 400, 378, 379, 365, 397, 288, 361]


def jaw(m, lm, g, skin, tx, ty, u):
    """턱 밑 그림자는 경계가 둘(얼굴→그림자, 그림자→목)이라 두 줄이 됨 → 사진에서 '안은 밝고 밖은 어두운' 경계 한 줄만 남긴다.
    얼굴 인식 턱 위치는 찾을 범위로만 쓰고, 선 자리는 사진 밝기로 정한다. 턱 밖이 피부(목)인 구간만."""
    p = lm[JAW].astype(float)
    t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    p = np.column_stack([np.interp(np.arange(0, t[-1], 2 * u), t, p[:, k]) for k in (0, 1)])
    p = _smooth(p, 8)
    d = np.gradient(p, axis=0); d /= np.linalg.norm(d, axis=1)[:, None]
    n = np.column_stack([d[:, 1], -d[:, 0]]); n *= np.sign(((p - lm.mean(0)) * n).sum(1).mean())
    at = lambda f, o: cv2.remap(f, *[(p[:, None, k] + n[:, None, k] * o).astype(np.float32) for k in (0, 1)], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    o = np.arange(-16, 25) * u
    G = blur(g, 2 * u)
    s = at(G, o - 4 * u) - at(G, o + 4 * u)
    cost = -s + .0015 * np.abs(o / u)                             # 이어지는 한 줄: 옆으로 천천히만 움직이는 최적 경로
    acc, back = cost.copy(), np.zeros(cost.shape, int)
    for i in range(1, len(cost)):
        c = np.stack([np.roll(acc[i - 1], k) + .012 * abs(k) for k in (-1, 0, 1)])
        c[0, -1] = c[2, 0] = 9
        back[i] = np.arange(len(o)) - np.array([-1, 0, 1])[c.argmin(0)]; acc[i] += c.min(0)
    j = [acc[-1].argmin()]
    for i in range(len(cost) - 1, 0, -1):
        j.append(back[i, j[-1]])
    j = np.array(j[::-1]); q = p + n * o[j][:, None]; i = np.arange(len(p))
    neck = at(skin.astype(np.float32), np.arange(6, 22, 4) * u).min(1) > .5
    ok = neck & (np.convolve(s[i, j], np.ones(9) / 9, 'same') > .02)
    ok = cv2.morphologyEx(ok.astype(np.uint8)[None], cv2.MORPH_CLOSE, np.ones((1, 25), np.uint8))[0] > 0
    v = at(m.astype(np.float32), np.arange(-14, 43) * u) > .5     # 턱을 가로질러 만나는 먹 줄 수
    two = (np.diff(v.astype(int), axis=1) == 1).sum(1) + v[:, 0] >= 2
    m = m.copy(); q = _smooth(q, 4)
    for a, b in np.flatnonzero(np.diff(np.r_[False, ok, False])).reshape(-1, 2):
        if (b - a) * 2 * u < 50 * u or two[a:b].mean() < .35:     # 한 줄로 잘 나온 턱은 그대로 (시험 사진: 두 줄 .49~.64, 한 줄 .09~.17)
            continue
        band = np.zeros(m.shape, np.uint8)
        cv2.fillPoly(band, [np.rint(np.vstack([q[a:b] - n[a:b] * 14 * u, (q[a:b] + n[a:b] * 42 * u)[::-1]])).astype(np.int32)], 1)
        near = cv2.distanceTransform(cv2.polylines(np.ones(m.shape, np.uint8), [np.rint(q[a:b]).astype(np.int32)], False, 0, 1), cv2.DIST_L2, 5)
        along_jaw = np.zeros(m.shape, np.float32)
        yy, xx = np.nonzero(band & m)
        e = np.linalg.norm(q[a:b][None] - np.column_stack([xx, yy])[:, None], axis=2).argmin(1) + a
        along_jaw[yy, xx] = np.abs(tx[yy, xx] * d[e, 0] + ty[yy, xx] * d[e, 1])
        m[(band > 0) & skin & ((near < 14 * u) | (along_jaw > .75))] = False       # 턱과 나란한 선만 지움 (목선은 둠)
        for e, r in ((a, a + 6), (b - 1, b - 7)):                  # 턱 끝이 옆 윤곽 바로 앞에서 끊기면 잇기
            yy, xx = np.nonzero(m)
            v = np.column_stack([xx, yy]) - q[e]; l = np.linalg.norm(v, axis=1)
            f = (q[e] - q[r]) / np.linalg.norm(q[e] - q[r])
            c = np.flatnonzero((l < 34 * u) & (v @ f > .5 * l))
            if len(c):
                h = c[l[c].argmin()]
                cv2.line(m.view(np.uint8), tuple(int(z) for z in np.rint(q[e])), (int(xx[h]), int(yy[h])), 1, max(2, round(4.5 * u)))
        for x in range(a, b - 1):
            w = np.interp(s[x, j[x]], (.03, .2), (4.5, 8)) * u
            cv2.line(m.view(np.uint8), *[tuple(int(v) for v in np.rint(q[z])) for z in (x, x + 1)], 1, max(2, round(w)))
    return m


LIDS = [[33, 7, 163, 144, 145, 153, 154, 155, 133], [263, 249, 390, 373, 374, 380, 381, 382, 362]]


def under_eye(m, lm, u, keep=.5, width=2.6):
    """아래 눈꺼풀보다 아래에 생긴 애교살 그늘 선: 짧은 조각은 지우고, 긴 선은 가운데 keep만 가늘게 남긴다. 눈·안경은 안 건드림."""
    m = m.copy(); yy, xx = np.nonzero(m)
    whole = cv2.connectedComponentsWithStats(m.astype(np.uint8))[1]
    size = np.bincount(whole.ravel())
    for ids in LIDS:
        p = lm[ids].astype(float); w = np.linalg.norm(p[-1] - p[0]); ax = (p[-1] - p[0]) / w
        dn = np.array([-ax[1], ax[0]]); dn *= np.sign(dn[1])
        q = np.column_stack([xx, yy]) - p[0]; a = q @ ax
        la, lb = (p - p[0]) @ ax, (p - p[0]) @ dn; o = np.argsort(la)
        d = q @ dn - np.interp(a, la[o], lb[o])
        s = (d > 6 * u) & (d < 30 * u) & (a > -.12 * w) & (a < 1.12 * w)
        z = np.zeros(m.shape, np.uint8); z[yy[s], xx[s]] = 1
        n, c = cv2.connectedComponents(z)
        for i in range(1, n):
            y, x = np.nonzero(c == i); t = (np.column_stack([x, y]) - p[0]) @ ax
            alone = len(y) > .6 * size[whole[y[0], x[0]]]
            if np.ptp(t) < .5 * w and not alone:                  # 안경테·속눈썹에 붙은 조각
                continue
            m[y, x] = False
            if np.ptp(t) < .5 * w:
                continue
            b = np.linspace(*(t.min() + np.ptp(t) * np.array([.5 - keep / 2, .5 + keep / 2])), 12)
            v = np.array([np.median(np.column_stack([x, y])[np.abs(t - k) < max(2, .04 * w)], axis=0) for k in b])
            cv2.polylines(m.view(np.uint8), [np.rint(_smooth(v, 1.5)).astype(np.int32)], False, 1, max(2, round(width * u)))
    return m


def ink_map(im, conf, hat, fw, Z):
    u = fw / 400                                                  # 얼굴 폭 400 px 기준 배율
    person = biggest((blur(1 - conf[0], 3) > .5) | (hat > .5))
    hair = (blur(conf[1], 3) > .5) & (hat < .5)
    lab = cv2.cvtColor(im.astype(np.float32) / 255, cv2.COLOR_BGR2Lab)
    tx, ty = tangent(cv2.resize(lab, None, fx=.5 / Z * 1.25, fy=.5 / Z * 1.25, interpolation=cv2.INTER_AREA), 2.6)
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    lo, hi = np.percentile(g[person], (1, 99))
    g = np.clip((g - lo) / max(hi - lo, 40), 0, 1).astype(np.float32)
    g = cv2.bilateralFilter(g, 11, .08, 4 * Z)
    raw = xdog(g, SIGMA * u, 100)
    lm = locate(im)
    if lm is not None:                                            # 입 둘레만 더 촘촘한 XDoG. 눈은 기본 XDoG 그대로 (12/16 사용자 선택)
        z = np.zeros(g.shape, np.uint8)
        z |= area(lm, MOUTH, g.shape, 12 * u)
        z = blur(z, 6 * u)
        raw = (raw * (1 - z) + xdog(g, .65 * SIGMA * u, 140) * z).astype(np.float32)
    person |= loops(raw, person, conf, fw)
    raw *= person
    flow = along(cv2.resize(raw, tx.shape[::-1], interpolation=cv2.INTER_AREA), tx, ty, 2.6)
    flow = cv2.resize(flow, raw.shape[::-1], interpolation=cv2.INTER_CUBIC)
    r = .33 * blur(raw > .45, 1.2 * Z) + .67 * blur(flow, .9 * Z)
    weak = np.clip((.016 - (blur(g, 6 * Z) - blur(g, 2 * Z))) / .016, 0, 1)                   # 옅은 피부 얼룩은 더 엄하게
    m = components((r > .40 + .13 * weak) & person, 90 * u * u, 20 * u)
    # 턱처럼 완만한 경계: 넓은 XDoG에서 길게 이어지고 가는 먹이 없는 곳만
    skin = blur(conf[2] + conf[3], 3) > .5
    wide = blur(xdog(blur(g, 3 * u), 5.0 * u, 60, eps=.0), 2 * u) > .5
    free = cv2.distanceTransform((~m).astype(np.uint8), cv2.DIST_L2, 5) > 9 * u
    edge = cv2.distanceTransform(skin.astype(np.uint8), cv2.DIST_L2, 5) > 6 * u
    wide = components(wide & skin & free & edge, 0, 75 * u)
    thin = cv2.ximgproc.thinning(wide.astype(np.uint8) * 255)
    m |= cv2.dilate(thin, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(3, round(6 * u)),) * 2)) > 0
    if lm is not None:
        m = under_eye(m, lm, u)
        m = jaw(m, lm, g, skin, *[cv2.resize(t, g.shape[::-1]) for t in (tx, ty)], u)
    return m, person, hair, g


def dots(rest, ps, dist, hi):
    """중심선이 점뿐이라 길이 안 나온 둥근 덩어리(눈동자 등)의 길: 작으면 짧게 찍고, 붓보다 크면 가장자리를 한 바퀴."""
    n, lb = cv2.connectedComponents(rest.astype(np.uint8))
    has = np.unique(np.concatenate([lb[p[:, 1].astype(int), p[:, 0].astype(int)] for p in ps])) if ps else []
    out = []
    for i in np.setdiff1d(np.arange(1, n), has):
        d = np.where(lb == i, dist, 0)
        y, x = np.unravel_index(d.argmax(), d.shape); r = d[y, x] - hi / 2
        if r > 1:
            t = np.linspace(0, 2 * np.pi, max(12, int(2 * np.pi * r)))
            out.append(np.column_stack([x + r * np.cos(t), y + r * np.sin(t)]))
        else:
            out.append(np.column_stack([np.linspace(max(0, x - 2), min(d.shape[1] - 1, x + 2), 5), np.full(5, y)]))
    return out


def ink_strokes(m, u, lo, hi):
    """먹 모양 m을 폭 lo~hi [px] 획으로 덮는다 → [(점, 폭, 'line')]. 한 획보다 넓은 곳은 남은 자리를 다시 따서 덧칠."""
    h, w = m.shape
    done, out, rest = np.zeros((h, w), np.uint8), [], m
    for _ in range(4):
        dist = cv2.distanceTransform(cv2.copyMakeBorder(rest.astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_CONSTANT), cv2.DIST_L2, 5)[1:-1, 1:-1]
        new = 0
        ps = paths(rest.astype(np.uint8) * 255, 3 * u)
        for p in sorted(ps + dots(rest, ps, dist, hi), key=len, reverse=True):
            f = _smooth(p, 1.5 * u)
            v = np.clip(2 * dist[p[:, 1].astype(int), p[:, 0].astype(int)], lo, hi)
            k = min(int(4 * u) | 1, (len(p) - 1) // 2 * 2 + 1)
            v = np.convolve(np.pad(v, k // 2, mode='edge'), np.ones(k) / k, 'valid')
            t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(f, axis=0), axis=1))]
            j = [np.linalg.norm(f - a, axis=1).argmin() for a in simplify(f, .4)]
            j = np.unique(np.r_[0, j, np.searchsorted(t, np.arange(0, t[-1], 5 * u)), len(f) - 1])      # 굵기 변화도 남김
            q, v = f[j], v[j]
            a, b = np.maximum(0, q.min(0) - hi).astype(int), (q.max(0) + hi + 1).astype(int)
            s = np.s_[a[1]:b[1], a[0]:b[0]]
            c = np.zeros(m[s].shape, np.uint8)
            for d, e, r in zip(q[:-1] - a, q[1:] - a, (v[:-1] + v[1:]) / 2):
                cv2.line(c, tuple(np.rint(d).astype(int).tolist()), tuple(np.rint(e).astype(int).tolist()), 1, max(1, round(r)))
            gain = int((c & rest[s] & (done[s] == 0)).sum())
            if gain < max(.3 * c.sum(), 1.2 * lo * lo):           # 이미 칠한 곳에 붙은 잔가지
                continue
            done[s] |= c; out.append((q, v, 'line')); new += 1
        rest = cv2.morphologyEx((m & (done == 0)).astype(np.uint8), cv2.MORPH_OPEN, disk(.5 * lo)) > 0
        if not new or not rest.any():
            break
    return out


def add_outline(m, person, u):
    """밝기 차이가 없어 XDoG에 안 나온 몸 둘레만 분할 경계로 보충한 먹 영역."""
    far = cv2.distanceTransform((~m).astype(np.uint8), cv2.DIST_L2, 5)
    soft = blur(person, 5 * u) > .5
    h, w = m.shape
    c = np.zeros((h, w), np.uint8)
    for p in cv2.findContours(soft.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
        p = _smooth(p[:, 0].astype(float), 8 * u)
        x, y = p[:, 0].astype(int).clip(0, w - 1), p[:, 1].astype(int).clip(0, h - 1)
        ok = (far[y, x] > 7 * u) & (x > 5) & (x < w - 6) & (y > 5) & (y < h - 6)
        for a, b in np.flatnonzero(np.diff(np.r_[False, ok, False])).reshape(-1, 2):
            if far[y[a:b], x[a:b]].max() > 11 * u and b - a > 25 * u:
                a, b = max(0, a - int(5 * u)), b + int(5 * u)            # 이웃 먹에 닿게
                cv2.polylines(c, [np.rint(p[a:b]).astype(np.int32)], False, 1, max(2, round(5 * u)))
    return m | (c > 0)


def hair_strokes(g, hair, fw, Z, sep=.061):
    k = .5 / Z                                                    # 결은 작은 크기에서 계산
    small = cv2.resize(g, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) * 255
    hm = cv2.resize(hair.astype(np.uint8), small.shape[::-1], interpolation=cv2.INTER_NEAREST) > 0
    f = fw * k
    if hm.sum() < .05 * f * f:
        return []
    dirs, rank = hairflow.field(small, hm, f, prior=.045)
    inner = cv2.distanceTransform(cv2.copyMakeBorder(hm.astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_CONSTANT), cv2.DIST_L2, 5)[1:-1, 1:-1] > .035 * f
    out = []
    for p in hairflow.streamlines(dirs, inner, rank, sep * f, 3 * f, .15 * f, 75):
        q = simplify(_smooth(p / k, 6 * Z), .6)
        s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
        out.append((q, fw / 400 * (1.6 + 3.2 * np.sin(np.pi * s / s[-1]).clip(0) ** .7), 'hair'))
    return out


def turn(p, q, r):
    """획 p 끝에서 q 시작으로 이을 때 꺾이는 가장 큰 각 [도] (방향은 길이 r에서 잼, 틈이 거의 없으면 두 획의 방향만)."""
    a = p[-1] - p[max(0, len(p) - 1 - np.searchsorted(np.cumsum(np.linalg.norm(np.diff(p[::-1], axis=0), axis=1)), r) - 1)]
    b = q[min(len(q) - 1, np.searchsorted(np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1)), r) + 1)] - q[0]
    g = q[0] - p[-1]
    v = [a, g, b] if np.linalg.norm(g) > .3 * r else [a, b]
    f = lambda c, d: np.degrees(np.arccos(np.clip(c @ d / max(1e-9, np.linalg.norm(c) * np.linalg.norm(d)), -1, 1)))
    return max(f(c, d) for c, d in zip(v, v[1:]))


def join(st, gap, bend=60):
    """끝과 시작이 gap [px] 안이고 완만하게(bend도 이하) 이어지는 이웃 획은 붓을 들지 않고 한 획으로 (12/16: 그리는 시간의 절반이 붓 들고 옮기기)."""
    out = []
    for q, w, t in st:
        if out and out[-1][2] == t and np.linalg.norm(out[-1][0][-1] - q[0]) <= gap and turn(out[-1][0], q, gap) <= bend:
            p, v, _ = out[-1]
            i = int(np.linalg.norm(p[-1] - q[0]) < 1)                 # 같은 점 겹침 빼기
            out[-1] = (np.vstack([p, q[i:]]), np.r_[v, w[i:]], t)
        else:
            out.append((q, w, t))
    return out


def fit_time(st, limit, mm, weight, gap, pen_s=1.2, speed=20.):
    """획마다 pen_s(들고 옮기기 [s]) + 길이/speed [mm/s]로 어림해 limit [s] 안에 들 때까지 덜 중요한 획부터 뺀다: 옷·목 → 머릿결 → 얼굴. 얼굴 안은 거의 안 뺌. → 순서 정하고 이은 획."""
    def worth(s):
        x, y = s[0].astype(int).T
        wt = weight[y.clip(0, weight.shape[0] - 1), x.clip(0, weight.shape[1] - 1)].mean()
        return wt * np.linalg.norm(np.diff(s[0], axis=0), axis=1).sum() * s[1].mean()
    rest = sorted(st, key=worth)
    while True:
        out = join(order(rest), gap)
        t = sum(pen_s + np.linalg.norm(np.diff(q, axis=0), axis=1).sum() * mm / speed for q, _, _ in out)
        if t <= limit or len(rest) < 10:
            return out
        rest = rest[max(1, int((t - limit) / 4)):]


def order(st):
    """가까운 획부터 (얼굴 먼저, 머리 나중)."""
    out, pos = [], np.zeros(2)
    for tag in ('line', 'hair'):
        rest = [s for s in st if s[2] == tag]
        while rest:
            d = [(np.linalg.norm(s[0][e] - pos), i, e) for i, s in enumerate(rest) for e in (0, -1)]
            _, i, e = min(d)
            q, w, t = rest.pop(i)
            if e:
                q, w = q[::-1], w[::-1]
            out.append((q, w, t)); pos = q[-1]
    return out


def paint(st, shape, k=2):
    c = np.zeros((shape[0] * k, shape[1] * k), np.uint8)
    for q, w, _ in st:
        for a, b, v in zip(q[:-1], q[1:], (w[:-1] + w[1:]) / 2):
            cv2.line(c, tuple(np.rint(a * k).astype(int).tolist()), tuple(np.rint(b * k).astype(int).tolist()), 255, max(1, round(v * k)), cv2.LINE_AA)
    a = cv2.resize(c, shape[1::-1], interpolation=cv2.INTER_AREA)[..., None] / 255
    return np.uint8(PAPER + (INK - PAPER) * a)


def draw(im, size, fast=False):
    """→ (자른 사진, 먹 마스크, 머릿결 획, 얼굴 폭 [px], 원본에서 자른 자리, 획 중요도 지도)"""
    im, hat, fw, at, small = frame(im)
    k = size / max(im.shape[:2]); Z = size / 960                  # Z: 화소 단위 필터 배율
    im = cv2.resize(im, (round(im.shape[1] * k), round(im.shape[0] * k)), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    fw *= im.shape[1]
    hat = cv2.resize(hat, im.shape[1::-1])
    conf = np.stack([cv2.resize(a, im.shape[1::-1]) for a in small]) if fast else segment(im)      # fast: 분할을 다시 안 함
    m, person, hair, g = ink_map(im, conf, hat, fw, Z)
    u = fw / 400
    d = cv2.distanceTransform(cv2.morphologyEx(hair.astype(np.uint8), cv2.MORPH_CLOSE, disk(13 * u)), cv2.DIST_L2, 5)   # 머리 속 반사광 틈도 머리
    m = add_outline(m & (d < .012 * fw), person, u)
    e = max(1, round(4 * size / W))
    m[:e] = m[-e:] = m[:, :e] = m[:, -e:] = False
    need = np.full(m.shape, 24 * u, np.float32)                   # 이보다 작은 조각은 버림: 얼굴은 짧은 선도 살리고
    need[d > 0] = 45 * u                                          # 앞머리 끝, 옷은 긴 선만
    need[blur(conf[4], 3) > .5] = 70 * u
    need[(blur(conf[0], 3) > .5) & (hat < .5)] = 90 * u           # 몸 밖 조각
    n, lb, cs, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))
    ok = np.zeros(n, bool)
    for i in range(1, n):
        a = np.s_[cs[i, 1]:cs[i, 1] + cs[i, 3], cs[i, 0]:cs[i, 0] + cs[i, 2]]
        ok[i] = np.hypot(*cs[i, 2:4]) > .8 * np.median(need[a][lb[a] == i])
    face = biggest(blur(conf[3], 3) > .5).astype(np.uint8)        # 획의 중요도: 얼굴(눈·코·입·안경) 20, 머리 1.5, 옷·목 .5
    hull = cv2.fillConvexPoly(np.zeros_like(face), cv2.convexHull(cv2.findNonZero(face)), 1)
    weight = np.where(hull > 0, 20, np.where((d > 0) | (hat > .5), 1.5, .5)).astype(np.float32)
    return im, ok[lb], hair_strokes(g, hair, fw, Z), fw, at, weight


def paint_ink(m, hair, Z):
    """먹 모양 그대로 + 머릿결 (획으로 바꾸기 전 = 기준 그림)."""
    a = np.clip((blur(m, .8 * Z) - .5) * 2.2 + .5, 0, 1)[..., None]
    return np.uint8(paint(hair, m.shape) * (1 - a) + INK * a)


def convert(im, box=BOX, widths=W_MM, shown=False, join_mm=1., limit=None):
    """→ (자른 사진, 먹 마스크, 그리는 순서의 획 [(점 px, 폭 px, 종류)], 머릿결, 배율 mm/px). 얼굴이 없으면 ValueError.
    shown: live()가 보여 준 그 사진 → 화면에 보인 먹 모양 그대로 획을 만든다 (크기만 W로 키움).
    live()가 돌려준 계산 결과(seen)를 주면 선을 다시 뽑지 않고, True면 같은 방식으로 다시 뽑는다.
    join_mm: 이만큼 가까운 획은 붓을 들지 않고 이음 (0 = 안 이음). limit: (그림 시간 목표 [s], 획 하나 들고 옮기기 [s], 긋는 속도 [mm/s]), 넘으면 덜 중요한 획을 뺌 (없으면 다 그림)."""
    if shown:
        m, hair, fw, (y0, y1, x0, x1), weight = shown if isinstance(shown, tuple) else draw(im, LIVE_W, fast=True)[1:]
        im = cv2.resize(im[y0:y1, x0:x1], m.shape[::-1], interpolation=cv2.INTER_AREA)
        k = W / LIVE_W; size = (round(im.shape[1] * k), round(im.shape[0] * k))
        im = cv2.resize(im, size, interpolation=cv2.INTER_CUBIC)
        m = cv2.resize(blur(m, .8 * LIVE_W / 960), size, interpolation=cv2.INTER_CUBIC) > .5
        hair, fw = [(q * k, w * k, t) for q, w, t in hair], fw * k
    else:
        im, m, hair, fw, _, weight = draw(im, W)
    mm = box / W
    lo, hi = (v / mm for v in widths)
    hair = [(q, np.clip(w, lo, hi), t) for q, w, t in hair]
    st = ink_strokes(m, fw / 400, lo, hi) + hair
    if limit:
        st = fit_time(st, limit[0], mm, cv2.resize(weight, m.shape[::-1], interpolation=cv2.INTER_NEAREST), join_mm / mm, *limit[1:])
    else:
        st = join(order(st), join_mm / mm) if join_mm else order(st)
    return im, m, st, hair, mm


def live(im):
    """카메라 한 장 → (같은 크기의 먹 그림, convert(shown=)에 줄 계산 결과). 얼굴 둘레만 그리고 나머지는 종이색. 얼굴이 없으면 None."""
    try:
        seen = draw(im, LIVE_W, fast=True)[1:]                    # 사진은 빼고 (먹 마스크, 머릿결, 얼굴 폭, 자리)만
    except ValueError:
        return None
    m, hair, _, (y0, y1, x0, x1), _ = seen
    out = np.empty_like(im); out[:] = PAPER
    out[y0:y1, x0:x1] = cv2.resize(paint_ink(m, hair, LIVE_W / 960), (x1 - x0, y1 - y0), interpolation=cv2.INTER_AREA)
    return out, seen


def save(out, st, shape):
    mm = BOX / max(shape[:2])
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{shape[1]*mm:.2f}mm" height="{shape[0]*mm:.2f}mm" viewBox="0 0 {shape[1]*mm:.2f} {shape[0]*mm:.2f}" stroke="#1d1a17" stroke-linecap="round">']
    js = []
    for q, w, t in st:
        a = np.column_stack([q * mm, w * mm]).round(3)
        js.append({'part': t, 'pts': a.tolist()})
        svg += [f'<line x1="{p[0]}" y1="{p[1]}" x2="{r[0]}" y2="{r[1]}" stroke-width="{(p[2]+r[2])/2:.3f}"/>' for p, r in zip(a[:-1], a[1:])]
    (out / 'face.svg').write_text('\n'.join(svg + ['</svg>']))
    (out / 'strokes.json').write_text(json.dumps({'unit': 'mm [x, y, width]', 'box_mm': BOX, 'strokes': js}))


def same(crop, m, st, hair):
    """획으로 그린 그림과 먹 그림이 겹치는 정도 (IoU, 1 = 똑같음)."""
    a, b = (v.mean(2) < 140 for v in (paint(st, crop.shape), paint_ink(m, hair, W / 960)))
    return (a & b).sum() / max(1, (a | b).sum())


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('photos', nargs='+', type=Path); ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True)
    locate(np.zeros((64, 64, 3), np.uint8)); segment(np.zeros((64, 64, 3), np.uint8))                      # 모델 켜는 시간은 따로 (앱에서는 켜 둠)
    log = [' '.join(['python3'] + sys.argv), 'code ' + hashlib.sha256(Path(__file__).read_bytes()).hexdigest()]
    for i, f in enumerate(a.photos):
        from PIL import Image
        im = np.array(Image.open(f).convert('RGB'))[..., ::-1].copy()
        t = time.perf_counter(); crop, m, st, hair, mm = convert(im); t = time.perf_counter() - t
        d = a.out / f'{i}'; d.mkdir()
        save(d, st, crop.shape)
        cv2.imwrite(str(d / 'crop.png'), crop); cv2.imwrite(str(d / 'result.png'), paint(st, crop.shape))
        cv2.imwrite(str(d / 'ink.png'), paint_ink(m, hair, W / 960)); cv2.imwrite(str(d / 'mask.png'), 255 - m.astype(np.uint8) * 255)
        line = f'{i} {f} {hashlib.sha256(f.read_bytes()).hexdigest()[:16]} convert {t:.2f}s strokes {len(st)} 먹과 일치 {same(crop, m, st, hair):.3f}'
        print(line); log.append(line)
    (a.out / 'RUN.txt').write_text('\n'.join(log) + '\n')
