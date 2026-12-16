"""붓펜 초상화: 먹 그림 → 획 (신경망 없이 그린 먹 그림으로 확인)."""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import portrait_ink as Q
from photoline import N, OUT

paint = lambda st: 255 - Q.preview(st, N)[..., 0] if st else np.zeros((N, N), np.uint8)

GRAY = np.full((OUT, OUT), 128, np.uint8)
FACE = np.array([OUT / 2, OUT / 2, 100.0])


def ink(*shapes):
    p = np.zeros((N, N), np.float32)
    for f in shapes:
        f(p)
    return p


def blob(p):
    cv2.ellipse(p, (N // 2, 170), (190, 90), 0, 0, 360, 1.0, -1)


def line(p):
    cv2.line(p, (200, 600), (560, 600), 1.0, 5)


def test_line_becomes_one_stroke_with_its_width():
    s = Q.strokes(ink(line), GRAY)
    assert len(s) == 1
    assert abs(s[0].length() - 180) < 16
    assert 1.0 <= s[0].width.mean() <= 1.8          # 5 px로 그은 선은 흐림까지 약 6.5 px = 1.6


def test_fill_levels_cover_more_ink():
    p = ink(blob)
    area = (p > 0.5).sum()
    cover = [((paint(Q.strokes(p, GRAY, fill=f)) > 128) & (p > 0.5)).sum() / area for f in (1, 2, 3)]
    assert cover[0] < cover[1] < cover[2]
    assert cover[0] < 0.35 and cover[2] > 0.6


def test_clothes_stay_outline_when_hair_is_given():
    hair = np.zeros((OUT, OUT), bool)
    s = Q.strokes(ink(blob), GRAY, face=np.array([OUT / 2, 300.0, 60.0]), hair=hair, fill=3)
    assert ((paint(s) > 128)[130:210, 300:470]).mean() < 0.05


def test_strokes_are_drawable():
    dots = lambda p: [cv2.circle(p, (330 + 40 * i, 384), 5, 1.0, -1) for i in range(4)]
    for s in Q.strokes(ink(blob, line, dots), GRAY, face=FACE):
        assert s.length() >= Q.MIN_LEN - 1e-6
        assert np.linalg.norm(np.diff(s.pts, axis=0), axis=1).min() * 0.25 > 1.05 - 1e-6   # 로봇 최소 변
        assert s.width.min() >= Q.W_MIN and s.width.max() <= Q.W_MAX


def test_empty_photo_gives_nothing():
    assert Q.strokes(np.zeros((N, N), np.float32), GRAY) == []


def test_art_takes_a_drawing_without_the_network():
    im = np.full((600, 600, 3), 255, np.uint8)
    cv2.ellipse(im, (300, 300), (180, 120), 0, 0, 360, (0, 0, 0), 4)
    s = Q.art(im)
    assert 1 <= len(s) <= 3                                    # 둥근 선 하나를 토막 내지 않음
    assert sum(q.length() for q in s) > 0.85 * 951 * OUT / 600
