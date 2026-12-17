"""v22.6: v22.5 + 머릿결을 덩어리 단위로. 나머지(얼굴·눈썹·시스루 판정)는 v22.5와 같다.

v22의 머릿결: 머리 전체에 같은 간격으로 흐름선을 깔고, 머리 안쪽 XDoG 먹 조각이 따로 남아 결이 덩어리로 안 읽힘.
v22.6:
  ① 덩어리 나누기: 결 방향으로 흐린 사진에서 '결을 가로지르는 어두운 골'(덩어리 사이 틈)과 비치는 살색을 경계로 머리를 덩어리로 나눈다.
  ② 덩어리 경계 = 사진의 골 가운데 선 (결과 나란한 것만). 머리 안쪽 v22 먹 조각은 빼고, 바깥 실루엣 먹은 그대로.
  ③ 덩어리 안쪽 = 흐름선. 덩어리마다 살색 비중 s(0 꽉 찬 머리 ~ 1 살이 비침)에 따라
       간격 = SEP × (1 + SEP_SKIN·s),  넓이가 간격의 두 배가 안 되면 안쪽 선 없음
  ④ 끝처리도 s에 따라: 꽉 찬 덩어리는 끝을 짧게 다듬고(뭉툭), 살이 비치는 덩어리는 길게 가늘어지며,
       사진에서 골이 흐려지는 곳(가닥이 살 위에서 사라지는 곳)에서 끝낸다.
  손으로: python3 xdog_v22_6.py 사진 ... --out 새폴더       (같은 프로세스에서 v22·v22.5와 함께 쓰지 말 것)
"""
import argparse, hashlib, sys, time
from pathlib import Path
import cv2, numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xdog_v22_5 as V                                            # noqa: E402  (v22 함수를 감싼 상태)
import hairflow                                                    # noqa: E402
from photoline import _smooth, paths                              # noqa: E402
from vectorize import simplify                                    # noqa: E402

X = V.X
F = 220.            # 결 계산 크기: 얼굴 폭 [px]
ALONG = .07         # 결 방향 흐림 길이 [얼굴 폭]
VALLEY = (.006, .03)  # 골 찾기: 가는 / 둘레 크기 [얼굴 폭]
SEED = .045          # 덩어리 씨앗 최소 크기 [얼굴 폭] (제곱 면적)
VALLEY_P = 70       # 머리 안 골 세기 백분위 이상을 골로
INNER = .03         # 머리 바깥에서 이만큼 안쪽의 v22 먹은 뺌 (실루엣은 남김) [얼굴 폭]
SEP = .055          # 덩어리 안쪽 흐름선 기본 간격 [얼굴 폭]
SEP_SKIN = 1.6      # 살이 다 비치면 간격 × (1 + 이 값)
EDGE_GAP = 1.4      # 덩어리 경계선끼리 최소 간격 [mm] × (1 + s)
RIM = .035          # 머리 실루엣에서 이만큼 안쪽의 골만 경계선으로 (실루엣은 v22 먹이 그림) [얼굴 폭]
MIN_LEN = .11       # 경계선 최소 길이 [얼굴 폭]
JOIN = .025          # 골 조각 사이 이만큼 틈은 이어서 한 선으로 [얼굴 폭] (사진의 같은 골)
ALIGN = .8          # 경계선이 결과 나란한 정도 (|cos|)
PER = 4             # 덩어리 하나 안쪽 흐름선 최대 (넓은 덩어리일수록 많이: 넓이 ÷ 간격)
IN_LEN = .22        # 안쪽 흐름선 최소 길이 [얼굴 폭]
N_MAX = 70          # 머릿결 획 최대
W_HAIR = (1.0, 1.45)  # 굵기: 가장 가는 선 × (끝, 가운데)
TAPER = (.12, .55)  # 끝이 가늘어지는 길이 비율 (꽉 찬 머리, 살이 비침)
FADE = .45          # 살이 비치는 끝: 골 세기가 문턱의 이 배 아래로 떨어지면 끝냄

V.strands = lambda *a, **k: []                                    # 앞머리 가닥은 덩어리 방식이 대신 (v22.5 눈썹 한 획은 유지)
_v25_ink_map = X.ink_map
_st = {}


def skin_like(im, conf, lm):
    """살색 비슷한 곳: 얼굴 피부 평균 Lab에서 가까움."""
    lab = cv2.cvtColor(im, cv2.COLOR_BGR2Lab).astype(np.float32)
    ck = np.zeros(im.shape[:2], np.uint8); cv2.fillConvexPoly(ck, np.rint(lm[V.CHEEK]).astype(np.int32), 1)
    ref = np.median(lab[ck > 0], 0); sd = lab[ck > 0].std(0) + [6, 3, 3]
    d = np.sqrt((((lab - ref) / sd) ** 2).sum(-1))
    return np.clip(1.6 - d / 2.5, 0, 1)                           # 0~1


def along(g, ang):
    """결 방향으로 흐림 (각도 칸마다 선 커널)."""
    n = 12; L = max(3, int(ALONG * F) | 1); out = np.zeros_like(g)
    b = np.rint(ang / np.pi * n).astype(int) % n
    for i in range(n):
        if not (b == i).any():
            continue
        t = i * np.pi / n; k = np.zeros((L, L), np.float32); c = L // 2
        cv2.line(k, (int(round(c - c * np.cos(t))), int(round(c - c * np.sin(t)))), (int(round(c + c * np.cos(t))), int(round(c + c * np.sin(t)))), 1, 1)
        r = cv2.filter2D(g, -1, k / k.sum()); out[b == i] = r[b == i]
    return out


def ink_map(im, conf, hat, fw, Z):
    m, person, hair, g = _v25_ink_map(im, conf, hat, fw, Z)
    _st.clear()
    lm = X.locate(im)
    zone = V._st.get('zone') if V._st.get('info', (False,))[0] else None
    H = hair | zone if zone is not None else hair.copy()
    if lm is None or H.sum() < .05 * fw * fw:
        return m, person, hair, g
    _st.update(im=im, H=H, lm=lm, skin=skin_like(im, conf, lm), zone=zone)
    inner = cv2.erode(H.astype(np.uint8), X.disk(INNER * fw)) > 0
    face = np.zeros(m.shape, np.uint8)
    for ids in V.BROWS + X.LIDS:
        face |= X.area(lm, ids, m.shape, 6 * fw / 400)
    _st['face'] = face > 0
    return m & ~(inner & (face == 0)), person, H, g


def clumps():
    """→ 작은 크기에서 (덩어리 번호, 골 세기/문턱, 살색 비중, 방향, rank, 머리, 배율 k)."""
    im, H, skin = _st['im'], _st['H'], _st['skin']
    fw = np.ptp(_st['lm'][:, 0]); k = F / fw
    G = cv2.resize(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), None, fx=k, fy=k, interpolation=cv2.INTER_AREA).astype(np.float32)
    Hs = cv2.resize(H.astype(np.uint8), G.shape[::-1], interpolation=cv2.INTER_NEAREST) > 0
    Ss = cv2.resize(skin, G.shape[::-1], interpolation=cv2.INTER_AREA)
    dirs, rank = hairflow.field(G, Hs, F, prior=.045)
    ang = np.arctan2(dirs[..., 1], dirs[..., 0]) % np.pi
    Ga = along(G, ang)
    D = cv2.GaussianBlur(Ga, (0, 0), VALLEY[1] * F) - cv2.GaussianBlur(Ga, (0, 0), VALLEY[0] * F)
    thr = max(np.percentile(D[Hs], VALLEY_P), 2.)
    # 덩어리 씨앗 = 결 방향으로 이어진 밝은 띠(덩어리 윤기)와 머리 안쪽 어두운 덩어리 가운데, 경계 = 골·살색 → 분수령(watershed)
    seed = ((D < -.5 * thr) & Hs & (Ss < .5)).astype(np.uint8)
    seed = cv2.morphologyEx(seed, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n0, mk = cv2.connectedComponents(seed)
    keep = np.bincount(mk.ravel(), minlength=n0) >= (SEED * F) ** 2; keep[0] = False
    mk = np.where(keep[mk], mk, 0).astype(np.int32)
    mk[~Hs] = n0 + 1                                              # 머리 밖
    top = np.clip((D - D[Hs].min()) / (np.ptp(D[Hs]) + 1e-6) + Ss, 0, 2)
    lab = cv2.watershed(cv2.cvtColor(np.uint8(top / 2 * 255), cv2.COLOR_GRAY2BGR), mk)
    lab[(lab < 0) | (lab == n0 + 1) | ~Hs] = 0
    n = n0 + 1
    s = cv2.GaussianBlur(Ss * Hs, (0, 0), .04 * F) / (cv2.GaussianBlur(Hs.astype(np.float32), (0, 0), .04 * F) + 1e-3)
    return lab, n, D / thr, np.clip(s, 0, 1), dirs, rank, Hs, k


def width(p, s, lo):
    """뿌리 → 끝 굵기. s(살색 비중)가 클수록 끝이 길게 가늘어짐."""
    t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]; t = t / max(t[-1], 1e-6)
    tp = TAPER[0] + (TAPER[1] - TAPER[0]) * s
    head = np.clip(t / .12, 0, 1); tail = np.clip((1 - t) / tp, 0, 1) ** (.6 + .8 * s)
    return lo * (W_HAIR[0] + (W_HAIR[1] - W_HAIR[0]) * (1 - .4 * s) * np.minimum(head, tail))


def trim(p, D, s):
    """끝처리: 살이 비치면 골이 흐려지는 곳에서 끝냄, 꽉 찬 머리는 끝을 조금 다듬음."""
    q = np.rint(p).astype(int); q[:, 0] = q[:, 0].clip(0, D.shape[1] - 1); q[:, 1] = q[:, 1].clip(0, D.shape[0] - 1)
    if s > .35:
        v = cv2.GaussianBlur(D[q[:, 1], q[:, 0]].reshape(-1, 1).astype(np.float32), (1, 0), 3).ravel() if len(q) > 6 else D[q[:, 1], q[:, 0]]
        ok = np.nonzero(v > FADE)[0]
        return p[:ok[-1] + 1] if len(ok) and ok[-1] > .5 * len(p) else p
    return p[:max(4, int(len(p) * (1 - .04)))]


def hair_strokes(g, hair, fw, Z, sep=.061):
    if 'H' not in _st:
        return V.hair_strokes(g, hair, fw, Z, sep)
    lab, n, D, S, dirs, rank, Hs, k = clumps()
    mm = X.BOX / X.W; lo = X.W_MM[0] / mm; f = F
    fs = cv2.resize(_st['face'].astype(np.uint8), Hs.shape[::-1], interpolation=cv2.INTER_NEAREST)
    away = cv2.distanceTransform(1 - fs, cv2.DIST_L2, 5) * mm / k        # 눈썹·눈까지 [mm]
    out, busy = [], np.full(Hs.shape, 1e6, np.float32)

    def take(p, s, kind):
        nonlocal busy
        p = p if p[0, 1] <= p[-1, 1] else p[::-1]
        q = np.rint(p).astype(int); near = np.nonzero(away[q[:, 1], q[:, 0]] < V.GAP_BROW)[0]
        p = trim(p[:near[0]] if len(near) else p, D, s)                  # 눈썹·눈 1 mm 위에서 멈춤
        if len(p) < 4:
            return
        q = simplify(_smooth(p / k, 4 / k * .5), .6)
        out.append((q, width(q, s, lo), 'hair'))
        c = np.ones(Hs.shape, np.uint8); cv2.polylines(c, [np.rint(p).astype(np.int32)], False, 0, 1)
        busy = np.minimum(busy, cv2.distanceTransform(c, cv2.DIST_L2, 5))
        _st.setdefault(kind, []).append(q)

    # ② 덩어리 경계: 골 가운데 선, 결과 나란하고 긴 것부터, 서로 EDGE_GAP·(1+s) 떨어지게
    rim = cv2.distanceTransform(np.pad(Hs, 1).astype(np.uint8), cv2.DIST_L2, 5)[1:-1, 1:-1] > RIM * f
    valley = ((D > 1) & rim).astype(np.uint8)
    cand = []
    for p in paths(valley * 255, JOIN * f):
        L = np.linalg.norm(np.diff(p, axis=0), axis=1).sum()
        if L < MIN_LEN * f:
            continue
        q = np.rint(p).astype(int); v = np.diff(p, axis=0); v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-6
        al = np.abs((v * dirs[q[1:, 1], q[1:, 0]]).sum(1)).mean()
        if al < ALIGN:
            continue
        cand.append((L * D[q[:, 1], q[:, 0]].mean() * al, p, float(S[q[:, 1], q[:, 0]].mean())))
    for _, p, s in sorted(cand, key=lambda c: -c[0]):
        q = np.rint(p).astype(int)
        if busy[q[:, 1], q[:, 0]].min() * mm / k < EDGE_GAP * (1 + s) or len(out) >= N_MAX:
            continue
        take(p.astype(float), s, 'edges')
    # ③ 덩어리 안쪽 흐름선: 살색 비중에 따른 간격
    for i in np.argsort(-np.bincount(lab.ravel(), minlength=n))[:]:
        if i == 0 or len(out) >= N_MAX:
            continue
        cm = lab == i
        if cm.sum() < (.04 * f) ** 2:
            continue
        s = float(S[cm].mean()); sp = SEP * f * (1 + SEP_SKIN * s)
        dt = cv2.distanceTransform(cm.astype(np.uint8), cv2.DIST_L2, 5)
        if dt.max() * 2 < sp:                                    # 좁은 덩어리는 경계선만
            continue
        room = cm & (dt > .45 * sp) & (busy > .6 * sp)
        for p in hairflow.streamlines(dirs, room, rank * cm, sp, 3 * f, IN_LEN * f, min(PER, max(1, int(cm.sum() / (sp * .35 * f))))):
            if len(out) >= N_MAX:
                break
            take(p, s, 'inner')
    _st['n'] = (len(_st.get('edges', [])), len(_st.get('inner', [])))
    return out


X.ink_map, X.hair_strokes = ink_map, hair_strokes
convert, paint, save = X.convert, X.paint, X.save


if __name__ == '__main__':
    from PIL import Image
    ap = argparse.ArgumentParser(); ap.add_argument('photos', nargs='+', type=Path); ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args(); a.out.mkdir(parents=True)
    log = [' '.join(['python3'] + sys.argv), 'code ' + hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16] + ' v22.5 ' + hashlib.sha256(Path(V.__file__).read_bytes()).hexdigest()[:16] + ' xdog ' + hashlib.sha256(Path(X.__file__).read_bytes()).hexdigest()[:16]]
    for i, f in enumerate(a.photos):
        im = np.array(Image.open(f).convert('RGB'))[..., ::-1].copy()
        t = time.perf_counter(); crop, m, st, hair, mm = convert(im); t = time.perf_counter() - t
        d = a.out / f'{i}'; d.mkdir(); save(d, st, crop.shape)
        cv2.imwrite(str(d / 'crop.png'), crop); cv2.imwrite(str(d / 'result.png'), paint(st, crop.shape))
        e, n = _st.get('n', (0, 0))
        line = f"{i} {f.name} convert {t:.2f}s strokes {len(st)} 머릿결 경계 {e} 안쪽 {n}"
        print(line); log.append(line)
    (a.out / 'RUN.txt').write_text('\n'.join(log) + '\n')
