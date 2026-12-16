"""사진 → 붓펜 초상화 획 (U²-Net portrait).

참고
  - U²-Net (Qin 외, Pattern Recognition 2020, github.com/xuebinqin/U-2-Net, Apache-2.0)의 초상화 가중치 u2net_portrait.
    APDrawingGAN(Yi 외, CVPR 2019)의 '사진 - 화가가 그린 펜 초상화' 자료로 학습됨.
  - AiSketcher (Gao 외, IROS 2020, arXiv 2005.05526): 신경망 선화 → 이진화 → 뼈대선 → 붓 로봇. 눈·입은 따로 자세히.
  - Artistic Robotic Arm (Sensors 2023): 붓 누름으로 선 굵기를 바꿔 그림.
  - 검은 면 채우기: 머릿결 방향의 고른 간격 선 (Jobard & Lefer 1997, hairflow.streamlines).

순서: 먹 그림(신경망) → 선의 세기와 흐름 → 또렷한 곳부터 흐름을 따라 긴 획을 하나씩. 어두운 곳은 촘촘히.
검은 덩어리로 바꿔 뼈대를 따면 선이 떨리고 머릿결이 토막 나서 바꿈(12/16). 눈동자만 얼굴 랜드마크로.
이미 그려진 그림(생성 AI의 선화 등)은 art()로 신경망 없이 바로 획으로 바꾼다.
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d

from hairflow import field
from landmarks import PARTS, chain
from parts import EYES, HAIR, irises, open_lids, zoom_eyes, zoom_lids
from photoline import MM, N, OUT
from vectorize import Stroke

MODEL = Path(__file__).parent / "models" / "u2net_portrait.tflite"
W_MIN, W_MAX = 1.0, 4.0           # 붓 굵기 0.5 ~ 2.0 mm (1 = 0.5 mm)
FILL = {1: None, 2: (0.55, 0.75), 3: (0.12, 1.0)}  # 머리 1 테두리만 · 2 결이 보이게 · 3 촘촘히: (획 사이 빈틈, 굵기) [mm]
MAX_STROKES = 260
M = 1024                          # 선을 따는 해상도
PX = M / OUT / MM                 # 종이 1 mm = 몇 px

MIN_LEN = 12.0                    # 로봇 쪽에서 3 mm보다 짧은 획은 버림


_net = None


def shared() -> "Net":
    """모델은 커서(176 MB) 한 번만 연다."""
    global _net
    if _net is None:
        _net = Net()
    return _net


class Net:
    """U²-Net portrait. 입력 512×512."""

    def __init__(self, path: str | Path = MODEL, threads: int = 8):
        vendor = Path(__file__).parent / "vendor"              # get_model.sh가 numpy를 안 건드리고 여기에 받아 둠
        if vendor.exists() and str(vendor) not in sys.path:
            sys.path.append(str(vendor))
        try:
            from ai_edge_litert.interpreter import Interpreter
        except ImportError as e:
            raise RuntimeError("실행기 없음 — bash get_model.sh 를 먼저 실행하세요") from e
        if not Path(path).exists():
            raise FileNotFoundError(f"{path} 없음 — bash get_model.sh 를 먼저 실행하세요")
        self.it = Interpreter(str(path), num_threads=threads)
        self.it.allocate_tensors()
        self.i, self.o = self.it.get_input_details()[0]["index"], self.it.get_output_details()[0]["index"]

    def __call__(self, bgr: np.ndarray) -> np.ndarray:
        """→ 먹 세기 (512, 512), 0 종이 ~ 1 먹."""
        x = cv2.resize(bgr, (512, 512), interpolation=cv2.INTER_AREA if bgr.shape[0] > 512 else cv2.INTER_CUBIC)
        x = x[..., ::-1].astype(np.float32)
        x = (x / max(float(x.max()), 1.0) - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]
        self.it.set_tensor(self.i, x.astype(np.float32).transpose(2, 0, 1)[None])
        self.it.invoke()
        y = self.it.get_tensor(self.o)[0, 0]
        return (y - y.min()) / (np.ptp(y) + 1e-6)


def tone(net, im: np.ndarray) -> np.ndarray:
    """정사각 사진 → 먹 세기 (N, N). 얼굴만 확대해 다시 그리면 잔선이 늘어 오히려 지저분하다 (12/16 사진 4장 비교)."""
    return np.clip(cv2.resize(net(im), (N, N), interpolation=cv2.INTER_CUBIC), 0, 1)


def _along(p: np.ndarray, w: np.ndarray, step: float) -> tuple[np.ndarray, np.ndarray]:
    """경로를 같은 간격(step 이상)으로 다시 찍는다."""
    u = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    t = np.linspace(0, u[-1], max(2, int(u[-1] / step) + 1))
    return np.stack([np.interp(t, u, p[:, k]) for k in (0, 1)], 1), np.interp(t, u, w)


def _spaced(s: Stroke, d: float = 1.06 / MM) -> Stroke:
    """굽은 곳에서 점 사이가 로봇 최소 변(1.05 mm)보다 가까우면 솎는다. 끝점은 지킨다."""
    p, keep = s.pts, [0]
    for i in range(1, len(p)):
        if np.linalg.norm(p[i] - p[keep[-1]]) >= d:
            keep.append(i)
    if keep[-1] != len(p) - 1:
        while len(keep) > 1 and np.linalg.norm(p[-1] - p[keep[-1]]) < d:
            keep.pop()
        keep.append(len(p) - 1)
    return Stroke(p[keep], s.width[keep], s.source)


def _flow(g: np.ndarray, s: float) -> tuple[np.ndarray, np.ndarray]:
    """선이 흐르는 방향 (구조 텐서의 약한 축)."""
    gx, gy = cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)
    a, c, d = (cv2.GaussianBlur(v, (0, 0), s) for v in (gx * gx, gx * gy, gy * gy))
    t = 0.5 * np.arctan2(2 * c, a - d) + np.pi / 2
    return np.cos(t).astype(np.float32), np.sin(t).astype(np.float32)


def _line(g: np.ndarray, tx: np.ndarray, ty: np.ndarray, scales, n: int) -> np.ndarray:
    """둘레보다 어두운 선의 세기. 흐름을 따라 평균해 끊긴 선은 잇고 얼룩은 지움 (Coherent Line Drawing, NPAR 2007)."""
    r = np.zeros_like(g)
    for s in scales:
        r = np.maximum(r, cv2.GaussianBlur(g, (0, 0), 1.6 * s) - cv2.GaussianBlur(g, (0, 0), s))
    yy, xx = np.mgrid[:g.shape[0], :g.shape[1]].astype(np.float32)
    out, total = r.copy(), 1.0
    for sgn in (1, -1):
        x, y, px, py = xx, yy, tx * sgn, ty * sgn
        for i in range(1, n + 1):
            x, y = x + px, y + py
            nx, ny = cv2.remap(tx, x, y, cv2.INTER_LINEAR), cv2.remap(ty, x, y, cv2.INTER_LINEAR)
            f = np.where(nx * px + ny * py < 0, -1, 1).astype(np.float32)
            px, py = nx * f, ny * f
            k = float(np.exp(-0.5 * (2 * i / n) ** 2))
            out += k * cv2.remap(r, x, y, cv2.INTER_LINEAR)
            total += k
    return out / total


def strokes(p: np.ndarray, gray: np.ndarray, mask: np.ndarray | None = None, avoid: np.ndarray | None = None,
            face: np.ndarray | None = None, fill: int = 2, hair: np.ndarray | None = None,
            iris: list[Stroke] = (), eyes: np.ndarray | None = None) -> list[Stroke]:
    """먹 세기 → 획(크롭 384 좌표). 가장 또렷한 곳에서 시작해 흐름을 따라 양쪽으로 끝까지 긋고, 그은 선 옆은 비운다.
    비우는 폭이 명암: 어두우면 촘촘히, 밝으면 성글게 (evenly-spaced streamlines, Jobard & Lefer 1997).
    gray: 크롭 흑백(머릿결 방향), mask: 그릴 대상, avoid: 사진 끝, face: (x, y, 반지름), eyes: 눈 영역(더 잘게),
    hair: 머리·장식. 주면 그 밖의 검은 면(옷)은 속을 비운다. iris: 눈동자 획."""
    up = lambda a: cv2.resize(a.astype(np.uint8), (M, M), interpolation=cv2.INTER_NEAREST)
    ell = lambda mm: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(mm * PX) | 1,) * 2)
    g = 255 * (1 - cv2.resize(p.astype(np.float32), (M, M), interpolation=cv2.INTER_CUBIC).clip(0, 1))
    near, eye = np.zeros((M, M), bool), np.zeros((M, M), bool)
    if face is not None:
        yy, xx = np.mgrid[:M, :M] * OUT / M
        near = np.hypot((xx - face[0]) / (0.74 * face[2]), (yy - face[1]) / (0.92 * face[2])) < 1
    if eyes is not None:
        eye = up(eyes) > 0
    tx, ty = _flow(g, 4.5)
    r = _line(g, tx, ty, (1.5, 2.5, 4.0), 16)
    for at, s, scales, n, k in ((near, 2.2, (1.5, 2.5, 4.0), 5, 1.0), (eye, 1.3, (1.0, 1.6, 2.5), 3, 1.25)):
        if at.any():
            fx, fy = _flow(g, s)
            v = k * _line(g, fx, fy, scales, n)
            tx[at], ty[at], r[at] = fx[at], fy[at], v[at]
    tone = 1 - cv2.GaussianBlur(g, (0, 0), 2.5) / 255
    wide = 1 - cv2.GaussianBlur(g, (0, 0), 9) / 255
    r += 60 * np.clip(tone - 0.62, 0, None)                    # 선보다 넓은 검은 곳(눈썹 등)도 선으로 메움

    # 넓은 검은 면: 머리는 사진의 머릿결대로, 옷은 속을 비움
    solid = cv2.morphologyEx((g < 128).astype(np.uint8), cv2.MORPH_CLOSE, ell(1.2))
    solid = cv2.morphologyEx(solid, cv2.MORPH_OPEN, ell(2.6))
    tuft = up(hair) > 0 if hair is not None else np.ones((M, M), bool)
    inner = cv2.distanceTransform(solid, cv2.DIST_L2, 5) / PX   # 면 둘레에서 안쪽으로 [mm]
    mane = (inner > 0.7) & tuft
    r[(inner > 0.7) & ~tuft] = 0
    if mane.any():
        ref = float(2 * face[2]) if face is not None else 0.45 * OUT
        area = cv2.resize((solid > 0).astype(np.uint8), (OUT, OUT), interpolation=cv2.INTER_NEAREST) > 0
        dirs, _ = field(gray, area, ref)
        a = np.arctan2(dirs[..., 1], dirs[..., 0])
        c, d = (cv2.resize(f(2 * a).astype(np.float32), (M, M), interpolation=cv2.INTER_LINEAR) for f in (np.cos, np.sin))
        a = 0.5 * np.arctan2(d, c)
        hx, hy = np.cos(a).astype(np.float32), np.sin(a).astype(np.float32)
        photo = cv2.resize(gray, (M, M), interpolation=cv2.INTER_CUBIC).astype(np.float32)
        photo = _line(photo, hx, hy, (2.5, 4.0, 6.0), 24)
        v = photo / (np.percentile(photo[mane], 95) + 1e-3)
        tx[mane], ty[mane] = hx[mane], hy[mane]
        r[mane] = 0 if FILL[fill] is None else (10 + 14 * v[mane])
    if mask is not None:
        r[cv2.dilate(up(mask), ell(1.2)) == 0] = 0
    if avoid is not None:
        r[cv2.dilate(up(avoid), ell(3.0)) > 0] = 0
    e = int(PX)
    r[:e] = r[-e:] = r[:, :e] = r[:, -e:] = 0

    taken = np.zeros((M, M), np.uint8)                         # 이미 그은 선과 그 옆
    for s in iris:
        cv2.fillConvexPoly(taken, cv2.convexHull(np.round(s.pts * M / OUT).astype(np.int32)), 1)
    taken = cv2.dilate(taken, np.ones((5, 5), np.uint8))

    def walk(x, y, sgn):
        out, weak = [], 0
        px, py = sgn * tx[int(y + 0.5), int(x + 0.5)], sgn * ty[int(y + 0.5), int(x + 0.5)]
        while len(out) < 1200:
            x, y = x + 1.5 * px, y + 1.5 * py
            if not (3 < x < M - 4 and 3 < y < M - 4):
                break
            i, j = int(y + 0.5), int(x + 0.5)
            nx, ny = tx[i, j], ty[i, j]
            if nx * px + ny * py < 0:
                nx, ny = -nx, -ny
            if nx * px + ny * py < (0.5 if near[i, j] else 0.8):
                break                                          # 흐름이 꺾이면 획을 끝냄
            px, py = 0.5 * (px + nx), 0.5 * (py + ny)
            q = np.hypot(px, py)
            px, py = px / q, py / q
            side = [float(r[int(y + px * o + 0.5), int(x - py * o + 0.5)]) for o in (-1, 0, 1)]
            o = 0.6 * (side[2] - side[0]) / (sum(side) + 1e-3)  # 선 한가운데로 조금씩 당김
            x, y = x - py * o, y + px * o
            if taken[int(y + 0.5), int(x + 0.5)]:
                break
            weak = weak + 1 if max(side) < 3 else 0
            out.append((x, y))
            if 1.5 * weak > (1 if near[i, j] else 3) * PX:     # 선이 잠깐 흐려져도 이어 감
                break
        return out[:len(out) - weak] if weak else out

    got = []
    rank = r * np.where(near, 1.6, 1.0) * np.where(mane, 0.6, 1.0)     # 얼굴 → 윤곽 → 머릿결 순
    rank[(rank < 9) & ~mane] = 0                               # 흐린 얼룩은 씨앗으로 안 씀 (머리 속은 약해도 채움)
    order = np.argsort(-rank, axis=None)[:400000]
    for y, x in zip(*np.unravel_index(order, r.shape)):
        if rank[y, x] < 5 or len(got) >= MAX_STROKES:
            break
        if taken[y, x]:
            continue
        f = np.array(walk(float(x), float(y), -1)[::-1] + [(float(x), float(y))] + walk(float(x), float(y), 1))
        n = np.linalg.norm(np.diff(f, axis=0), axis=1).sum() / PX if len(f) > 1 else 0
        if n < (1.5 if eye[y, x] else 2.2 if near[y, x] else 6):
            cv2.circle(taken, (int(x), int(y)), 2, 1, -1)
            continue
        i = f.astype(int).clip(0, M - 1)
        i = i[:, 1], i[:, 0]
        if near[y, x]:
            w, sm = 0.34 + 0.009 * np.clip(r[i], 0, 40) + 0.35 * np.clip(tone[i] - 0.45, 0, 1), 0.35
            gap = np.where(tone[i] > 0.62, 0.1, 0.45)
        elif mane[y, x]:
            w, sm = np.full(len(f), FILL[fill][1]) * (0.8 + 0.4 * np.clip((r[i] - 10) / 14, 0, 1)), 2.0
            gap = np.full(len(f), FILL[fill][0])
        else:
            w, sm = 0.38 + 0.013 * np.clip(r[i], 0, 30) + 0.25 * np.clip(tone[i] - 0.35, 0, 1), 1.6
            gap = np.interp(wide[i], [0.1, 0.35, 0.75], [1.6, 0.9, 0.35])
        u = np.linspace(0, 1, len(f))                          # 붓처럼 양 끝은 가늘게
        w = gaussian_filter1d(w, 0.8 * PX / 1.5, mode="nearest").clip(0.5, 1.5)
        w = 0.5 + (w - 0.5) * np.clip(np.minimum(u, 1 - u) / 0.18, 0, 1) ** 0.7
        q = gaussian_filter1d(f, min(sm * PX / 1.5, len(f) / 6), axis=0, mode="nearest")
        if near[y, x]:
            q[[0, -1]] = f[[0, -1]]
        for (a, b), c in zip(q[::2], (w / 2 + gap)[::2]):
            cv2.circle(taken, (int(a), int(b)), max(2, int(c * PX)), 1, -1)
        got.append(_spaced(Stroke(*_along(q * OUT / M, w / 0.5, 1.15 / MM), "fill" if mane[y, x] else "ink")))
    out = list(iris)
    for s in got:                                              # 눈·코의 짧은 선은 같은 길을 왕복해서 살림 (3 mm 미만은 버려짐)
        a, w = s.pts, s.width
        if len(a) == 2 and 0 < s.length() < 1.1 / MM:          # 로봇 최소 변보다 짧으면 그만큼 늘림
            c, d = a.mean(0), (a[1] - a[0]) / s.length() * 0.55 / MM
            a = np.array([c - d, c + d])
            s = Stroke(a, w, s.source)
        while 0 < s.length() < MIN_LEN:
            a, w = a[::-1], w[::-1]
            s = Stroke(np.vstack([s.pts, a[1:]]), np.r_[s.width, w[1:]], s.source)
        if s.length() >= MIN_LEN:
            out.append(s)
    return out


def preview(st: list[Stroke], px: int = 768) -> np.ndarray:
    """종이에 나올 모습: 점 사이를 로봇처럼 매끄럽게(스플라인) 잇고 굵기는 종이 비율 그대로."""
    z = 3
    k = px * z / OUT
    im = np.full((px * z, px * z), 255, np.uint8)
    for s in st:
        p, w = s.pts, s.width
        ok = np.r_[True, np.linalg.norm(np.diff(p, axis=0), axis=1) > 1e-3]
        p, w = p[ok], w[ok]
        if len(p) > 2:
            a, b = np.vstack([2 * p[0] - p[1], p[:-1]]), np.vstack([p[1:], 2 * p[-1] - p[-2]])
            t = np.linspace(0, 1, 8, endpoint=False)[:, None]
            f = [0.5 * (2 * p1 + (p2 - p0) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t ** 2 + (3 * p1 - p0 - 3 * p2 + p3) * t ** 3)
                 for p0, p1, p2, p3 in zip(a[:-1], p[:-1], p[1:], b[1:])]
            w = np.r_[np.concatenate([np.linspace(u, v, 8, endpoint=False) for u, v in zip(w[:-1], w[1:])]), w[-1]]
            p = np.vstack(f + [p[-1:]])
        p, w = _along(p * k, w, 2.0)
        for (x, y), d in zip(p, w):
            cv2.circle(im, (int(round(x * 16)), int(round(y * 16))), int(d * k * 16), 0, -1, cv2.LINE_AA, 4)
    return cv2.cvtColor(cv2.resize(im, (px, px), interpolation=cv2.INTER_AREA), cv2.COLOR_GRAY2BGR)


def _eyes(lm: np.ndarray, size: int) -> np.ndarray:
    z = np.zeros((size, size), np.uint8)
    for e in EYES:
        cv2.fillConvexPoly(z, cv2.convexHull(np.round(lm[e[0] + e[1]]).astype(np.int32)), 1)
    return cv2.dilate(z, np.ones((13, 13), np.uint8)) > 0


def _face(lm: np.ndarray) -> np.ndarray:
    o = lm[max(chain(PARTS["face_oval"]), key=len)]
    c = (o.min(0) + o.max(0)) / 2
    return np.array([c[0], c[1], np.ptp(o, 0).max() / 2])


def _iris(lm: np.ndarray) -> list[Stroke]:
    out = irises(open_lids(lm))
    for s in out:
        s.width = np.maximum(s.width, 1.6)                     # 작은 눈동자가 빈 고리로 보이지 않게
    return out


def art(im: np.ndarray, lm: np.ndarray | None = None) -> list[Stroke]:
    """흰 바탕에 이미 그려진 정사각 그림 → 획. lm: 얼굴 랜드마크(384 좌표, 있으면 눈·코·입을 더 자세히)."""
    g = cv2.cvtColor(cv2.resize(im, (M, M), interpolation=cv2.INTER_AREA if im.shape[0] > M else cv2.INTER_CUBIC), cv2.COLOR_BGR2GRAY)
    small = cv2.resize(g, (OUT, OUT), interpolation=cv2.INTER_AREA)
    if lm is None:
        return strokes(1 - g / 255.0, small)
    return strokes(1 - g / 255.0, small, face=_face(lm), iris=_iris(lm), eyes=_eyes(lm, OUT))


def scene(net, im: np.ndarray, fill: int = 2) -> list[Stroke]:
    """얼굴 없는 정사각 사진 → 획. 학습 자료가 인물이라 풍경·물건은 참고용."""
    g = cv2.cvtColor(cv2.resize(im, (OUT, OUT), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    return strokes(tone(net, im), g, fill=fill)


def draw(net, r: dict, fill: int = 2, eye: int = 3) -> list[Stroke]:
    """pipeline.process(full=True) 결과 → 붓펜 초상화 획. 배경과 뒷사람은 뺀다."""
    lm, n = r["lm"], r["crop"].shape[0]
    o, face = lm[max(chain(PARTS["face_oval"]), key=len)], _face(lm)
    k = r["hi"].shape[0] // n
    hi = zoom_eyes(r["hi"], lm * k + (k - 1) / 2, eye)
    edge = cv2.resize(r["edge"].astype(np.uint8), hi.shape[1::-1], interpolation=cv2.INTER_NEAREST) > 0
    hi = np.where(edge[..., None], np.uint8(225), hi)          # 사진 밖 검은 여백이 먹으로 나오지 않게
    mask = r["person"] if r.get("hat") is None else r["person"] | r["hat"]
    hair = None
    if r.get("parts") is not None:
        hair = r["parts"].argmax(0) == HAIR
        cnt, lb = cv2.connectedComponents(hair.astype(np.uint8))
        zone = np.zeros((n, n), np.uint8)
        cv2.fillPoly(zone, [o.round().astype(np.int32)], 1)
        zone = cv2.dilate(zone, np.ones((int(0.25 * face[2]) | 1,) * 2, np.uint8)) > 0
        other = np.zeros((n, n), bool)
        for i in range(1, cnt):
            if not (zone & (lb == i)).sum() > 0.1 * (lb == i).sum():
                other |= lb == i                               # 얼굴에서 떨어진 머리 = 뒷사람
        hair &= ~other
        mask = mask & ~(cv2.dilate(other.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0)
        if r.get("hat") is not None:
            hair |= r["hat"]
    lids = zoom_lids(lm, eye)
    return strokes(tone(net, hi), cv2.cvtColor(r["crop"], cv2.COLOR_BGR2GRAY), mask, r["edge"], face, fill, hair,
                   _iris(lids), _eyes(lids, n))
