"""xdog_portrait: 먹 모양 → 붓 굵기 획 (모델·사진 없이)."""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import xdog_portrait as X  # noqa: E402


def test_ink_strokes_cover_shape_within_brush_width():
    m = np.zeros((600, 600), np.uint8)
    cv2.line(m, (60, 80), (520, 120), 1, 12)
    cv2.circle(m, (300, 330), 45, 1, -1)                          # 가장 굵은 획보다 넓은 덩어리 → 덧칠
    m = m > 0
    st = X.ink_strokes(m, 1.6, 8.5, 29.0)
    w = np.concatenate([s[1] for s in st])
    assert len(st) >= 3 and w.min() >= 8.5 - 1e-6 and w.max() <= 29 + 1e-6
    a = X.paint(st, m.shape).mean(2) < 140
    assert (a & m).sum() / (a | m).sum() > .85


def test_ink_strokes_empty():
    assert X.ink_strokes(np.zeros((100, 100), bool), 1.6, 8.5, 29.0) == []


def line(a, b, t='line', n=20):
    return np.linspace(a, b, n).astype(float), np.full(n, 10.), t


def test_join_only_near_and_smooth():
    a = line((0, 0), (100, 0))
    assert len(X.join([a, line((110, 0), (200, 10))], 15)) == 1           # 가깝고 곧게 이어짐
    assert len(X.join([a, line((130, 0), (200, 10))], 15)) == 2           # 멂
    assert len(X.join([a, line((105, 5), (10, 20))], 15)) == 2            # 되돌아가는 꺾임은 잇지 않음 (로봇 스플라인이 튐)
    assert len(X.join([a, line((110, 0), (200, 10), 'hair')], 15)) == 2   # 얼굴 선과 머릿결은 따로
    q, w, _ = X.join([a, line((100, 0), (200, 0))], 15)[0]
    assert len(q) == len(w) and np.linalg.norm(np.diff(q, axis=0), axis=1).min() > 0


def test_fit_time_drops_clothes_before_face():
    W = np.full((1000, 1000), .5, np.float32); W[:500] = 20               # 위 = 얼굴, 아래 = 옷
    face = [line((100 + 60 * i, 100), (130 + 60 * i, 140)) for i in range(8)]
    cloth = [line((50, 600 + 30 * i), (900, 610 + 30 * i)) for i in range(12)]
    out = X.fit_time(face + cloth, 25, .07, W, 5)
    assert sum(s[0][0, 1] < 500 for s in out) == 8 and len(out) < 20


def test_best_order_keeps_strokes_and_shortens_air():
    """순서·방향만 바꾸고 획은 그대로, 공중 이동은 가까운 순서보다 길지 않다."""
    import numpy as np
    import xdog_portrait as X
    r = np.random.RandomState(0)
    st = [(np.cumsum(np.vstack([r.rand(2) * 900, r.randn(8, 2) * 12]), 0), np.full(9, 5.), 'line' if i % 3 else 'hair') for i in range(40)]
    air = lambda s: sum(np.linalg.norm(b[0][0] - a[0][-1]) for a, b in zip(s, s[1:]))
    out = X.best_order(st, 1, 2, 20)
    key = lambda s: sorted(tuple(sorted([tuple(q[0]), tuple(q[-1])])) for q, _, _ in s)
    assert key(out) == key(st)
    assert air(out) <= air(X.order(st)) + 1e-6


def test_bridge_joins_only_outline_gap():
    """머리 둘레에서 끊긴 두 획은 한 획으로, 안쪽 획은 그대로."""
    import numpy as np
    import cv2
    import xdog_portrait as X
    w = np.zeros((800, 800), np.float32); cv2.circle(w, (400, 400), 300, 1.5, -1)
    arc = lambda a, b, r: np.c_[400 + r * np.cos(np.linspace(a, b, 40)), 400 + r * np.sin(np.linspace(a, b, 40))]
    st = [(arc(a, b, r), np.full(40, 6.), 'line') for a, b, r in ((0, 1, 300), (1.1, 2, 300), (0, 1, 120), (1.1, 2, 120))]
    m = np.zeros((800, 800), bool)
    assert len(X.bridge(st, m, w, 400, 50)) == 3
    assert len(X.bridge(st, m, w, 400, 10)) == 4


def test_one_outline_is_a_single_stroke_and_keeps_inside():
    """끊긴 바깥 먹은 테두리 한 획이 되고, 안쪽 획은 그대로. 테두리 먹이 거의 없으면 아무것도 안 바꾼다."""
    import numpy as np
    import cv2
    import xdog_portrait as X
    w = np.full((800, 800), .4, np.float32); cv2.circle(w, (400, 400), 250, 1.5, -1); cv2.rectangle(w, (250, 600), (550, 799), .5, -1)
    arc = lambda a, b, r: np.c_[400 + r * np.cos(np.linspace(a, b, 60)), 400 + r * np.sin(np.linspace(a, b, 60))]
    ink = lambda a, b, r: (arc(a, b, r), np.full(60, 6.), 'line')
    eye = ink(0, 1, 60)
    out, n = X.one_outline([ink(-3.1, -1.8, 252), ink(-1.4, -.1, 252), eye], w, 400)
    assert n == 1
    assert len(out) == 2 and out[1][0] is eye[0]
    assert np.linalg.norm(np.diff(out[0][0], axis=0), axis=1).sum() > 1100
    few = [ink(-1.6, -1.4, 252), eye]
    assert X.one_outline(few, w, 400) == (few, 0)


def test_outline_cut_by_photo_edge_is_thick_on_both_sides():
    """머리 장식이 사진 위 끝에 닿아 테두리가 둘로 나뉘어도 양쪽 다 테두리 (12/17: 긴 쪽만 두꺼웠음)."""
    import numpy as np
    import xdog_portrait as X
    w = np.full((800, 800), .4, np.float32); w[:, 250:550] = 20                     # 위아래가 잘린 몸
    side = lambda x: (np.c_[np.full(60, float(x)), np.linspace(20, 780, 60)], np.full(60, 6.), 'line')
    inner = (np.c_[np.linspace(350, 450, 20), np.full(20, 400.)], np.full(20, 6.), 'line')
    out, n = X.one_outline([side(250), side(550), inner], w, 400)
    assert n == 2 and sorted(round(q[:, 0].mean(), -1) for q, _, _ in out[:2]) == [250, 550]
    fat = X.thick_outline(out, n, 4, 30, 10)
    assert all(v.min() >= X.FACE_OUTLINE_W[1] * 10 for _, v, _ in fat[:2]) and all(v.max() < 7 for _, v, _ in fat[2:])


def test_outline_is_drawn_first():
    import numpy as np
    import xdog_portrait as X
    line = lambda x, n, t='line': (np.c_[np.linspace(x, x + n, 20), np.full(20, x * .5)], np.full(20, 5.), t)
    st = [line(10, 50), line(200, 60, 'hair'), line(90, 400), line(300, 30), line(5, 900, 'hair')]
    out = X.outline_first(st, 1, 2, 20)
    assert len(out) == 5 and abs(np.ptp(out[0][0][:, 0]) - 400) < 1e-6 and out[0][2] == 'line'


def test_picture_scope_needs_no_face():
    """캐릭터·그림: 얼굴 없이 어두운 선만 (그늘진 종이·색면은 빼고), 넓은 검은 면은 테두리만, 빈 종이는 ValueError."""
    import numpy as np
    import cv2
    import pytest
    import xdog_portrait as X
    im = np.full((600, 800, 3), 235, np.uint8)
    cv2.circle(im, (400, 300), 200, (120, 220, 250), -1); cv2.circle(im, (400, 300), 200, (25, 25, 25), 8)
    cv2.circle(im, (400, 300), 60, (20, 20, 20), -1)
    im = np.uint8(im * np.linspace(1, .5, 800)[None, :, None])
    crop, m, st, hair, mm = X.convert(im, scope=X.PICTURE)
    assert not hair and 2 <= len(st) <= 6
    assert abs(crop.shape[0] / crop.shape[1] - 1) < .05                      # 그림에 맞춰 자름
    h, w = m.shape
    assert not m[h // 2, w // 2] and m.mean() < .2
    pic = X.live(im, X.PICTURE)[0]
    assert max(pic.shape[:2]) == X.LIVE_W and abs(pic.shape[0] / pic.shape[1] - .75) < .01    # 웹캠 미리보기 = 화면 전체 고정 (12/17)
    crop2 = X.convert(im, shown=True, scope=X.PICTURE)[0]
    assert abs(crop2.shape[0] / crop2.shape[1] - .75) < .01                  # 웹캠으로 찍은 장면도 미리보기와 같은 틀
    with pytest.raises(ValueError):
        X.convert(np.full((300, 300, 3), 200, np.uint8), scope=X.PICTURE)
    assert X.live(np.full((300, 300, 3), 200, np.uint8), X.PICTURE) is None


def test_preview_shows_the_same_outline(monkeypatch):
    """미리보기에도 convert와 같은 두꺼운 테두리 한 획이 얹힌다 (12/17: 둘이 달라 보이지 않게)."""
    import numpy as np
    import cv2
    import xdog_portrait as X
    w = np.full((640, 640), .4, np.float32); cv2.circle(w, (320, 320), 200, 1.5, -1)
    m = np.zeros((640, 640), np.uint8); cv2.ellipse(m, (320, 320), (200, 200), 0, 0, 250, 1, 3)
    pic = X.paint_ink(m > 0, [], 1.)
    dark = lambda a: (a.mean(2) < 140).sum()
    before = dark(pic)
    X.show_outline(pic, (m > 0, [], 320., None, w))
    assert dark(pic) > 2 * before and pic[320 - 141, 320 + 141].mean() < 140       # 끊겼던 오른쪽 위도 이어짐
