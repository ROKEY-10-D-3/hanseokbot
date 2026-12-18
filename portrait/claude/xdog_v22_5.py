"""v22.5: v22 + 시스루 뱅(이마가 비치는 가는 앞머리) 개선. 나머지는 v22와 같다.

v22 문제(12/17, 앞머리 있는 사진): 앞머리 가닥 가장자리마다 먹 선이 잡혀 굵은 세로선이 빽빽하게 뭉치고, 앞머리 사이로 보이는 눈썹이 사라짐.
v22.5: 이마 위 피부에 가는 어두운 세로 줄이 많으면(시스루 뱅) 그 자리의 v22 먹·머릿결을 빼고
  ① 사진에서 찾은 가닥 중 대표 몇 개만 간격을 두고, 뿌리는 조금 굵게·끝은 가늘게
  ② 앞머리 사이로 보이는 눈썹: 사진의 눈썹 덩어리 가운데 선 한 획 (가닥은 눈썹 위에서 멈춤)
시스루 뱅이 아니면 v22와 똑같다.   손으로: python3 xdog_v22_5.py 사진 ... --out 새폴더
xdog_portrait.py는 고치지 않고 함수만 감싼다 (같은 프로세스에서 v22와 함께 쓰지 말 것).
"""
import argparse, hashlib, sys, time
from pathlib import Path
import cv2, numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xdog_portrait as X                                         # noqa: E402
from photoline import _smooth, paths                              # noqa: E402

BROW_UP = [70, 63, 105, 66, 107, 336, 296, 334, 293, 300]
BROW_LO = [46, 53, 52, 65, 55, 285, 295, 282, 283, 276]
BROWS = [[46, 53, 52, 65, 55, 70, 63, 105, 66, 107], [276, 283, 282, 295, 285, 300, 293, 334, 296, 336]]
EYE_UP = [[33, 246, 161, 160, 159, 158, 157, 173, 133], [263, 466, 388, 387, 386, 385, 384, 398, 362]]
CHEEK = [50, 101, 118, 117, 123, 187, 205]

SEE_DARK = .05      # 이마 피부 중 가는 어두운 줄 비율이 이보다 크고 (10장 실측: 시스루 0.150, 나머지 ≤ 0.015)
SEE_VERT = 2.0      # 세로 방향이 가로보다 이만큼 강하면 시스루 뱅 (시스루 5.0, 나머지 ≤ 2.13: 갈라진 앞머리 사진 1장)
GAP_MM = 2.2        # 가닥 사이 최소 간격 [mm]
MAX_N = 9           # 가닥 수
ROOT, TIP = 1.3, 1.0   # 굵기: 가장 가는 선의 몇 배 (뿌리, 끝)
BROW_W = 1.25       # 눈썹 굵기: 가장 가는 선의 몇 배
GAP_BROW = 1.0      # 가닥 끝과 눈썹 사이 [mm]
TOP = .16           # 다시 그리는 곳 위 끝: 이마 꼭대기에서 얼굴 폭의 이만큼 위 (앞머리 뿌리)
STUB = 45.          # 앞머리 자리 경계에서 잘려 이보다 짧아진 v22 먹 조각은 지움 [얼굴 폭/400]
LID_GAP = 9.        # 윗눈꺼풀·쌍꺼풀 자리 여유 [얼굴 폭/400]

_ink_map, _ink_strokes, _hair_strokes = X.ink_map, X.ink_strokes, X.hair_strokes
_st = {}            # ink_map → ink_strokes·hair_strokes 로 넘기는 것 (한 장 계산 안에서만)


def bang_zone(lm, shape, u, fw):
    """앞머리가 내려오는 곳: 이마 꼭대기 위(앞머리 뿌리)부터 윗눈꺼풀 조금 위까지, 두 눈썹 바깥 끝 사이. 눈·쌍꺼풀 자리는 뺀다."""
    b = lm[BROW_UP]; xs = np.sort(b[:, 0]); top = lm[10, 1] - TOP * fw
    z = np.zeros(shape, np.uint8)
    lid = np.vstack([lm[EYE_UP[0]], lm[EYE_UP[1]]]); lid = lid[np.argsort(lid[:, 0])]
    low = np.vstack([[xs[0], lid[0, 1]], lid, [xs[-1], lid[-1, 1]]]) - [0, LID_GAP * u]       # 윗눈꺼풀보다 LID_GAP 위
    cv2.fillPoly(z, [np.rint(np.vstack([low, [[xs[-1], top], [xs[0], top]]])).astype(np.int32)], 1)
    for e in (EYE_UP[0] + X.LIDS[0], EYE_UP[1] + X.LIDS[1]):
        z[X.area(lm, e, shape, LID_GAP * u) > 0] = 0
    return z > 0


def see_through(g, conf, lm, u):
    """→ (시스루 뱅인가, 가는 어두운 줄 비율, 세로/가로). 눈썹 위~이마 꼭대기의 '머리로 안 잡힌 이마' 안에서 잰다."""
    b = lm[BROW_UP]; xs = np.sort(b[:, 0]); top = lm[10, 1] - 10 * u
    z = np.zeros(g.shape, np.uint8)
    cv2.fillPoly(z, [np.rint(np.vstack([b[np.argsort(b[:, 0])] - [0, 3 * u], [[xs[-1], top], [xs[0], top]]])).astype(np.int32)], 1)
    open_ = (z > 0) & ~(X.blur(conf[1], 2) > .5)
    if open_.sum() < 200:
        return False, 0., 0.
    ck = np.zeros(g.shape, np.uint8); cv2.fillConvexPoly(ck, np.rint(lm[CHEEK]).astype(np.int32), 1)
    skin = float(np.median(g[ck > 0]))
    sm, bg = cv2.GaussianBlur(g, (0, 0), 1.2 * u), cv2.GaussianBlur(g, (0, 0), 6 * u)
    dark = float(((bg - sm > .06 * skin) & open_).sum() / open_.sum())
    vert = float((np.abs(cv2.Sobel(sm, cv2.CV_64F, 1, 0)[open_]).sum() + 1) / (np.abs(cv2.Sobel(sm, cv2.CV_64F, 0, 1)[open_]).sum() + 1))
    return dark > SEE_DARK and vert > SEE_VERT, dark, vert


def strands(g, zone, brow, u, mm):
    """사진의 가는 어두운 줄(가닥) 중심선 → 세로에 가깝고 긴 것부터, 서로 GAP_MM 떨어지게 MAX_N개. 눈썹 위에서 멈춤."""
    sm, bg = cv2.GaussianBlur(g, (0, 0), 1.0 * u), cv2.GaussianBlur(g, (0, 0), 6 * u)
    d = np.clip(bg - sm, 0, None) * zone
    m = (d > np.percentile(d[zone], 80)) & zone & (cv2.distanceTransform((~brow).astype(np.uint8), cv2.DIST_L2, 5) * mm > GAP_BROW)
    m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 1), np.uint8)) > 0
    H = np.ptp(np.nonzero(zone)[0]) + 1
    cand = []
    for p in paths(m.astype(np.uint8) * 255, 2 * u):
        v = p[-1] - p[0]; L = np.linalg.norm(np.diff(p, axis=0), axis=1).sum()
        if L < .22 * H or abs(v[1]) < np.cos(np.radians(35)) * np.linalg.norm(v):
            continue
        q = np.rint(p).astype(int)
        cand.append((L * d[q[:, 1], q[:, 0]].mean(), p if p[0, 1] < p[-1, 1] else p[::-1]))     # 위(뿌리)에서 아래(끝)로
    taken = np.full(g.shape, 1e6, np.float32); out = []
    for _, p in sorted(cand, key=lambda c: -c[0]):
        q = np.rint(p).astype(int)
        if taken[q[:, 1], q[:, 0]].min() * mm < GAP_MM:
            continue
        out.append(_smooth(p.astype(float), 2.5 * u))
        c = np.ones(g.shape, np.uint8); cv2.polylines(c, [q.astype(np.int32)], False, 0, 1)
        taken = np.minimum(taken, cv2.distanceTransform(c, cv2.DIST_L2, 5))
        if len(out) >= MAX_N:
            break
    return out


def brow_lines(g, lm, u):
    """눈썹 덩어리(둘레보다 어두운 곳)의 가운데 선, 눈썹마다 가장 긴 것 하나."""
    sm, bg = cv2.GaussianBlur(g, (0, 0), 1.5 * u), cv2.GaussianBlur(g, (0, 0), 9 * u)
    out = []
    for ids in BROWS:
        a = X.area(lm, ids, g.shape, 4 * u) > 0
        m = (bg - sm > np.percentile((bg - sm)[a], 60)) & a
        m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_CLOSE, X.disk(3 * u))
        ps = paths(m * 255, 2 * u)
        if ps:
            p = max(ps, key=lambda p: np.ptp(p[:, 0]))
            if np.ptp(p[:, 0]) > .5 * np.ptp(lm[ids][:, 0]):
                out.append(_smooth(p.astype(float), 3 * u))
    return out


def ink_map(im, conf, hat, fw, Z):
    m, person, hair, g = _ink_map(im, conf, hat, fw, Z)
    _st.clear()
    lm = X.locate(im)
    if lm is None:
        return m, person, hair, g
    u = fw / 400; G = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.float32)
    ok, dark, vert = see_through(G, conf, lm, u)
    _st['info'] = (ok, dark, vert)
    if not ok:
        return m, person, hair, g
    zone = bang_zone(lm, m.shape, u, fw)
    mm = X.BOX / max(m.shape)
    brow = np.zeros(m.shape, np.uint8)
    for ids in BROWS:
        brow |= X.area(lm, ids, m.shape, 2 * u)
    _st.update(zone=zone, strands=strands(G, zone, brow > 0, u, mm), brows=brow_lines(G, lm, u))
    m = m & ~zone
    edge = cv2.dilate(zone.astype(np.uint8), X.disk(2 * u)) > 0                      # 잘려서 남은 짧은 토막
    n, lb, cs, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))
    stub = np.zeros(n, bool); stub[1:] = np.hypot(cs[1:, 2], cs[1:, 3]) < STUB * u
    hit = np.zeros(n, bool); hit[np.unique(lb[edge & m])] = True
    m[stub[lb] & hit[lb]] = False
    return m, person, hair & ~zone, g


def ink_strokes(m, u, lo, hi):
    st = _ink_strokes(m, u, lo, hi)
    for p in _st.get('strands', []):
        t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
        st.append((p, lo * (TIP + (ROOT - TIP) * (1 - t / t[-1]) ** .7), 'line'))       # 뿌리 굵게 → 끝 가늘게
    for p in _st.get('brows', []):
        t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
        f = np.clip(np.minimum(t, t[-1] - t) / (.25 * t[-1]), 0, 1)
        st.append((p, lo * (1 + (BROW_W - 1) * f), 'line'))
    return st


def hair_strokes(g, hair, fw, Z, sep=.061):
    return _hair_strokes(g, hair, fw, Z, sep)          # 앞머리 자리는 ink_map에서 hair 마스크로 이미 뺌


X.ink_map, X.ink_strokes, X.hair_strokes = ink_map, ink_strokes, hair_strokes
convert, paint, save, same = X.convert, X.paint, X.save, X.same


if __name__ == '__main__':
    from PIL import Image
    ap = argparse.ArgumentParser(); ap.add_argument('photos', nargs='+', type=Path); ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args(); a.out.mkdir(parents=True)
    log = [' '.join(['python3'] + sys.argv), 'code ' + hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16] + ' xdog ' + hashlib.sha256(Path(X.__file__).read_bytes()).hexdigest()[:16]]
    for i, f in enumerate(a.photos):
        im = np.array(Image.open(f).convert('RGB'))[..., ::-1].copy()
        t = time.perf_counter(); crop, m, st, hair, mm = convert(im); t = time.perf_counter() - t
        d = a.out / f'{i}'; d.mkdir(); save(d, st, crop.shape)
        cv2.imwrite(str(d / 'crop.png'), crop); cv2.imwrite(str(d / 'result.png'), paint(st, crop.shape))
        ok, dark, vert = _st.get('info', (False, 0, 0))
        line = f"{i} {f.name} convert {t:.2f}s strokes {len(st)} 시스루 {'예' if ok else '아니오'} (가는 줄 {dark:.3f}, 세로/가로 {vert:.2f})"
        print(line); log.append(line)
    (a.out / 'RUN.txt').write_text('\n'.join(log) + '\n')
