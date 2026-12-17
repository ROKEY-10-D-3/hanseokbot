"""v23: v22 + 선화 규격 v1.0 (HANSEOKBOT_Portrait_Line_Art_Spec). 사진에서 찾은 선만 골라 쓴다.

  prepare()  사진 → 후보 중심선 E (v22의 XDoG + 눈·입 촘촘한 XDoG + 넓은 XDoG + 머리 속 어두운 줄 + 바깥 윤곽 색 경계 + 점)와 부위 지도.
             여기서 찾은 것이 전부다. 뒤에서는 선을 늘리지 않는다.
  pick()     부위별 규칙으로 남기거나 지운다 (지우기·자르기·굵기만). 얼굴 특징점은 부위를 나누는 데만 쓴다.
  score()    채점: 출처 위반, 주요 선이 그려졌는지(특징점은 채점에만), 뭉침, 시간, 짧은 획.
v22에서 뺀 것: 틈 잇기(bridge·join), 테두리 한 획(one_outline·add_outline), 아랫입술 보충선, 턱 선 다시 긋기, 흐름대로 만든 머릿결, 덧칠.
실험용: 사이트·로봇에는 연결하지 않았다.   python3 line_select.py 사진... --out 새폴더
"""
import argparse, hashlib, json, sys
from dataclasses import asdict, dataclass, replace
from pathlib import Path
import cv2, numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xdog_portrait as X                                         # noqa: E402
from photoline import _smooth, along, tangent                     # noqa: E402
from vectorize import join_paths, simplify, skeletonize, trace_skeleton   # noqa: E402

blur, disk = X.blur, X.disk
EYE_UP = [[33, 246, 161, 160, 159, 158, 157, 173, 133], [263, 466, 388, 387, 386, 385, 384, 398, 362]]
EYE_LOW = X.LIDS
BROW_LO = [[46, 53, 52, 65, 55], [276, 283, 282, 295, 285]]
BROW_UP = [[70, 63, 105, 66, 107], [300, 293, 334, 296, 336]]
CONTACT = [61, 78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 291]
LIP_TOP = [61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 308, 415, 310, 311, 312, 13, 82, 81, 80, 191, 78]
LIP_LOW = [61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95, 78]
BRIDGE = [168, 6, 197, 195, 5]
TIP = [4, 1, 2, 98, 327, 64, 294, 129, 358, 94, 19, 79, 309, 240, 460]
OUTLINE_BAND, HAIRLINE_BAND = 9, 7
FACE_IN = ('lid', 'crease', 'iris', 'low_lid', 'under_eye', 'brow', 'nose_bridge', 'nose_tip', 'lips', 'lip_top', 'lip_low', 'mole')


@dataclass(frozen=True)
class Opt:
    """조정값. 붓펜에서 실측하지 않은 값은 (가정)."""
    lo: float = .9             # 가장 가는 선 [mm] (실기 기본값 portrait_min_mm)
    mid: float = 1.25          # L2 기본선 = lo × mid (가정)
    strong: float = 1.35       # L3 강조선 = lo × strong (가정)
    margin: float = .2         # 획 사이 여유 [mm]: 번짐 + 로봇 오차 (가정)
    hair_gap: float = 2.6      # 머릿결끼리 최소 간격 [mm] (가정)
    tol: float = .2            # 획이 후보 중심선에서 벗어나도 되는 거리 [mm]
    taper: float = 3.0         # 끝을 가늘게 하는 길이 [mm]
    length: float = 1.45       # 얼굴 안쪽(눈·코·입·눈썹)을 뺀 부위의 최소 길이 배율
    hair_len: float = 1.0      # 머릿결 최소 길이 배율 (length에 곱함)
    hair_curl: float = 1.18    # 머릿결: 경로 길이 / 양 끝 거리가 이보다 크면(꼬불꼬불) 대표 결이 아님
    low_lid: float = .4        # 아래 눈꺼풀: 눈꼬리 쪽 이 비율만 남김
    nose_max: int = 2          # 코끝·콧방울·콧구멍 획 수
    turn: float = .15          # 얼굴이 이만큼 돌았으면(코끝 치우침/얼굴 폭) 콧대를 남김
    brow_max: int = 1          # 눈썹 한쪽 획 수
    crease_deg: float = 30.    # 쌍꺼풀: 눈 축과 이 각도 안
    crease_len: float = .35    # 쌍꺼풀: 눈 폭의 이 비율 이상
    crease: bool = True        # 쌍꺼풀: 사진에 선이 있고 윗눈꺼풀과 안 뭉칠 때만
    mole_max: int = 3          # 점 개수
    nose_side: int = 1         # 콧방울(코끝 가운데에서 벗어난 획) 개수: 양쪽 다 그리면 코가 커 보임
    lip_top_power: float = .8  # 윗입술 산: 후보 응답이 이만큼 뚜렷할 때만
    lip_center: float = .3     # 아랫입술·윗입술 산: 입 가운데에서 입 폭의 이 비율 안
    lip_angle: float = 25.     # 아랫입술·윗입술 산: 입 축과 이 각도 안 (가로 호)
    lip_low_len: float = .25   # 아랫입술 호: 입 폭의 이 비율 이상
    neck_angle: float = 35.    # 목: 가로에서 이 각도보다 선 것만 (목 주름은 가로)
    # 후보 찾기
    fine_thr: float = .42      # 눈·눈썹·입 촘촘한 XDoG
    hair_thr: float = .06      # 머리 속 어두운 줄
    mole_dark: float = .16     # 점: 둘레보다 이만큼 어두움 (0~1 밝기)
    mole_in: float = 14.       # 점: 얼굴 윤곽(특징점 볼록 껍질)에서 이만큼 안쪽만 [얼굴 폭/400]
    brow_thr: float = .35      # 눈썹 덩어리 문턱 (기본 XDoG 응답)
    brow_pad: float = 6.       # 눈썹 자리 넓힘 [얼굴 폭/400]
    brow_close: float = 4.     # 눈썹 덩어리 털 사이 틈 메움 (중심선 찾기용, 그리는 선은 중심선) [얼굴 폭/400]
    brow_trim: float = 5.      # 눈썹 중심선 양 끝 자르기 [얼굴 폭/400]
    mole_hair: float = 20.     # 점: 머리카락에서 이만큼 떨어진 곳만 [얼굴 폭/400]
    mole_eye: float = 42.      # 점: 눈에서 이만큼 떨어진 곳만 (눈꼬리 그늘·속눈썹 오검출) [얼굴 폭/400]


# 부위: (중요도, 최소 길이 [얼굴 폭 대비], 선 등급 1~3)
PART = {'lid': (100, .03, 3), 'lips': (92, .04, 2), 'iris': (85, .015, 2), 'mole': (82, 0, 1), 'outline': (72, .08, 3),
        'face': (70, .07, 2), 'hairline': (68, .06, 2), 'brow': (66, .05, 2), 'nose_tip': (62, .025, 2), 'nose_bridge': (58, .06, 1), 'crease': (50, .06, 1),
        'lip_top': (48, .04, 1), 'lip_low': (46, .09, 1), 'low_lid': (44, .02, 1), 'ear': (30, .07, 1), 'item': (26, .07, 2),
        'neck': (24, .14, 2), 'hair': (20, .16, 2), 'skin': (15, .12, 1), 'cloth': (10, .20, 2), 'under_eye': (0, 9, 1)}


def trace(m):
    """먹 모양 → 1 px 중심선 경로. 맞닿은 것만 잇는다."""
    if not m.any():
        return []
    return [p for p in join_paths(trace_skeleton(skeletonize(m.astype(np.uint8) * 255)), gap_px=1.5) if len(p) > 3]


def spines(m):
    """덩어리마다 중심선(뼈대)에서 가장 긴 경로 하나 (털 결 잔가지 빼기). 뼈대 픽셀의 부분집합."""
    out = []
    sk = skeletonize(m.astype(np.uint8) * 255) > 0
    n, lb = cv2.connectedComponents(sk.astype(np.uint8), connectivity=8)
    nb = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
    for i in range(1, n):
        ys, xs = np.nonzero(lb == i); pts = set(zip(ys.tolist(), xs.tolist()))
        def far(a):
            prev = {a: None}; q = [a]
            for c in q:
                for dy, dx in nb:
                    d = (c[0] + dy, c[1] + dx)
                    if d in pts and d not in prev:
                        prev[d] = c; q.append(d)
            return q[-1], prev
        a, _ = far((ys[0], xs[0])); b, prev = far(a); path = []
        while b is not None:
            path.append(b); b = prev[b]
        out.append(np.array([[x, y] for y, x in path], float))
    return out


def eye_frame(lm, k):
    """눈 k: (바깥 끝, 안쪽 끝, 눈 축 단위벡터, 아래 방향 단위벡터, 눈 높이)"""
    up, low = lm[EYE_UP[k]], lm[EYE_LOW[k]]
    a, b = up[0], up[-1]; ax = (b - a) / np.linalg.norm(b - a)
    dn = np.array([-ax[1], ax[0]]); dn *= np.sign(dn[1]) or 1
    return a, b, ax, dn, float(np.linalg.norm(lm[EYE_UP[k][4]] - lm[EYE_LOW[k][4]]))


def regions(im, conf, hat, lm, fw, person=None):
    """픽셀마다 부위 번호 (분류용). 뒤에 칠한 것이 앞선다."""
    names = list(PART); z = np.full(im.shape[:2], names.index('cloth'), np.uint8); u = fw / 400
    put = lambda m, n: z.__setitem__(np.asarray(m) > 0, names.index(n))
    line = lambda p, r: cv2.polylines(np.zeros(z.shape, np.uint8), [np.rint(p).astype(np.int32)], False, 1, max(1, round(r)))
    poly = lambda p: cv2.fillPoly(np.zeros(z.shape, np.uint8), [np.rint(p).astype(np.int32)], 1)
    hull = lambda ids, r=0: X.area(lm, ids, z.shape, r)
    c = np.stack([blur(a, 3) for a in conf]).argmax(0)
    put(c == 2, 'neck'); put(c == 1, 'hair'); put((c == 5) | (hat > .5), 'item'); put(c == 3, 'skin')
    if person is not None:                                                  # 사람 경계 띠 = 실루엣 (머리·소품·옷의 바깥선)
        put(cv2.morphologyEx(person.astype(np.uint8), cv2.MORPH_GRADIENT, disk(OUTLINE_BAND * u)) & (c != 3), 'outline')
    put(cv2.dilate((c == 1).astype(np.uint8), disk(HAIRLINE_BAND * u)) & cv2.dilate((c == 3).astype(np.uint8), disk(HAIRLINE_BAND * u)), 'hairline')  # 머리↔얼굴 피부
    if lm is None:
        return z
    oval = cv2.fillConvexPoly(np.zeros(z.shape, np.uint8), cv2.convexHull(lm).astype(np.int32), 1)
    put((c == 3) & (cv2.dilate(oval, disk(8 * u)) == 0), 'ear')
    put(((c == 3) | (c == 2)) & (cv2.morphologyEx(oval, cv2.MORPH_GRADIENT, disk(20 * u)) > 0), 'face')
    put(line(lm[BRIDGE], 16 * u), 'nose_bridge'); put(hull(TIP, 7 * u), 'nose_tip')
    for lo_, up_ in zip(BROW_LO, BROW_UP):
        put(hull(lo_ + up_, 9 * u), 'brow')
    put(hull(LIP_TOP, 7 * u), 'lip_top'); put(hull(LIP_LOW, 12 * u), 'lip_low'); put(line(lm[CONTACT], 11 * u), 'lips')
    if opened(lm):        # 벌린 입: 아랫입술 안쪽 경계도 맞닿는 선
        put(line(lm[[61, 95, 88, 178, 87, 14, 317, 402, 318, 324, 291]], 11 * u), 'lips')
    for k in (0, 1):
        a, b, ax, dn, h = eye_frame(lm, k); up, low = lm[EYE_UP[k]], lm[EYE_LOW[k]]
        put(poly(np.vstack([low, (low + dn * 30 * u)[::-1]])), 'under_eye')
        put(poly(np.vstack([up - dn * 3 * u, (up - dn * max(16 * u, 1.3 * h))[::-1]])), 'crease')
        put(line(low, 8 * u), 'low_lid'); put(hull(EYE_UP[k] + EYE_LOW[k], 2 * u), 'iris'); put(line(up, 11 * u), 'lid')
    return z


def candidates(im, conf, hat, fw, Z, o):
    """→ (후보 [{layer, path, power}], 부위 지도, 특징점)."""
    u = fw / 400
    person = X.biggest((blur(1 - conf[0], 3) > .5) | (hat > .5))
    hair = (blur(conf[1], 3) > .5) & (hat < .5)
    lab = cv2.cvtColor(im.astype(np.float32) / 255, cv2.COLOR_BGR2Lab)
    tx, ty = tangent(cv2.resize(lab, None, fx=.625 / Z, fy=.625 / Z, interpolation=cv2.INTER_AREA), 2.6)
    g0 = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    lo, hi = np.percentile(g0[person], (1, 99))
    g = cv2.bilateralFilter(np.clip((g0 - lo) / max(hi - lo, 40), 0, 1).astype(np.float32), 11, .08, 4 * Z)

    def flow(a):
        f = along(cv2.resize(a, tx.shape[::-1], interpolation=cv2.INTER_AREA), tx, ty, 2.6)
        return cv2.resize(f, a.shape[::-1], interpolation=cv2.INTER_CUBIC)
    person = person | X.loops(X.xdog(g, X.SIGMA * u, 100), person, conf, fw)
    inside = cv2.distanceTransform(cv2.morphologyEx(hair.astype(np.uint8), cv2.MORPH_CLOSE, disk(13 * u)), cv2.DIST_L2, 5)
    weak = np.clip((.016 - (blur(g, 6 * Z) - blur(g, 2 * Z))) / .016, 0, 1)
    lm = X.locate(im); fine = np.zeros(g.shape, np.uint8); eyes = np.zeros(g.shape, np.uint8)
    if lm is not None:
        for ids in [X.MOUTH, *(a + b for a, b in zip(BROW_LO, BROW_UP)), *(a + b for a, b in zip(EYE_UP, EYE_LOW))]:
            fine |= X.area(lm, ids, g.shape, 12 * u)
        for a, b in zip(EYE_UP, EYE_LOW):
            eyes |= X.area(lm, a + b, g.shape, 0)
    layers = {}
    raw = X.xdog(g, X.SIGMA * u, 100) * person                              # ① v22 기본 XDoG
    r = .33 * blur(raw > .45, 1.2 * Z) + .67 * blur(flow(raw), .9 * Z)
    base = X.components((r > .40 + .13 * weak) & person, 90 * u * u, 20 * u) & (inside < .012 * fw)
    layers['xdog'] = base & (fine == 0), r
    layers['iris'] = X.components((r > .40) & (eyes > 0), 40 * u * u, 8 * u), r      # 눈동자: 기본 XDoG의 단순한 중심선
    if lm is not None:                                                      # 눈썹: 기본 XDoG 덩어리의 중심선 하나 (촘촘한 XDoG는 위·아래 두 테두리가 됨)
        bw = np.zeros(g.shape, np.uint8)
        for a, b in zip(BROW_LO, BROW_UP):
            bw |= X.area(lm, a + b, g.shape, o.brow_pad * u)
        bm = cv2.morphologyEx(((r > o.brow_thr) & (bw > 0)).astype(np.uint8), cv2.MORPH_CLOSE, disk(o.brow_close * u))
        brow_spines = [p[int(o.brow_trim * u):len(p) - int(o.brow_trim * u)] for p in spines(X.components(bm > 0, 60 * u * u, 25 * u)) if len(p) > 20 * u + 2 * o.brow_trim * u]       # 끝은 덩어리 테두리로 휘므로 조금 잘라냄
    raw = X.xdog(g, .5 * X.SIGMA * u, 160) * (fine > 0)                     # ② 눈·눈썹·입: 촘촘한 XDoG
    r = .5 * blur(raw > .45, .8 * Z) + .5 * blur(flow(raw), .6 * Z)
    layers['fine'] = X.components((r > o.fine_thr) & (fine > 0), 25 * u * u, 10 * u), r
    skin = blur(conf[2] + conf[3], 3) > .5                                  # ③ 턱처럼 완만한 경계: 넓은 XDoG
    r = blur(X.xdog(blur(g, 3 * u), 5 * u, 60, eps=0.), 2 * u)
    free = cv2.distanceTransform((~base).astype(np.uint8), cv2.DIST_L2, 5)
    layers['wide'] = X.components((r > .5) & skin & (free > 4 * u) & (fine == 0) & (cv2.distanceTransform(skin.astype(np.uint8), cv2.DIST_L2, 5) > 6 * u), 0, 75 * u), r
    deep = inside > .03 * fw                                                # ④ 머리 속: 머리 안 밝기를 고르게 한 뒤 둘레보다 어두운 줄
    if deep.sum() > .05 * fw * fw:
        h = hair.astype(np.float32); w = blur(h, 22 * u) + 1e-3; G = g0.astype(np.float32)
        mu = blur(G * h, 22 * u) / w; sd = np.sqrt(np.maximum(blur((G - mu) ** 2 * h, 22 * u) / w, 0))
        n = np.where(hair, (G - mu) / (sd + 2.5), 0).astype(np.float32)
        r = flow(flow(np.maximum(blur(n, 7.5 * u) - blur(n, 3 * u), 0)))
        layers['hair'] = X.components((r > o.hair_thr) & deep, 60 * u * u, .16 * fw), r
    sm = blur(lab, 1.8 * u)                                                 # ⑤ 바깥 윤곽: 사람 경계 둘레에서 색이 실제로 바뀌는 곳
    dx, dy = (np.stack([cv2.Sobel(sm[..., c], cv2.CV_32F, *v) for c in range(3)], -1) for v in ((1, 0), (0, 1)))
    c = np.hypot(dx, dy).argmax(-1)[..., None]
    dx, dy = (np.take_along_axis(v, c, -1)[..., 0] for v in (dx, dy)); r = np.hypot(dx, dy)
    band = cv2.morphologyEx(person.astype(np.uint8), cv2.MORPH_GRADIENT, disk(10 * u)) > 0
    top = np.percentile(r[band], 90) + 1e-6
    can = cv2.Canny(np.int16(dx / top * 1000), np.int16(dy / top * 1000), 120, 350, L2gradient=True) > 0
    layers['border'] = X.components(cv2.dilate((can & band & (free > 4 * u)).astype(np.uint8), disk(1.5 * u)) > 0, 0, 40 * u), np.clip(r / top, 0, 1)
    k = max(1, round(4 * max(g.shape) / X.W)); rim = np.ones(g.shape, bool); rim[k:-k, k:-k] = False
    out = []
    if lm is not None:
        for p in brow_spines:
            q = np.rint(p).astype(int)
            out.append({'layer': 'brow', 'path': p, 'power': float(np.clip(layers['xdog'][1][q[:, 1], q[:, 0]], 0, 1).mean())})
    for name, (m, r) in layers.items():
        for p in trace(m & ~rim):
            q = np.rint(p).astype(int)
            out.append({'layer': name, 'path': p, 'power': float(np.clip(r[q[:, 1], q[:, 0]], 0, 1).mean())})
    if lm is not None:                                                      # ⑥ 점: 얼굴 피부 안 작고 둥근 어두운 곳 (사진 그대로 한 점)
        G = g0.astype(np.float32) / 255
        d = cv2.medianBlur(g0, 2 * round(6 * u) + 1).astype(np.float32) / 255 - G
        oval = cv2.fillConvexPoly(np.zeros(g.shape, np.uint8), cv2.convexHull(lm).astype(np.int32), 1)
        inner = cv2.distanceTransform(oval, cv2.DIST_L2, 5) > o.mole_in * u                  # 귀·머리 경계·이어폰 빼기
        nohair = cv2.dilate((blur(conf[1], 2) > .25).astype(np.uint8), disk(o.mole_hair * u)) == 0      # 앞머리 끝·잔머리 빼기
        sk = (blur(conf[3], 3) > .6) & nohair & inner & (fine == 0) & (cv2.dilate(eyes, disk(o.mole_eye * u)) == 0) & (cv2.dilate(X.area(lm, TIP, g.shape, 10 * u), disk(4 * u)) == 0)
        n, lb, st, cen = cv2.connectedComponentsWithStats(((d > o.mole_dark) & sk).astype(np.uint8))
        for i in range(1, n):
            w_, h_, a_ = st[i, 2], st[i, 3], st[i, 4]
            if 3 * u <= max(w_, h_) <= 14 * u and a_ > .45 * w_ * h_ and max(w_, h_) < 2.2 * min(w_, h_):
                y, x = np.nonzero(lb == i)
                out.append({'layer': 'mole', 'path': np.array([[x.min(), cen[i, 1]], [x.max(), cen[i, 1]]], float), 'power': float(d[y, x].mean()), 'dot': True})
    return out, regions(im, conf, hat, lm, fw, person), lm


def prepare(im, o=Opt(), scope='face', box=96.):
    """사진 → 고르기 전 상태 (후보는 여기서 고정)."""
    im, hat, r, at, _ = X.frame(im, X.REACH[scope])
    k = X.W / max(im.shape[:2])
    im = cv2.resize(im, (round(im.shape[1] * k), round(im.shape[0] * k)), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    fw = r * im.shape[1]; hat = cv2.resize(hat, im.shape[1::-1])
    E, z, lm = candidates(im, X.segment(im), hat, fw, X.W / 960, o)
    return dict(im=im, E=E, parts=z, lm=lm, fw=fw, mm=box / X.W, gray=cv2.GaussianBlur(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), (0, 0), 2))


def split_parts(P, o):
    """후보 경로를 부위가 바뀌는 곳에서 나눈다 (짧은 흔들림은 무시). 아래 눈꺼풀은 눈꼬리 쪽만."""
    E, z, fw, lm = P['E'], P['parts'], P['fw'], P['lm']; names = list(PART); out = []
    center = None if lm is None else lm.mean(0)
    for i, e in enumerate(E):
        if e.get('dot'):
            out.append({'source': i, 'layer': 'mole', 'part': 'mole', 'power': e['power'], 'pix': e['path'], 'dot': True}); continue
        q = np.rint(e['path']).astype(int); t = z[q[:, 1], q[:, 0]]
        if e['layer'] == 'border':
            t = np.where(np.isin(t, [names.index(n) for n in ('lid', 'iris', 'nose_tip')]), t, names.index('outline'))
        cut = [0, *(np.flatnonzero(np.diff(t.astype(int))) + 1), len(t)]
        runs = [[a, b, int(t[a])] for a, b in zip(cut, cut[1:])]
        while len(runs) > 1:                                      # 가장 짧은 토막을 긴 이웃에 붙임
            k = min(range(len(runs)), key=lambda j: runs[j][1] - runs[j][0])
            if runs[k][1] - runs[k][0] > (.03 if names[runs[k][2]] in FACE_IN else .12) * fw:
                break
            j = max((j for j in (k - 1, k + 1) if 0 <= j < len(runs)), key=lambda j: runs[j][1] - runs[j][0])
            runs[j][0], runs[j][1] = min(runs[j][0], runs[k][0]), max(runs[j][1], runs[k][1]); del runs[k]
        for a, b, n in runs:
            s = {'source': i, 'layer': e['layer'], 'part': names[n], 'power': e['power'], 'pix': e['path'][a:b]}
            if center is not None:
                s['side'] = int(s['pix'][:, 0].mean() > center[0])
            if s['part'] == 'low_lid' and lm is not None:          # 눈꼬리 쪽 low_lid 비율만, 나머지는 눈 밑
                ea, eb, ax, _, _ = eye_frame(lm, int(np.linalg.norm(s['pix'].mean(0) - lm[33]) > np.linalg.norm(s['pix'].mean(0) - lm[263])))
                f = (s['pix'] - ea) @ ax / np.linalg.norm(eb - ea)
                keep = f <= o.low_lid
                c2 = [0, *(np.flatnonzero(np.diff(keep.astype(int))) + 1), len(f)]
                for x, y in zip(c2, c2[1:]):
                    out.append({**s, 'part': 'low_lid' if keep[x] else 'under_eye', 'pix': s['pix'][x:y]})
                continue
            if s['part'] == 'crease' and lm is not None:           # 쌍꺼풀: 윗눈꺼풀과 나란하고 눈 폭의 일정 비율 이상일 때만 쌍꺼풀로
                ea, eb, ax, _, _ = eye_frame(lm, s['side'] if s.get('side') is not None else 0)
                v = s['pix'][-1] - s['pix'][0]; L_ = np.linalg.norm(v) + 1e-9
                if abs(v @ ax) / L_ < np.cos(np.radians(o.crease_deg)) or L_ < o.crease_len * np.linalg.norm(eb - ea):
                    s['part'] = 'skin'
            if s['part'] == 'face' and center is not None:        # 턱 그림자 두 줄: 안이 밝고 밖이 어두운 쪽
                s['bonus'] = float(np.clip(shade(s['pix'], P['gray'], center, .03 * fw) * 100, -20, 20))
            if s['part'] == 'nose_tip' and lm is not None:                                  # 코끝 아래 그늘(가운데)을 콧방울보다 먼저
                s['bonus'] = 15. if abs(s['pix'][:, 0].mean() - lm[1, 0]) <= .3 * abs(lm[64, 0] - lm[294, 0]) else 0.
            if s['part'] == 'nose_bridge' and lm is not None:
                q2 = np.rint(s['pix']).astype(int)
                s['bonus'] = float((128 - P['gray'][q2[:, 1], q2[:, 0]].mean()) / 6)
            out.append(s)
    return out


def shade(p, g, c, r):
    p = p[::5].astype(float); n = p - c; n /= np.linalg.norm(n, axis=1)[:, None] + 1e-9
    at = lambda v: g[tuple(np.rint(p + n * v).astype(int).T[::-1].clip(0, np.array(g.shape)[:, None] - 1))].astype(float)
    return float((at(-r) - at(r)).mean() / 255)


def turned(lm):
    """얼굴이 옆으로 돈 정도: 코끝이 두 귀 사이 가운데에서 벗어난 비율."""
    return 0. if lm is None else abs(lm[1, 0] - (lm[234, 0] + lm[454, 0]) / 2) / abs(lm[454, 0] - lm[234, 0])


def width(part, o):
    return o.lo * {1: 1., 2: o.mid, 3: o.strong}[PART[part][2]]


def select(S, P, o):
    """→ (남긴 획, 지운 것). 중요한 선부터 자리를 잡고, 뒤의 선은 먼저 잡은 선과 뭉칠 구간만 지운다. 부위별 개수 제한."""
    shape, fw, mm = P['im'].shape[:2], P['fw'], P['mm']
    keep, drop = [], []
    near = np.full(shape, 1e6, np.float32); near_hair = near.copy()
    cap = {'iris': 1, 'brow': o.brow_max, 'nose_tip': o.nose_max, 'nose_bridge': int(turned(P['lm']) > o.turn),
           'lip_top': 2, 'lip_low': 3 if P['lm'] is not None and opened(P['lm']) else 1, 'low_lid': 1, 'crease': int(o.crease), 'mole': o.mole_max, 'under_eye': 0}
    count = {}
    rank = lambda s: -(PART[s['part']][0] + 25 * min(1, len(s['pix']) / fw) + 15 * s['power'] + s.get('bonus', 0))
    for s in sorted(S, key=rank):
        p = s['pix']; need = PART[s['part']][1] * fw * (1 if s['part'] in FACE_IN else o.length) * (o.hair_len if s['part'] == 'hair' else 1)
        if s['part'] == 'hair' and curl(p) > o.hair_curl:
            drop.append({**s, 'why': '흐름이 꼬불꼬불함'}); continue
        key = (s['part'], s.get('side') if s['part'] in SIDED else 0)
        why = rule(s, P, o) or dup(s, keep, P)
        if why:
            drop.append({**s, 'why': why}); continue
        if s['part'] == 'nose_tip' and abs(s['pix'][:, 0].mean() - P['lm'][1, 0]) > .3 * abs(P['lm'][64, 0] - P['lm'][294, 0]):
            if count.get('nose_side', 0) >= o.nose_side:
                drop.append({**s, 'why': '콧방울은 한쪽만'}); continue
        elif s['part'] == 'nose_tip' and count.get('nose_center', 0) >= 1:
            drop.append({**s, 'why': '코끝 아래는 한 획'}); continue
        if s['part'] in cap and count.get(key, 0) >= cap[s['part']]:
            drop.append({**s, 'why': '부위별 개수 제한' if cap[s['part']] else '규칙상 그리지 않음'}); continue
        if not s.get('dot') and np.linalg.norm(np.diff(p, axis=0), axis=1).sum() < need:
            drop.append({**s, 'why': '짧음'}); continue
        w = width(s['part'], o)
        q = np.rint(p).astype(int); d = near[q[:, 1].clip(0, shape[0] - 1), q[:, 0].clip(0, shape[1] - 1)] * mm
        ok = d > (.1 * w if s['part'] == 'iris' else w / 2 + o.margin)          # 눈동자는 윗눈꺼풀에 닿은 것이 사진 그대로
        if s['part'] == 'hair':
            ok &= near_hair[q[:, 1], q[:, 0]] * mm > o.hair_gap
        if s.get('dot'):
            ok[:] = ok.all()
        cut = [0, *(np.flatnonzero(np.diff(ok.astype(int))) + 1), len(p)]
        reach = int(2 * (w + o.margin) / mm); got = False
        for a, b in zip(cut, cut[1:]):
            t = {**s, 'pix': p[a:b]}
            if not ok[a]:
                drop.append({**t, 'why': '가까운 선과 뭉침'}); continue
            if not s.get('dot') and np.linalg.norm(np.diff(t['pix'], axis=0), axis=1).sum() < need:
                drop.append({**t, 'why': '남은 토막이 짧음'}); continue
            i = next((i for i in range(a - 1, max(-1, a - reach), -1) if d[i] <= 0), a)     # 갈라진 가지: 먼저 잡은 선에 닿는 곳까지 (후보 안)
            j = next((j for j in range(b, min(len(p), b + reach)) if d[j] <= 0), b - 1)
            t['pix'] = p[i:j + 1]; t['w'] = w; keep.append(t); got = True
            c = np.ones(shape, np.uint8); cv2.polylines(c, [np.rint(t['pix']).astype(np.int32)], False, 0, 1)
            D = cv2.distanceTransform(c, cv2.DIST_L2, 5)
            near = np.minimum(near, D - w / 2 / mm)
            if s['part'] == 'hair':
                near_hair = np.minimum(near_hair, D)
        if got:
            count[key] = count.get(key, 0) + 1
            if s['part'] == 'nose_tip' and abs(s['pix'][:, 0].mean() - P['lm'][1, 0]) > .3 * abs(P['lm'][64, 0] - P['lm'][294, 0]):
                count['nose_side'] = count.get('nose_side', 0) + 1
            elif s['part'] == 'nose_tip':
                count['nose_center'] = count.get('nose_center', 0) + 1
    return keep, drop


SIDED = ('lid', 'crease', 'iris', 'low_lid', 'brow')


def angle(p, ax):
    """획 양끝을 이은 방향과 축 ax 사이 각 [도, 0~90]."""
    d = p[-1] - p[0]
    return float(np.degrees(np.arccos(np.clip(abs(d @ ax) / (np.linalg.norm(d) * np.linalg.norm(ax) + 1e-9), 0, 1))))


def dup(s, keep, P):
    """맞닿는 선이 이미 남긴 맞닿는 선과 입 축 방향으로 많이 겹치면 (윗입술 아래 경계가 나란히 한 줄 더) 중복."""
    if s['part'] != 'lips' or P['lm'] is None:
        return None
    ax = P['lm'][291] - P['lm'][61]; ax = ax / np.linalg.norm(ax); a = s['pix'] @ ax
    for k in keep:
        if k['part'] == 'lips':
            b = k['pix'] @ ax; ov = min(a.max(), b.max()) - max(a.min(), b.min())
            if ov > .2 * np.ptp(a):
                return '맞닿는 선 중복'
    return None


def opened(lm):
    return np.linalg.norm(lm[13] - lm[14]) > .15 * np.linalg.norm(lm[61] - lm[291])


def rule(s, P, o):
    """부위별 지우기 규칙 (사진 후보를 지우기만). → 지운 이유 또는 None"""
    lm, part, p = P['lm'], s['part'], s['pix']
    if lm is None:
        return None
    ax = lm[291] - lm[61]; mw = np.linalg.norm(ax); c = (lm[61] + lm[291]) / 2
    if part == 'lips' and angle(p, ax) > 45 and not opened(lm):           # 벌린 입은 입꼬리 옆 세로 경계도 보이는 경계
        return '맞닿는 선이 아님 (세로 조각)'
    if part == 'lip_low' and not opened(lm):                  # 벌린 입은 보이는 경계를 그대로
        if abs((p.mean(0) - c) @ ax / mw) > o.lip_center * mw or angle(p, ax) > o.lip_angle:
            return '아랫입술 가운데 가로 호가 아님'
        dn = np.array([-ax[1], ax[0]]) * np.sign(ax[0] or 1)               # 입 축의 아래쪽
        if (p.mean(0) - (lm[13] + lm[14]) / 2) @ dn / mw < .05:
            return '아랫입술 아래가 아님'
        if np.linalg.norm(np.diff(p, axis=0), axis=1).sum() < o.lip_low_len * mw:
            return '아랫입술 호가 짧음'
    if part == 'lip_top':
        if abs((p.mean(0) - c) @ ax / mw) > (o.lip_center + .05) * mw:
            return '윗입술 산 자리가 아님'
        if s['power'] < o.lip_top_power:
            return '윗입술 산이 뚜렷하지 않음'
    if part == 'neck' and angle(p, np.array([1., 0.])) < o.neck_angle:
        return '목 주름'
    return None


def curl(p):
    """경로 길이 / 양 끝 거리 (곧으면 1). 10 px 간격으로 떨림은 빼고 잼."""
    q = p[::10] if len(p) > 20 else p
    return float(np.linalg.norm(np.diff(q, axis=0), axis=1).sum() / (np.linalg.norm(q[-1] - q[0]) + 1e-6))


def gap_to(q, src):
    t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
    f = np.arange(0, t[-1] + 1, 1.)
    d = np.stack([np.interp(f, t, q[:, i]) for i in (0, 1)], 1)
    return max(np.linalg.norm(d[i:i + 400, None] - src[None], axis=-1).min(1).max() for i in range(0, len(d), 400))


def vector(s, mm, o):
    """후보 픽셀 경로 → (점, 폭 px). 떨림만 줄이고 tol보다 벗어나면 덜 매끈하게. 그래도 벗어나면 None."""
    src = s['pix'].astype(float)
    if s.get('dot'):
        return src, np.full(len(src), s['w'] / mm)
    for k in (10, 7, 4, 2, 1):
        f = _smooth(src, k)
        j = sorted({0, len(f) - 1, *(int(np.linalg.norm(f - a, axis=1).argmin()) for a in simplify(f, .5)), *range(0, len(f), 20)})
        q = f[j]
        if len(q) > 1 and gap_to(q, src) * mm <= o.tol:
            break
    else:
        return None
    t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))] * mm
    w = o.lo + (s['w'] - o.lo) * np.clip(np.minimum(t, t[-1] - t) / min(o.taper, t[-1] / 2 + 1e-6), 0, 1)
    return q, w / mm


def catchlight(st, keep, P, o):
    """안광: 눈 안의 반짝이는 점을 눈동자 획이 덮으면 그 구간만 지운다."""
    lm = P['lm']
    if lm is None:
        return st, keep
    g = P['gray']; mm = P['mm']; out, ok = [], []
    for (q, w, part), s in zip(st, keep):
        if part != 'iris':
            out.append((q, w, part)); ok.append(s); continue
        eye = X.area(lm, EYE_UP[s['side']] + EYE_LOW[s['side']], g.shape, 0) > 0
        if s['side'] is None or not eye.any():
            out.append((q, w, part)); ok.append(s); continue
        hi = eye & (g > max(np.percentile(g[eye], 97), np.percentile(g[eye], 50) + 60))
        far = cv2.distanceTransform((~hi).astype(np.uint8), cv2.DIST_L2, 5)
        bad = far[np.rint(q[:, 1]).astype(int).clip(0, g.shape[0] - 1), np.rint(q[:, 0]).astype(int).clip(0, g.shape[1] - 1)] < w / 2 + 1
        cut = [0, *(np.flatnonzero(np.diff(bad.astype(int))) + 1), len(q)]
        for a, b in zip(cut, cut[1:]):
            if not bad[a] and b - a > 1:
                out.append((q[a:b], w[a:b], part)); ok.append(s)
    return out, ok


def check(st, E, shape, mm, o):
    """후보 중심선 전체(E)와 대조 → 허용 거리 밖에 있는 획 번호."""
    c = np.ones(shape, np.uint8)
    for e in E:
        q = np.rint(e['path']).astype(int); c[q[:, 1].clip(0, shape[0] - 1), q[:, 0].clip(0, shape[1] - 1)] = 0
    far = cv2.distanceTransform(c, cv2.DIST_L2, 5) * mm
    bad = []
    for i, (q, _, _) in enumerate(st):
        t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]; f = np.arange(0, t[-1] + 1)
        x, y = (np.rint(np.interp(f, t, q[:, k])).astype(int) for k in (0, 1))
        if far[y.clip(0, shape[0] - 1), x.clip(0, shape[1] - 1)].max() > o.tol + mm:
            bad.append(i)
    return bad


def pick(P, o=Opt()):
    """→ dict(keep, drop, strokes [(점 px, 폭 px, 부위)] 그리는 순서). 순서는 붓 드는 길이가 짧게 (모양은 안 바꿈)."""
    keep, drop = select(split_parts(P, o), P, o)
    st, good = [], []
    for s in keep:
        v = vector(s, P['mm'], o)
        if v is None:
            drop.append({**s, 'why': '후보에서 벗어남'}); continue
        st.append((*v, s['part'])); good.append(s)
    st, good = catchlight(st, good, P, o)
    bad = set(check(st, P['E'], P['im'].shape[:2], P['mm'], o))
    drop += [{**good[i], 'why': '후보에서 벗어남'} for i in bad]
    st = [s for i, s in enumerate(st) if i not in bad]; good = [s for i, s in enumerate(good) if i not in bad]
    order = X.best_order([(q, w, 'line') for q, w, _ in st], 0, 2.5 / P['mm'], 20 / P['mm']) if st else []   # 'line'만 받음
    ends = {(*np.round(q[0], 3), *np.round(q[-1], 3)): i for i, (q, _, _) in enumerate(st)}
    idx = [ends.get((*np.round(q[0], 3), *np.round(q[-1], 3)), ends.get((*np.round(q[-1], 3), *np.round(q[0], 3)))) for q, _, _ in order]
    st = [(q, w, st[i][2]) for (q, w, _), i in zip(order, idx)]; good = [good[i] for i in idx]
    return dict(keep=good, drop=drop, strokes=st, opt=asdict(o))


# ---------- 채점 (특징점은 여기서만: 주요 선이 그려졌는지 보는 자) ----------
FEATURES = {'윗눈꺼풀': EYE_UP, '입술 맞닿는 선': [CONTACT], '눈썹': [list(range(5))], '턱': [X.JAW]}


def score(st, P, mm=None, margin=.15, pen_s=1.2, speed=16.):
    """→ dict. cov: 주요 선 근처(1.2 mm)에 획이 있는 비율. crowd: 다른 획과 뭉칠 길이 비율. time: 어림 시간 [s]. short: 3 mm 미만 획."""
    mm = mm or P['mm']; lm = P['lm']; shape = P['im'].shape[:2]
    c = np.ones(shape, np.uint8)
    for q, _, _ in st:
        cv2.polylines(c, [np.rint(q).astype(np.int32)], False, 0, 1)
    far = cv2.distanceTransform(c, cv2.DIST_L2, 5) * mm
    cov = {}
    if lm is not None:
        lines = {'윗눈꺼풀': [lm[i] for i in EYE_UP], '입술 맞닿는 선': [lm[CONTACT]], '턱': [lm[X.JAW]],
                 '눈썹': [(lm[a] + lm[b]) / 2 for a, b in zip(BROW_LO, BROW_UP)]}
        for n, ps in lines.items():
            v = []
            for p in ps:
                t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]; f = np.linspace(0, t[-1], 40)
                x, y = (np.rint(np.interp(f, t, p[:, k])).astype(int) for k in (0, 1))
                v.append((far[y.clip(0, shape[0] - 1), x.clip(0, shape[1] - 1)] < 1.2).mean())
            cov[n] = float(np.mean(v))
    L = [np.linalg.norm(np.diff(q, axis=0), axis=1).sum() * mm for q, _, _ in st]
    ink = [np.zeros(shape, np.uint8) for _ in range(1)]
    crowd = 0.
    lab = np.zeros(shape, np.int32)
    for i, (q, w, _) in enumerate(st):
        for a, b, r in zip(q[:-1], q[1:], (w[:-1] + w[1:]) / 2):
            cv2.line(lab, tuple(np.rint(a).astype(int).tolist()), tuple(np.rint(b).astype(int).tolist()), i + 1, max(1, round(r)))
    for i, (q, w, _) in enumerate(st):
        if L[i] < 2.5:
            continue
        other = ((lab > 0) & (lab != i + 1)).astype(np.uint8)
        if not other.any():
            continue
        x0, y0 = np.maximum(0, q.min(0) - 60).astype(int); x1, y1 = (q.max(0) + 60).astype(int)
        D = cv2.distanceTransform(1 - other[y0:y1, x0:x1], cv2.DIST_L2, 5) * mm
        t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))] * mm; f = np.arange(1., t[-1] - 1, .2)
        if not len(f):
            continue
        x, y = (np.interp(f, t, q[:, k]) for k in (0, 1)); ww = np.interp(f, t, w) * mm
        d = D[(np.rint(y).astype(int) - y0).clip(0, y1 - y0 - 1), (np.rint(x).astype(int) - x0).clip(0, x1 - x0 - 1)]
        crowd += .2 * ((d - ww / 2) < margin).sum()       # 같은 획 바깥 가장자리에서 다른 먹까지
    tl = sum(L)
    return dict(cov=cov, cov_mean=float(np.mean(list(cov.values()))) if cov else 0., crowd=crowd / max(tl, 1), n=len(st),
                length=tl, time=len(st) * pen_s + tl / speed, short=sum(l < 3 for l in L))


def total(r):
    """하나로 묶은 점수 (클수록 좋음). 같은 사진끼리만 비교."""
    return 100 * r['cov_mean'] - 150 * r['crowd'] - .12 * r['time'] - 1.5 * r['short']


def v22(im):
    """비교 기준: 현재 사용 중인 v22 (같은 자르기·같은 W)."""
    crop, m, st, hair, mm = X.convert(im, 96., (.9, 2.))
    return crop, st, mm


def overlay(P, R):
    a = np.uint8(P['im'] * .35 + 255 * .65)
    for L, c in ((R['drop'], (60, 70, 190)), (R['keep'], (140, 140, 0))):
        for s in L:
            cv2.polylines(a, [np.rint(s['pix']).astype(np.int32)], False, c, 4, cv2.LINE_AA)
    return a


def save(P, R, out):
    sh = P['im'].shape[:2]
    cv2.imwrite(str(out / '1_crop.png'), P['im'])
    E = np.full(sh, 255, np.uint8)
    for e in P['E']:
        cv2.polylines(E, [np.rint(e['path']).astype(np.int32)], False, 0, 2)
    cv2.imwrite(str(out / '2_candidates.png'), E)
    cv2.imwrite(str(out / '3_parts.png'), cv2.applyColorMap(np.uint8(P['parts'] * 12), cv2.COLORMAP_TURBO))
    cv2.imwrite(str(out / '4_overlay.png'), overlay(P, R)); cv2.imwrite(str(out / '5_result.png'), X.paint(R['strokes'], sh))
    row = lambda s: {'source': s['source'], 'layer': s['layer'], 'part': s['part'], 'importance': PART[s['part']][0], 'power': round(s['power'], 3)}
    js = {'unit': 'mm', 'mm_per_px': P['mm'], 'opt': R['opt'],
          'strokes': [{**row(s), 'why': '보존', 'pts': np.column_stack([q * P['mm'], w * P['mm']]).round(3).tolist(), 'source_px': np.rint(s['pix']).astype(int).tolist()}
                      for s, (q, w, _) in zip(R['keep'], R['strokes'])],
          'dropped': [{**row(s), 'why': s['why'], 'length_px': len(s['pix'])} for s in R['drop']]}
    (out / 'strokes.json').write_text(json.dumps(js, ensure_ascii=False))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('photos', nargs='+', type=Path); ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--opt', default='{}', help='Opt 값 JSON')
    a = ap.parse_args(); a.out.mkdir(parents=True); o = replace(Opt(), **json.loads(a.opt))
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()[:16]
    log = [' '.join(sys.argv), f'line_select {sha(__file__)} xdog {sha(X.__file__)}', json.dumps(asdict(o))]
    for i, f in enumerate(a.photos):
        P = prepare(cv2.imread(str(f)), o); R = pick(P, o); d = a.out / str(i); d.mkdir(); save(P, R, d)
        r = score(R['strokes'], P); b = score(v22(cv2.imread(str(f)))[1], P)
        line = f"{i} {f.name} {sha(f)} v23 {total(r):.1f} (획 {r['n']}, {r['length']:.0f} mm, 뭉침 {r['crowd']:.3f}, 주요 선 {r['cov_mean']:.2f}) / v22 {total(b):.1f} (획 {b['n']}, {b['length']:.0f} mm, 뭉침 {b['crowd']:.3f}, 주요 선 {b['cov_mean']:.2f}) 벗어난 획 {len(check(R['strokes'], P['E'], P['im'].shape[:2], P['mm'], o))}"
        print(line); log.append(line)
    (a.out / 'RUN.txt').write_text('\n'.join(log) + '\n')
