"""사진 윤곽 선화(photoline): 얼굴 없는 그림에서도 이어진 획이 나오는지."""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import photoline as P  # noqa: E402


def scene():
    """회색 바탕에 밝은 원, 어두운 사각형, 가는 검은 선."""
    im = np.full((768, 768, 3), 150, np.uint8)
    cv2.circle(im, (250, 250), 120, (235, 235, 235), -1, cv2.LINE_AA)
    cv2.rectangle(im, (450, 420), (650, 620), (40, 40, 120), -1)
    cv2.line(im, (120, 650), (380, 600), (20, 20, 20), 4, cv2.LINE_AA)
    return im


def near(strokes, pts, tol=3.0):
    q = np.vstack([s.pts for s in strokes])
    q = np.vstack([np.linspace(a, b, 12) for s in strokes for a, b in zip(s.pts[:-1], s.pts[1:])]) if len(q) else q
    return np.mean([np.linalg.norm(q - p, axis=1).min() < tol for p in np.asarray(pts, float)])


def test_outlines_of_any_object():
    st = P.lineart(scene())
    a = np.linspace(0, 2 * np.pi, 40)
    assert near(st, np.stack([125 + 60 * np.cos(a), 125 + 60 * np.sin(a)], 1)) > 0.9
    assert near(st, np.stack([np.linspace(235, 315, 20), np.full(20, 210)], 1)) > 0.8


def test_thin_line_is_one_stroke_not_two():
    """가는 선은 가운데 한 획: 양쪽 경계를 따로 긋지 않는다."""
    st = [s for s in P.lineart(scene()) if s.pts[:, 1].mean() > 295 and s.pts[:, 0].mean() < 195]
    assert len(st) == 1 and st[0].source == "line"
    assert st[0].length() < 1.15 * 132                           # 선 길이 132 px. 되돌아오면 두 배가 된다


def test_blank_gives_nothing_and_detail_adds():
    assert P.lineart(np.full((400, 400, 3), 128, np.uint8)) == []
    rng = np.random.default_rng(0)
    im = np.full((768, 768, 3), 200, np.uint8)
    for _ in range(60):
        c = rng.integers(40, 720, 2)
        cv2.circle(im, tuple(int(v) for v in c), int(rng.integers(20, 60)), tuple(int(v) for v in rng.integers(0, 255, 3)), -1)
    tot = [sum(s.length() for s in P.lineart(im, detail=d)) * P.MM for d in (1, 2, 3)]
    assert tot[0] < tot[1] < tot[2] and tot[2] < 1.15 * P.DETAIL[3]


def test_mask_and_ban_and_widths():
    mask = np.zeros((384, 384), bool)
    mask[:, :200] = True
    ban = np.zeros((384, 384), bool)
    ban[280:340, 40:200] = True
    st = P.lineart(scene(), mask, ban=ban)
    assert st and all(s.pts[:, 0].max() < 210 for s in st)      # 대상 밖은 안 그림
    assert all(s.pts[:, 1].mean() < 280 for s in st)            # 막은 곳도 안 그림
    for s in st:
        assert len(s.pts) == len(s.width) and (s.width >= P.W_MIN).all() and (s.width <= P.W_MAX).all()


def test_ink_keeps_mask_width_and_fills():
    """먹 그림: 굵은 선은 굵게, 가는 선은 가늘게. 획이 마스크를 거의 다 덮고 밖으로 새지 않는다."""
    im = np.full((768, 768, 3), 220, np.uint8)
    cv2.line(im, (150, 200), (600, 200), (10, 10, 10), 4, cv2.LINE_AA)
    cv2.line(im, (150, 450), (600, 450), (10, 10, 10), 11, cv2.LINE_AA)
    st = P.ink(im)
    thin = [s for s in st if abs(s.pts[:, 1].mean() - 100) < 4]
    thick = [s for s in st if abs(s.pts[:, 1].mean() - 225) < 5]
    assert thin and thick and np.median(thick[0].width) > 1.4 * np.median(thin[0].width)
    body = np.ones((768, 768), bool)
    m = P.ink_mask(im, body, P._where(body, None)) > 0
    c = P.paint([s for s in st if s.source == "ink"]) > 0
    assert (c & m).sum() > 0.85 * m.sum()
    assert (c & ~(cv2.dilate(m.astype(np.uint8), np.ones((9, 9))) > 0)).sum() < 0.03 * c.sum()


def test_ink_length_budget():
    rng = np.random.default_rng(1)
    im = np.full((768, 768, 3), 220, np.uint8)
    for _ in range(90):
        a, b = rng.integers(20, 740, (2, 2))
        cv2.line(im, tuple(a.tolist()), tuple(b.tolist()), (20, 20, 20), 4, cv2.LINE_AA)
    for d in (1, 2):
        assert 0 < sum(s.length() for s in P.ink(im, detail=d)) * P.MM <= P.DETAIL[d] + 1


def test_ink_line_region_has_no_ink():
    """선화로 그릴 곳(입)에는 먹 획이 없고 선화 획만 있다. 다른 곳은 그대로 먹."""
    im = np.full((768, 768, 3), 220, np.uint8)
    for y in (200, 550):
        cv2.line(im, (250, y), (500, y), (10, 10, 10), 9, cv2.LINE_AA)
    line = np.zeros((384, 384), np.uint8)
    line[245:305, 100:280] = 1
    st = P.ink(im, line=line)
    low = [s.source for s in st if s.pts[:, 1].mean() > 200]
    assert low and "ink" not in low
    assert "ink" in [s.source for s in st if s.pts[:, 1].mean() < 150]


def test_split_keeps_width_and_removes_overlap():
    """뼈대와 겹치는 부분만 잘리고, 남은 조각은 자리와 굵기를 지킨다."""
    import pytest
    pytest.importorskip("mediapipe")
    from pipeline import _split
    hit = np.zeros((100, 100), bool)
    hit[:, 40:60] = True
    s = P.Stroke(np.array([[5., 50.], [95., 50.]]), np.array([1.0, 2.0]), "ink")
    a, b = _split(s, hit, 10)
    assert a.pts[:, 0].max() < 41 and b.pts[:, 0].min() > 59
    assert a.width.max() < b.width.min() and _split(s, hit, 60) == []
