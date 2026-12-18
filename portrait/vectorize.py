"""선 이미지(래스터) → 로봇이 그릴 획(폴리라인 + 굵기) 변환과 통계.

흐름: 이진 선 마스크 → 세선화(skeleton) → 픽셀 그래프 추적 → 끝점 잇기
→ 단순화 → 짧은 획 제거 → 그리는 순서(최근접) → 통계.
좌표 단위는 픽셀. mm 변환은 stats()의 mm_per_px로 한다.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

OFFS = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


@dataclass
class Stroke:
    pts: np.ndarray  # (N, 2) float, x, y
    width: np.ndarray = field(default=None)  # (N,) 선 굵기(px), 없으면 None
    source: str = ""

    def length(self) -> float:
        if len(self.pts) < 2:
            return 0.0
        return float(np.linalg.norm(np.diff(self.pts, axis=0), axis=1).sum())


def skeletonize(mask: np.ndarray) -> np.ndarray:
    """mask: 선=255인 uint8. 반환: 1픽셀 두께 선=255."""
    m = (mask > 0).astype(np.uint8) * 255
    out = np.zeros_like(m)
    n, lb, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    for i in range(1, n):                                       # 덩어리마다 그 둘레만: 굵은 덩어리 하나 때문에 그림 전체를 여러 번 훑지 않게 (결과는 같음)
        x, y, w, h, _ = st[i]
        s = np.s_[max(0, y - 2):y + h + 2, max(0, x - 2):x + w + 2]
        out[s] |= cv2.ximgproc.thinning((lb[s] == i).astype(np.uint8) * 255, thinningType=cv2.ximgproc.THINNING_ZHANGSUEN)
    return out


def trace_skeleton(skel: np.ndarray) -> list[np.ndarray]:
    """세선화 이미지를 노드(끝점·분기점) 사이 경로들로 나눈다. 각 경로는 (N,2) x,y."""
    ys, xs = np.nonzero(skel)
    pts = set(zip(ys.tolist(), xs.tolist()))
    if not pts:
        return []

    def nbrs(p):
        # m-인접: 대각 이웃은 공유 4-이웃이 없을 때만 센다(계단 모양이 분기점으로 잡히지 않게)
        y, x = p
        out = []
        for dy, dx in OFFS:
            q = (y + dy, x + dx)
            if q not in pts:
                continue
            if dy and dx and ((y + dy, x) in pts or (y, x + dx) in pts):
                continue
            out.append(q)
        return out

    deg = {p: len(nbrs(p)) for p in pts}
    used: set[frozenset] = set()
    paths: list[list] = []

    def walk(start, nxt):
        path = [start, nxt]
        used.add(frozenset((start, nxt)))
        prev, cur = start, nxt
        while deg[cur] == 2:
            cand = [r for r in nbrs(cur) if r != prev and frozenset((cur, r)) not in used]
            if not cand:
                break
            r = cand[0]
            used.add(frozenset((cur, r)))
            path.append(r)
            prev, cur = cur, r
        return path

    for p in [q for q in pts if deg[q] != 2]:
        for q in nbrs(p):
            if frozenset((p, q)) not in used:
                paths.append(walk(p, q))
    # 남은 것은 노드 없는 닫힌 고리
    for p in pts:
        for q in nbrs(p):
            if frozenset((p, q)) not in used:
                paths.append(walk(p, q))
    # 고립된 한 점은 버린다
    return [np.array([(x, y) for y, x in path], dtype=float) for path in paths if len(path) >= 2]


def _dir(pts: np.ndarray, at_end: bool, k: int = 5) -> np.ndarray:
    """끝점에서 바깥쪽을 향하는 단위 방향."""
    if at_end:
        a, b = pts[max(0, len(pts) - 1 - k)], pts[-1]
    else:
        a, b = pts[min(len(pts) - 1, k)], pts[0]
    v = b - a
    n = np.linalg.norm(v)
    return v / n if n > 0 else v


def join_paths(paths: list[np.ndarray], gap_px: float = 3.0, max_turn_deg: float = 50.0) -> list[np.ndarray]:
    """끝점이 가깝고 방향이 이어지는 경로끼리 합친다(분기점에서 끊긴 획 복원).
    점수 = 거리 + 꺾임으로 가장 자연스러운 쌍부터 합친다."""
    n = len(paths)
    if n < 2:
        return [p.copy() for p in paths]
    cos_lim = np.cos(np.radians(max_turn_deg))
    # 끝점 격자로 가까운 쌍만 후보로 (실시간용: O(n))
    eps = [(i, e) for i in range(n) for e in (False, True)]
    pos = {(i, e): (paths[i][-1] if e else paths[i][0]) for i, e in eps}
    dirs = {(i, e): _dir(paths[i], e) for i, e in eps}
    cell = max(gap_px, 1.0)
    grid: dict[tuple, list] = {}
    for k in eps:
        g = (int(pos[k][0] // cell), int(pos[k][1] // cell))
        grid.setdefault(g, []).append(k)
    cand = []
    for a in eps:
        gx, gy = int(pos[a][0] // cell), int(pos[a][1] // cell)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for b in grid.get((gx + dx, gy + dy), ()):
                    if b[0] <= a[0]:
                        continue
                    d = float(np.linalg.norm(pos[a] - pos[b]))
                    if d > gap_px:
                        continue
                    c = float(np.dot(dirs[a], -dirs[b]))  # 이어지면 서로 반대를 향함 → c≈1
                    if c >= cos_lim:
                        cand.append((d + (1 - c) * 10, a, b))
    cand.sort(key=lambda t: t[0])
    # 점수 순으로 끝점마다 한 번만 잇는다. 고리가 생기는 연결은 건너뛴다.
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    link: dict[tuple, tuple] = {}
    for _, a, b in cand:
        if a in link or b in link or find(a[0]) == find(b[0]):
            continue
        link[a], link[b] = b, a
        parent[find(a[0])] = find(b[0])
    # 사슬 조립
    out, seen = [], set()
    for i in range(n):
        if i in seen:
            continue
        # 사슬의 한쪽 끝으로 이동
        cur, e = i, False  # e: 들어갈 때 사용할 끝 (False=시작)
        while (cur, e) in link:
            j, ej = link[(cur, e)]
            if j in seen or j == i:
                break
            cur, e = j, not ej
        # 이제 (cur, e)는 연결 없는 끝 → 거기서 출발
        parts = []
        while True:
            seen.add(cur)
            p = paths[cur] if not e else paths[cur][::-1]
            if parts and np.allclose(parts[-1][-1], p[0]):
                p = p[1:]
            parts.append(p)
            nxt = link.get((cur, not e))
            if nxt is None or nxt[0] in seen:
                break
            cur, e = nxt
        out.append(np.vstack(parts))
    return out


def simplify(pts: np.ndarray, eps_px: float = 1.0) -> np.ndarray:
    if len(pts) < 3:
        return pts
    closed = np.linalg.norm(pts[0] - pts[-1]) < 1.5
    out = cv2.approxPolyDP(pts.astype(np.float32).reshape(-1, 1, 2), eps_px, False).reshape(-1, 2)
    if closed and len(out) > 2 and not np.allclose(out[0], out[-1]):
        out = np.vstack([out, out[:1]])
    return out.astype(float)


def sample_width(strokes: list[Stroke], mask: np.ndarray, max_w: float = 4.0) -> None:
    """원래 선 마스크의 거리변환으로 각 점의 선 굵기(px)를 채운다."""
    dist = cv2.distanceTransform((mask > 0).astype(np.uint8), cv2.DIST_L2, 3)
    h, w = dist.shape
    for s in strokes:
        xi = np.clip(np.round(s.pts[:, 0]).astype(int), 0, w - 1)
        yi = np.clip(np.round(s.pts[:, 1]).astype(int), 0, h - 1)
        wv = np.clip(2.0 * dist[yi, xi] - 1.0, 1.0, max_w)
        if len(wv) >= 3:  # 굵기 튐 완화(이웃 평균)
            wv = np.convolve(np.pad(wv, 1, mode="edge"), np.ones(3) / 3, mode="valid")
        s.width = wv


def order_strokes(strokes: list[Stroke], start=(0.0, 0.0)) -> list[Stroke]:
    """펜 들고 이동하는 거리를 줄이는 최근접 순서. 필요하면 획을 뒤집는다."""
    left = list(strokes)
    cur = np.array(start, dtype=float)
    out = []
    while left:
        best_i, best_rev, best_d = 0, False, np.inf
        for i, s in enumerate(left):
            for rev, p in ((False, s.pts[0]), (True, s.pts[-1])):
                d = np.linalg.norm(p - cur)
                if d < best_d:
                    best_i, best_rev, best_d = i, rev, d
        s = left.pop(best_i)
        if best_rev:
            s = Stroke(s.pts[::-1].copy(), None if s.width is None else s.width[::-1].copy(), s.source)
        out.append(s)
        cur = s.pts[-1]
    return out


def mask_to_strokes(mask: np.ndarray, min_len_px: float = 12.0, gap_px: float = 3.0,
                    eps_px: float = 1.0, source: str = "") -> list[Stroke]:
    skel = skeletonize(mask)
    paths = join_paths(trace_skeleton(skel), gap_px=gap_px)
    strokes = [Stroke(simplify(p, eps_px), source=source) for p in paths]
    strokes = [s for s in strokes if s.length() >= min_len_px]
    sample_width(strokes, mask)
    return order_strokes(strokes)


@dataclass
class RobotModel:
    """제작 시간 추정용. draw_mm_s는 README 채택 속도(6 mm/s).
    travel_mm_s·pen_updown_s는 실측 전 추정값 — 실기에서 확인 필요."""
    mm_per_px: float
    draw_mm_s: float = 6.0
    travel_mm_s: float = 50.0
    pen_updown_s: float = 3.0


def stats(strokes: list[Stroke], robot: RobotModel, start=(0.0, 0.0)) -> dict:
    draw = sum(s.length() for s in strokes) * robot.mm_per_px
    travel = 0.0
    cur = np.array(start, dtype=float)
    for s in strokes:
        travel += np.linalg.norm(s.pts[0] - cur)
        cur = s.pts[-1]
    travel *= robot.mm_per_px
    n = len(strokes)
    t = draw / robot.draw_mm_s + travel / robot.travel_mm_s + n * robot.pen_updown_s
    short = sum(1 for s in strokes if s.length() * robot.mm_per_px < 5.0)
    return {
        "strokes": n,
        "short_lt5mm": short,
        "draw_mm": round(float(draw), 1),
        "travel_mm": round(float(travel), 1),
        "est_time_s": round(float(t), 1),
    }


def render(strokes: list[Stroke], shape, scale: float = 1.0, color=(0, 0, 0), paper: bool = False) -> np.ndarray:
    """획 미리보기(흰 바탕). paper=True면 종이에서의 굵기(굵기 1 = 0.5 mm = 2 px), 아니면 그 절반으로 가늘게."""
    h, w = shape[:2]
    img = np.full((int(h * scale), int(w * scale), 3), 255, np.uint8)
    for s in strokes:
        p = s.pts * scale
        for k in range(len(p) - 1):
            wk = 1.0 if s.width is None else float(s.width[min(k, len(s.width) - 1)])
            t = max(1, int(round(wk * scale * (2 if paper or s.source in ("lm:iris", "img:mole") else 1))))   # 눈동자·점은 종이 굵기(1 px = 0.5 mm)로 채워 보임
            cv2.line(img, tuple(np.round(p[k]).astype(int)), tuple(np.round(p[k + 1]).astype(int)),
                     color, t, cv2.LINE_AA)
    return img
