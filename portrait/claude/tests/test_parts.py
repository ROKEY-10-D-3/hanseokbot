"""부위 구분 획(parts.py) — 사진 없이 만든 부위 확률로 시험."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("mediapipe")
import parts  # noqa: E402
from landmarks import PARTS, chain  # noqa: E402


def face(earbud=False, hair=True):
    """타원 얼굴 + 양쪽 귀 + 머리카락. 랜드마크는 쓰는 번호만 대충 제자리에."""
    h = w = 384
    yy, xx = np.mgrid[:h, :w]
    cat = np.zeros((h, w), int)
    cat[((xx - 192) / 110) ** 2 + ((yy - 120) / 85) ** 2 < 1] = parts.HAIR if hair else parts.BG
    cat[((xx - 192) / 80) ** 2 + ((yy - 190) / 100) ** 2 < 1] = parts.FACE
    for cx in (108, 276):
        cat[(((xx - cx) / 16) ** 2 + ((yy - 190) / 30) ** 2 < 1) & (cat != parts.FACE)] = parts.FACE
        if earbud:
            cat[(abs(xx - cx) < 20) & (abs(yy - 192) < 7)] = parts.BG     # 이어폰이 귀를 위아래로 끊음
    conf = np.eye(6, dtype=np.float32)[cat].transpose(2, 0, 1)
    lm = np.tile([192.0, 200.0], (478, 1))
    oval = max(chain(PARTS["face_oval"]), key=len)
    t = np.linspace(0, 2 * np.pi, len(oval), endpoint=False)
    lm[oval] = np.stack([192 + 80 * np.sin(t), 190 - 100 * np.cos(t)], 1)
    lm[234], lm[454] = (112, 190), (272, 190)
    for (up, low), x in zip(parts.EYES, (155, 229)):
        for ids, dy in ((up, -5), (low, 5)):
            u = np.linspace(-1, 1, len(ids))
            lm[ids] = np.stack([x + 16 * u, 180 + dy * (1 - u ** 2)], 1)
    for (a, b), x in zip(parts.BROWS, (155, 229)):
        for ids in (a, b):
            lm[ids] = np.stack([x + np.linspace(-18, 18, 5), np.full(5, 160.0)], 1)
    lm[13] = (192, 245)
    return conf, lm


def count(st, source):
    return sum(s.source == source for s in st)


@pytest.mark.parametrize("earbud", [False, True])
def test_one_ear_shape_per_side(earbud):
    st = [s for s in parts.part_strokes(*face(earbud)) if s.source == "seg:ear"]
    assert len(st) == 4                                       # 양쪽에 귓바퀴 + 안쪽 한 획
    assert sum(s.pts[:, 0].mean() > 192 for s in st) == 2


def test_hair_outline_and_flow_stay_in_hair():
    conf, lm = face()
    gray = (90 + 40 * np.sin(np.arange(384) / 2.0))[None].repeat(384, 0).astype(np.uint8)   # 세로 결
    st = parts.part_strokes(conf, lm, gray=gray)
    assert count(st, "seg:hair") >= 1 and count(st, "seg:hair_flow") >= 3
    for s in st:
        if s.source == "seg:hair_flow":
            assert parts._at(conf[parts.HAIR] > 0, s.pts).all()


def test_orientation_reads_strand_direction():
    """사선 줄무늬 머리 → 재어진 방향이 그 사선."""
    import hairflow
    yy, xx = np.mgrid[:200, :200]
    for deg in (30, 90, 135):
        a = np.deg2rad(deg)
        g = (100 + 40 * np.sin((-np.sin(a) * xx + np.cos(a) * yy) * 2 * np.pi / 5.5)).astype(np.uint8)
        th, conf = hairflow.orientation(g, np.ones((200, 200), bool))
        err = abs((np.rad2deg(th[60:140, 60:140]) - deg + 90) % 180 - 90)
        assert np.median(err) < 12 and conf[100, 100] > 0.2


def test_no_glasses_when_none():
    assert count(parts.part_strokes(*face()), "seg:glasses") == 0


def test_glasses_both_rims_and_bridge():
    conf, lm = face()
    yy, xx = np.mgrid[:384, :384]
    for x in (155, 229):
        ring = abs(np.hypot(xx - x, yy - 180) - 28) < 1.5
        conf[:, ring] = 0
        conf[parts.OTHER, ring] = 1
    assert count(parts.part_strokes(conf, lm), "seg:glasses") == 3


def test_bald_head_uses_silhouette():
    from vectorize import Stroke
    conf, lm = face(hair=False)
    t = np.linspace(-1.2, 1.2, 40)
    top = Stroke(np.stack([192 + 85 * np.sin(t), 190 - 130 * np.cos(t)], 1), np.full(40, 2.5), "silhouette")
    st = parts.part_strokes(conf, lm, None, [top])
    assert count(st, "seg:hair") == 0 and count(st, "silhouette") == 1


def test_points_are_finite_and_widths_positive():
    for s in parts.part_strokes(*face()):
        assert np.isfinite(s.pts).all() and len(s.pts) == len(s.width) >= 2 and (s.width > 0).all()


def test_jaw_follows_photo_not_ellipse():
    """각진(사각) 턱 사진이면 턱선이 랜드마크 타원보다 사각 쪽으로 간다."""
    conf, lm = face()
    yy, xx = np.mgrid[:384, :384]
    sq = (abs(xx - 192) < 74) & (yy > 225) & (yy < 284)
    conf[:, sq] = 0
    conf[parts.FACE, sq] = 1
    q = parts.face_line(lm, conf[parts.FACE], [], 160.0)
    low = q[(q[:, 1] > 240) & (q[:, 1] < 270)]
    ellipse_x = 80 * np.sqrt(1 - ((low[:, 1] - 190) / 100) ** 2)
    assert (abs(low[:, 0] - 192) - ellipse_x).mean() > 3


def skin_photo(fw=400):
    """고른 피부색 사진 (살색, 약한 잡음)."""
    rng = np.random.default_rng(0)
    im = np.full((fw, fw, 3), (135, 165, 205), float) + rng.normal(0, 1.5, (fw, fw, 1))
    return np.clip(im, 0, 255).astype(np.uint8), np.pad(np.ones((fw - 40, fw - 40), bool), 20)


def test_mole_yes_acne_scar_no():
    import cv2
    from moles import find_moles
    im, skin = skin_photo()
    cv2.circle(im, (120, 120), 6, (55, 75, 100), -1)            # 갈색 점
    cv2.circle(im, (280, 120), 6, (95, 95, 190), -1)            # 여드름: 붉음
    cv2.line(im, (100, 280), (150, 290), (80, 105, 140), 4)     # 흉터: 길쭉함
    cv2.circle(im, (280, 280), 2, (55, 75, 100), -1)            # 잔주근깨: 작음
    m = find_moles(im, skin, 400.0)
    assert len(m) == 1 and np.hypot(m[0][0] - 120, m[0][1] - 120) < 3


def test_wrinkles_need_expression_and_visible_crease():
    import cv2
    from wrinkles import wrinkles
    lm = np.tile([200.0, 250.0], (478, 1))
    for i, p in {234: (0, 200), 454: (400, 200), 55: (165, 160), 285: (235, 160), 107: (165, 140), 336: (235, 140)}.items():
        lm[i] = p
    im, skin = skin_photo()
    plain = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    for x in (185, 215):
        cv2.line(im, (x, 115), (x, 160), (95, 120, 155), 4)
    creased = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    frown = {"browDownLeft": 0.8, "browDownRight": 0.8}
    assert len(wrinkles(creased, skin, lm, frown)) == 2
    assert wrinkles(creased, skin, lm, {}) == []                # 무표정이면 줄이 있어도 안 그림
    assert wrinkles(plain, skin, lm, frown) == []               # 찡그려도 줄이 안 보이면 안 그림


def test_iris_is_drawable_by_robot():
    """눈동자 획의 변이 로봇 최소 길이(1.05 mm) 이상 (크롭 1 px = 0.25 mm)."""
    _, lm = face()
    for a, x in ((468, 155), (473, 229)):
        lm[a] = (x, 180)
        lm[a + 1:a + 5] = np.array([x, 180]) + 7 * np.array([[1, 0], [0, -1], [-1, 0], [0, 1]])
    for s in parts.irises(lm):
        assert (np.linalg.norm(np.diff(s.pts, axis=0), axis=1) * 0.25 >= 1.05).all()


def test_eye_size_levels():
    """1은 사진 그대로, 단계가 오를수록 눈만 커지고 원본 랜드마크는 안 바뀐다."""
    _, lm = face()
    before = lm.copy()
    ids = parts.EYES[0][0] + parts.EYES[0][1]
    h = [np.ptp(parts.scale_eyes(lm, n)[ids, 1]) for n in (1, 2, 3)]
    assert h[0] == np.ptp(lm[ids, 1]) and h[0] < h[1] < h[2]
    assert (lm == before).all()
    rest = np.setdiff1d(np.arange(468), sum((a + b for a, b in parts.EYES), []))
    assert (parts.scale_eyes(lm, 3)[rest] == lm[rest]).all()


def test_iris_is_round_when_eye_is_open():
    """눈을 크게 뜨면 마름모가 아니라 팔각형 (방향이 8가지)."""
    _, lm = face()
    for (a, x), (up, low) in zip(((468, 155), (473, 229)), parts.EYES):
        lm[a] = (x, 180)
        lm[a + 1:a + 5] = np.array([x, 180]) + 10 * np.array([[1, 0], [0, -1], [-1, 0], [0, 1]])
        lm[up, 0] = np.linspace(x - 20, x + 20, len(up)); lm[up, 1] = 168
        lm[low, 0] = np.linspace(x - 20, x + 20, len(low)); lm[low, 1] = 192
    got = parts.irises(lm)
    assert len(got) == 2
    for s in got:
        assert len(np.unique(s.pts.round(2), axis=0)) == 8
        assert (np.linalg.norm(np.diff(s.pts, axis=0), axis=1) * 0.25 >= 1.05).all()


def test_iris_keeps_white_dot_in_center():
    """눈을 뜨면 눈동자 가운데가 종이 굵기로 그려도 희게 남고(지름 1 mm 이상), 흰 점 둘레는 막혀 있다."""
    from vectorize import render
    _, lm = face()
    for (a, x), (up, low) in zip(((468, 155), (473, 229)), parts.EYES):
        lm[a] = (x, 180)
        lm[a + 1:a + 5] = np.array([x, 180]) + 7 * np.array([[1, 0], [0, -1], [-1, 0], [0, 1]])
        lm[up, 0] = np.linspace(x - 20, x + 20, len(up)); lm[up, 1] = 168
        lm[low, 0] = np.linspace(x - 20, x + 20, len(low)); lm[low, 1] = 192
    im = render(parts.irises(lm), (384, 384), 8)[..., 0]
    for x in (155, 229):
        yy, xx = np.mgrid[:im.shape[0], :im.shape[1]]
        d = np.hypot(xx / 8 - x, yy / 8 - 180)
        assert (im[d < 1.9] > 200).all() and (im[(d > 3.2) & (d < 5)] < 60).all()


def test_mole_is_pressed_not_drawn():
    """점은 긋지 않고 한 자리에 찍는다 (길이 0), 지름 1 mm 미만. 미리보기에는 둥글게 보인다."""
    from details import dot
    from vectorize import render
    for d in (3, 12):
        s = dot(100, 100, d)
        assert len(s.pts) == 2 and s.length() == 0
        assert 0.6 <= s.width.max() * 0.5 < 1.0
        ys, xs = np.nonzero(render([s], (200, 200), 8)[..., 0] < 128)
        assert abs(np.ptp(xs) - np.ptp(ys)) <= 2 and len(xs) > 0


def test_iris_stays_inside_eyelids():
    """눈을 크게·가늘게 뜨거나 옆을 봐도 눈동자 먹(굵기 포함)이 눈꺼풀 선 밖으로 나가지 않는다."""
    import cv2
    from vectorize import render
    for half in (3, 5, 7, 9, 12):
        for dx in (-9, -4, 0, 4, 9):
            _, lm = face()
            for (a, x), (up, low) in zip(((468, 155), (473, 229)), parts.EYES):
                lm[a] = (x + dx, 180 - 0.3 * half)
                lm[a + 1:a + 5] = lm[a] + 7.5 * np.array([[1, 0], [0, -1], [-1, 0], [0, 1]])
                t = np.linspace(-1, 1, len(up))
                lm[up] = np.stack([x + 20 * t, 180 - half * (1 - t ** 2)], 1)
                lm[low] = np.stack([x + 20 * t, 180 + half * (1 - t ** 2)], 1)
            for s, (up, low) in zip(parts.irises(lm), parts.EYES):
                eye = np.zeros((384 * 4, 384 * 4), np.uint8)
                cv2.fillPoly(eye, [np.round(np.vstack([parts.curve(lm[up]), parts.curve(lm[low])[::-1]]) * 4).astype(np.int32)], 255)
                out = cv2.distanceTransform(255 - eye, cv2.DIST_L2, 5) / 4
                assert out[render([s], (384, 384), 4)[..., 0] < 128].max() <= 1.0      # 0.25 mm: 눈꺼풀 선 굵기 안
                assert (np.linalg.norm(np.diff(s.pts, axis=0), axis=1) * 0.25 >= 1.05).all()
