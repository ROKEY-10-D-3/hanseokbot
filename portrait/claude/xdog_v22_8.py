"""v22.8: v22.7 + 시스루 앞머리를 정수리부터 잇기, 턱선 한 줄 정리, 겹선·토막 정리.

  ① 시스루 앞머리: v22.6은 가닥이 이마에만 떠 있어 빗금처럼 보임. 이마 높이에서 사진의 어두운 가닥을 고르고,
     거기서 위로는 결 방향을 따라 정수리까지, 아래로는 눈썹 위까지 한 획으로 긋는다. 살이 많이 비칠수록 간격을 넓힌다.
     남는 머리는 v22처럼 긴 흐름선. (위쪽 연결은 결 방향을 따라 만든 선이고, 사진에서 그대로 딴 선은 아님)
  ② 턱선: 목과 맞닿는 턱에서 '안은 밝고 밖은 어두운' 경계가 보이는 구간만 매끈한 한 획. 안 보이면 안 그림.
  ③ 이마 경계선: 구불거림을 줄이고, 얼굴과 떨어진 피부 조각에서 생긴 토막은 뺌.
  ④ 이미 그은 먹선 바로 옆에 나란한 머릿결은 그 부분을 뺌 (두 줄로 보이던 것).
  ⑤ 시스루가 아닌 머리: 짧은 토막 대신 긴 덩어리 경계선 + v22 간격의 긴 흐름선 (듬성하던 것).
  손으로: python3 xdog_v22_8.py 사진 ... --out 새폴더      (같은 프로세스에서 이전 버전과 함께 쓰지 말 것)
"""
import argparse, hashlib, sys, time
from pathlib import Path
import cv2, numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xdog_v22_7 as V7                                           # noqa: E402  (v22.6~v22 함수를 감싼 상태)
import hairflow                                                    # noqa: E402
from photoline import _smooth                                      # noqa: E402
from vectorize import simplify                                    # noqa: E402

V6, V, X = V7.V6, V7.V, V7.X
ROW = .45           # 가닥을 고르는 높이: 이마 꼭대기(0) ~ 눈썹(1)
BANG_GAP = (1.9, 3.4)  # 앞머리 가닥 간격 [mm] (살 안 비침, 다 비침)
CROWN_GAP = 1.3     # 위로 이어 갈 때 옆 가닥과 이보다 가까워지면 멈춤 [mm]
REST_SEP = .061     # 나머지 머리 흐름선 간격 (v22와 같음) [얼굴 폭]
HAIR_OFF = 1.6      # 먹선과 이보다 가까운 머릿결은 뺌 [mm]
EDGE_LONG = .25    # 시스루가 아닌 머리: 덩어리 경계선은 이보다 긴 것만, 나머지는 긴 흐름선으로 채움 [얼굴 폭]
HAIR_MIN = .10      # 빼고 남은 머릿결 최소 길이 [얼굴 폭]
EDGE_SMOOTH = .015  # 이마 경계선 매끈함 [얼굴 폭]
EDGE_CLEAR = .03    # 이마 경계선 둘레, 머리 쪽 먹 조각 지움 [얼굴 폭]
JAW_SEE = .02       # 턱 안팎 밝기 차이(0~1)가 이보다 커야 그림
JAW_MIN = 50        # 턱 구간 최소 길이 [얼굴 폭/400]

_v27_ink_map, _v27_ink_strokes, _v26_hair_strokes = X.ink_map, X.ink_strokes, X.hair_strokes
_v27_hairline = V7.hairline
_st = {}


def hairline(im, conf, hat, lm, fw, zone):
    c = conf.copy()
    s = EDGE_SMOOTH * fw
    c[1] = X.blur(conf[1], s)                                     # 가장자리 잔굴곡을 줄임
    face = X.biggest(X.blur(conf[3], 3) > .5)                     # 얼굴에서 떨어진 피부 조각은 이마가 아님
    c[3] = conf[3] * cv2.dilate(face.astype(np.uint8), np.ones((5, 5), np.uint8))
    return [_smooth(p, .02 * fw) for p in _v27_hairline(im, c, hat, lm, fw, zone)]


V7.hairline = hairline


def jaw_line(m, lm, g, skin, u):
    """→ (먹, 턱 획들). 자리 찾기는 v22 jaw와 같은 방식(사진 밝기로 정한 이어지는 최적 경로), 그리는 것은 보이는 구간 한 줄."""
    p = lm[X.JAW].astype(float)
    t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    p = _smooth(np.column_stack([np.interp(np.arange(0, t[-1], 2 * u), t, p[:, k]) for k in (0, 1)]), 8)
    d = np.gradient(p, axis=0); d /= np.linalg.norm(d, axis=1)[:, None]
    n = np.column_stack([d[:, 1], -d[:, 0]]); n *= np.sign(((p - lm.mean(0)) * n).sum(1).mean())
    at = lambda f, o: cv2.remap(f, *[(p[:, None, k] + n[:, None, k] * o).astype(np.float32) for k in (0, 1)], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    o = np.arange(-16, 25) * u; G = X.blur(g, 2 * u)
    s = at(G, o - 4 * u) - at(G, o + 4 * u)
    cost = -s + .0015 * np.abs(o / u)
    acc, back = cost.copy(), np.zeros(cost.shape, int)
    for i in range(1, len(cost)):
        c = np.stack([np.roll(acc[i - 1], k) + .012 * abs(k) for k in (-1, 0, 1)]); c[0, -1] = c[2, 0] = 9
        back[i] = np.arange(len(o)) - np.array([-1, 0, 1])[c.argmin(0)]; acc[i] += c.min(0)
    j = [acc[-1].argmin()]
    for i in range(len(cost) - 1, 0, -1):
        j.append(back[i, j[-1]])
    j = np.array(j[::-1]); q = _smooth(p + n * o[j][:, None], 8)
    neck = at(skin.astype(np.float32), np.arange(6, 22, 4) * u).min(1) > .5
    ok = neck & (np.convolve(s[np.arange(len(p)), j], np.ones(9) / 9, 'same') > JAW_SEE)
    ok = cv2.morphologyEx(ok.astype(np.uint8)[None], cv2.MORPH_CLOSE, np.ones((1, 15), np.uint8))[0] > 0
    m, out = m.copy(), []
    for a, b in np.flatnonzero(np.diff(np.r_[False, ok, False])).reshape(-1, 2):
        if (b - a) * 2 * u < JAW_MIN * u:
            continue
        near = cv2.distanceTransform(cv2.polylines(np.ones(m.shape, np.uint8), [np.rint(q[a:b]).astype(np.int32)], False, 0, 1), cv2.DIST_L2, 5)
        m[skin & (near < 14 * u)] = False
        n_, lb, cs, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))     # 턱 바로 밑 그림자 토막
        bit = np.hypot(cs[:, 2], cs[:, 3]) < 70 * u; bit[0] = False
        out_ = np.ones(n_, bool); out_[np.unique(lb[~(skin & (near < 45 * u))])] = False
        low = np.ones(n_, bool); low[np.unique(lb[:int(q[a:b, 1].max())])] = False
        m[(bit & out_ & low)[lb]] = False
        out.append(q[a:b])
    return m, out


def ink_map(im, conf, hat, fw, Z):
    m, person, H, g = _v27_ink_map(im, conf, hat, fw, Z)
    _st.clear()
    lm = X.locate(im)
    if lm is None:
        return m, person, H, g
    lines = V7._st.get('lines', [])
    c = np.ones(m.shape, np.uint8)
    for p in lines:
        cv2.polylines(c, [np.rint(p).astype(np.int32)], False, 0, 1)
    if lines:
        near = cv2.distanceTransform(c, cv2.DIST_L2, 5) < EDGE_CLEAR * fw
        m = m & ~(near & (X.blur(conf[1], 3) > .5) & ~V6._st.get('face', np.zeros(m.shape, bool)))
    hm = (X.blur(conf[1], 3) > .5).astype(np.uint8)               # 머리 속 윤기가 구멍으로 잡힌 곳의 먹 조각
    n, lb, cs, _ = cv2.connectedComponentsWithStats(1 - hm)
    hole = (cs[:, 4] < (.15 * fw) ** 2); hole[0] = False
    m = m & ~((cv2.dilate(hole[lb].astype(np.uint8), X.disk(.03 * fw)) > 0) & ~V6._st.get('face', np.zeros(m.shape, bool)))
    m, jl = jaw_line(m, lm, g, X.blur(conf[2] + conf[3], 3) > .5, fw / 400)
    ink = m.copy().astype(np.uint8)
    for p in lines + jl:
        cv2.polylines(ink, [np.rint(p).astype(np.int32)], False, 1, 2)
    _st.update(jaw=jl, ink=ink, lm=lm, see=V._st.get('zone') is not None, fw=fw)
    return m, person, H, g


def ink_strokes(m, u, lo, hi):
    st = _v27_ink_strokes(m, u, lo, hi)
    for p in _st.get('jaw', []):
        t = np.linspace(0, 1, len(p))
        st.append((p, lo * (1 + .3 * np.clip(np.minimum(t, 1 - t) / .2, 0, 1)), 'line'))
    return st


def follow(p, dirs, room, busy, stop, down):
    """결 방향을 따라 위(down=False) 또는 아래로. room 밖이거나 이미 그은 가닥에 stop보다 가까우면 끝."""
    out, prev = [p], np.array([0., 1. if down else -1.])
    while len(out) < 4 * V6.F:
        x, y = np.rint(out[-1]).astype(int)
        v = dirs[y, x] * (1 if dirs[y, x] @ prev >= 0 else -1)
        if len(out) > 1 and v @ prev < .85:
            break
        q = out[-1] + v; i, j = np.rint(q[::-1]).astype(int)
        if not (0 <= i < room.shape[0] and 0 <= j < room.shape[1]) or not room[i, j] or busy[i, j] < stop:
            break
        out.append(q); prev = v
    return np.array(out)


def long_hair(lo, edges):
    """머리 전체의 획. 시스루: 가닥을 정수리부터. 아니면 긴 덩어리 경계선(edges)을 먼저 두고 나머지를 긴 흐름선으로."""
    lab, n, D, S, dirs, rank, Hs, k = V6.clumps()
    f = V6.F; mm = X.BOX / X.W / k; lm = _st['lm'] * k             # mm: 작은 그림 1 px
    face = cv2.resize(V6._st['face'].astype(np.uint8), Hs.shape[::-1], interpolation=cv2.INTER_NEAREST)
    away = cv2.distanceTransform(1 - face, cv2.DIST_L2, 5) * mm
    inside = cv2.distanceTransform(np.pad(Hs, 1).astype(np.uint8), cv2.DIST_L2, 5)[1:-1, 1:-1] * mm
    ink = cv2.resize(cv2.distanceTransform(1 - _st['ink'], cv2.DIST_L2, 5), Hs.shape[::-1]) * X.BOX / X.W
    room = Hs & (away > V.GAP_BROW) & (inside > HAIR_OFF) & (ink > HAIR_OFF)
    b = lm[V.BROW_UP]; mid = slice(int(b[:, 0].min()), int(b[:, 0].max()))
    if _st['see']:
        room[int(np.median(b[:, 1])):, mid] = False                   # 미간으로는 안 내려감 (눈썹 윗선까지)
    busy = np.full(Hs.shape, 1e6, np.float32); out = []

    def add(p, s):
        nonlocal busy
        c = np.ones(Hs.shape, np.uint8); cv2.polylines(c, [np.rint(p).astype(np.int32)], False, 0, 1)
        busy = np.minimum(busy, cv2.distanceTransform(c, cv2.DIST_L2, 5) * mm)
        q = simplify(_smooth(p / k, 8), .6); out.append((q, V6.width(q, s, lo), 'hair'))

    for q in edges:
        add(q * k, 0.)
    top = lm[10, 1]; y = int(top + ROW * (b[:, 1].min() - top))
    x0, x1 = int(b[:, 0].min()), int(b[:, 0].max())
    row = cv2.GaussianBlur(D, (0, 0), 1)[max(0, y - 6):y + 7].mean(0); taken = []
    for x in x0 + np.argsort(-row[x0:x1]) if _st['see'] else ():                        # 어두운 가닥부터
        s = float(S[y, x]); gap = BANG_GAP[0] + (BANG_GAP[1] - BANG_GAP[0]) * s
        if room[y, x] and all(abs(x - t) * mm > gap for t in taken):
            taken.append(x)
    for x in sorted(taken, key=lambda x: abs(x - (x0 + x1) / 2)):
        s = float(S[y, x]); c = np.array([x, y], float)
        add(np.vstack([follow(c, dirs, room, busy, CROWN_GAP, False)[::-1], follow(c, dirs, room, busy, CROWN_GAP, True)[1:]]), s)
    rest = room & (S < .3) & (busy > .8 * REST_SEP * f * mm)
    for p in hairflow.streamlines(dirs, rest, rank, REST_SEP * f, 3 * f, .15 * f, 40):
        add(p, 0.)
    return out


def hair_strokes(g, hair, fw, Z, sep=.061):
    if 'ink' not in _st or 'H' not in V6._st:
        return _v26_hair_strokes(g, hair, fw, Z, sep)
    mm = X.BOX / X.W
    far = cv2.distanceTransform(1 - _st['ink'], cv2.DIST_L2, 5) * mm
    edges = []
    if not _st['see']:
        _v26_hair_strokes(g, hair, fw, Z, sep)
        e = [(q, np.ones(len(q)), 'hair') for q in V6._st.get('edges', [])]
        edges = [q for q, _, _ in clear(e, far, EDGE_LONG * fw)]
    return clear(long_hair(X.W_MM[0] / mm, edges), far, HAIR_MIN * fw)


def clear(st, far, least):
    out = []
    for q, w, t in st:                                             # ④ 먹선 옆에 붙은 부분을 빼고 가장 긴 토막만
        l = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]; a = np.arange(0, l[-1], 2)
        if len(a) < 4:
            continue
        z = np.column_stack([np.interp(a, l, q[:, 0]), np.interp(a, l, q[:, 1])]); i = np.rint(z).astype(int)
        ok = far[i[:, 1].clip(0, far.shape[0] - 1), i[:, 0].clip(0, far.shape[1] - 1)] > HAIR_OFF
        runs = np.flatnonzero(np.diff(np.r_[False, ok, False])).reshape(-1, 2)
        if not len(runs):
            continue
        u, v = runs[np.diff(runs, axis=1)[:, 0].argmax()]
        if (v - u) * 2 >= least:
            out.append((z[u:v], np.interp(a[u:v], l, w), t))
    return out


X.ink_map, X.ink_strokes, X.hair_strokes = ink_map, ink_strokes, hair_strokes
convert, paint, save = X.convert, X.paint, X.save


if __name__ == '__main__':
    from PIL import Image
    ap = argparse.ArgumentParser(); ap.add_argument('photos', nargs='+', type=Path); ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args(); a.out.mkdir(parents=True)
    h = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()[:16]
    log = [' '.join(['python3'] + sys.argv), 'code ' + ' '.join(f'{Path(M.__file__).name} {h(M.__file__)}' for M in (sys.modules['__main__'], V7, V6, V, X))]
    for i, f in enumerate(a.photos):
        im = np.array(Image.open(f).convert('RGB'))[..., ::-1].copy()
        t = time.perf_counter(); crop, m, st, hair, mm = convert(im); t = time.perf_counter() - t
        d = a.out / f'{i}'; d.mkdir(); save(d, st, crop.shape)
        cv2.imwrite(str(d / 'crop.png'), crop); cv2.imwrite(str(d / 'result.png'), paint(st, crop.shape))
        line = f"{i} {f.name} convert {t:.2f}s strokes {len(st)} 턱 {len(_st.get('jaw', []))} 시스루 {_st.get('see')}"
        print(line); log.append(line)
    (a.out / 'RUN.txt').write_text('\n'.join(log) + '\n')
