"""Offline group photo to line art. Work in one shared camera frame."""
from pathlib import Path

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d

import fidelity
from photoline import paths


def landmarks(image):
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision
    model = Path(__file__).parent / 'models' / 'face_landmarker.task'
    opts = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(model)),
                                        num_faces=6, min_face_detection_confidence=.4)
    with vision.FaceLandmarker.create_from_options(opts) as detector:
        r = detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB,
                                     data=cv2.cvtColor(image, cv2.COLOR_BGR2RGB)))
    h, w = image.shape[:2]
    return [np.array([(p.x*w, p.y*h) for p in face], np.float32) for face in r.face_landmarks]


def convert(image):
    import xdog_v22_10 as ink
    X = ink.X
    k = 1440 / max(image.shape[:2])
    im = cv2.resize(image, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    faces = landmarks(im)
    if not faces:
        raise ValueError('얼굴을 찾지 못했습니다')
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    fw = np.median([np.ptp(f[:, 0]) for f in faces])
    mm = min(158 / max(g.shape), 96 / min(g.shape))
    try:
        seg = X.segment(im)
    finally:
        if X._seg is not None:
            X._seg.close()
            X._seg = None
    person = X.blur(1-seg[0], 4) > .5
    hair = X.blur(seg[1], 5) > .5
    skin = X.blur(seg[2]+seg[3], 4) > .5
    out = np.zeros_like(g)
    def draw(p, width=4, smooth=0):
        if smooth:
            p = gaussian_filter1d(p.astype(float), smooth, axis=0, mode='nearest')
        cv2.polylines(out, [np.rint(p).astype(np.int32)], False, 255, width, cv2.LINE_AA)

    def lines(mask, length, width, smooth):
        for p in paths(mask.astype(np.uint8)*255, 3):
            if len(p) > length and np.linalg.norm(np.ptp(p, axis=0)) > length*.56:
                draw(p, width, smooth)

    # Silhouettes and internal boundaries, excluding the edge of the camera frame.
    def boundary(region):
        return cv2.morphologyEx(region.astype(np.uint8), cv2.MORPH_GRADIENT, X.disk(1)) > 0
    lines(boundary(person), 40, 5, 6)
    inside = cv2.erode(person.astype(np.uint8), X.disk(10)) > 0
    lines((boundary(hair) | boundary(skin)) & inside, 35, 4, 5)
    for p, _, _ in X.hair_strokes(g.astype(np.float32)/255, hair, fw, 1.5):
        draw(p, 3)
    face_zone = np.zeros_like(g)
    for lm in faces:
        face_zone |= X.area(lm, list(range(468)), g.shape, 12)
    free = cv2.dilate(out, X.disk(9)) == 0
    edges = cv2.Canny(cv2.GaussianBlur(g, (0, 0), 2), 9, 23, L2gradient=True)
    lines((edges > 0) & inside & free & ~hair & (face_zone == 0), 32, 3, 3)
    for lm in faces:
        draw(lm[X.JAW], 4)

    # Thin spectacle frames are narrower than shadows on the skin.
    smooth = X.blur(g, .7)
    black = cv2.morphologyEx(smooth, cv2.MORPH_BLACKHAT, X.disk(5))
    for lm in faces:
        size = np.ptp(lm[:, 0])
        zone = X.area(lm, ink.N.EYES[0]+ink.N.EYES[1], g.shape, .25*size)
        brow = lm[[70, 63, 105, 66, 107, 336, 296, 334, 293, 300]]
        for b in np.split(brow, 2):
            cv2.polylines(zone, [np.rint(b).astype(np.int32)], False, 0, round(.095*size))
        for e in ink.N.EYES:
            zone[X.area(lm, e, g.shape, .017*size)>0] = 0
        ridge = cv2.morphologyEx(((black > 8) & (zone > 0) & ~hair).astype(np.uint8),
                                 cv2.MORPH_CLOSE, X.disk(2))
        lines(ridge, .075*size, 3, 3)
    # Keep eyes, brows and lips as paths: re-thinning them with the frame can lose pupils.
    base = cv2.cvtColor(255-out, cv2.COLOR_GRAY2BGR)
    features = []
    for lm in faces:
        features.extend(fidelity.refine(im, [], lm, mm, (.45, 1.35), ink, include_lids=True))
    for p, widths, _ in features:
        draw(p, min(9, max(3, round(np.median(widths)))))
    return base, cv2.cvtColor(255-out, cv2.COLOR_GRAY2BGR), features, len(faces)
