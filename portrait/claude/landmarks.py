"""MediaPipe FaceLandmarker → 얼굴 부위 폴리라인(방식 A)과 부위 마스크(방식 C용)."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

from vectorize import Stroke

MODEL = Path(__file__).parent / "models" / "face_landmarker.task"
C = vision.FaceLandmarksConnections
PARTS = {
    "face_oval": C.FACE_LANDMARKS_FACE_OVAL,
    "left_eye": C.FACE_LANDMARKS_LEFT_EYE,
    "right_eye": C.FACE_LANDMARKS_RIGHT_EYE,
    "left_brow": C.FACE_LANDMARKS_LEFT_EYEBROW,
    "right_brow": C.FACE_LANDMARKS_RIGHT_EYEBROW,
    "lips": C.FACE_LANDMARKS_LIPS,
    "nose": C.FACE_LANDMARKS_NOSE,
}
# 코는 랜드마크 연결이 그물 모양이라 선화 쪽을 쓴다
FEATURES = ("left_eye", "right_eye", "left_brow", "right_brow", "lips")


def chain(conns) -> list[list[int]]:
    """연결선(start,end) 목록을 이어진 점 순서 목록들로 묶는다."""
    adj: dict[int, list[int]] = {}
    for c in conns:
        adj.setdefault(c.start, []).append(c.end)
        adj.setdefault(c.end, []).append(c.start)
    used = set()
    out = []
    starts = [n for n in adj if len(adj[n]) != 2] + list(adj)
    for s in starts:
        for t in adj[s]:
            if frozenset((s, t)) in used:
                continue
            seq = [s, t]
            used.add(frozenset((s, t)))
            prev, cur = s, t
            while True:
                nxt = [r for r in adj[cur] if r != prev and frozenset((cur, r)) not in used]
                if not nxt:
                    break
                used.add(frozenset((cur, nxt[0])))
                seq.append(nxt[0])
                prev, cur = cur, nxt[0]
            out.append(seq)
    return out


class FaceParts:
    def __init__(self, model: Path = MODEL, video: bool = False, *, reject_multiple: bool = False):
        self.video = video
        mode = vision.RunningMode.VIDEO if video else vision.RunningMode.IMAGE
        opts = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(model)),
                                            running_mode=mode, num_faces=2 if reject_multiple else 1, output_face_blendshapes=True)
        self.shapes: dict = {}     # 마지막 얼굴의 표정 값 {이름: 0~1}
        self.det = vision.FaceLandmarker.create_from_options(opts)

    def landmarks(self, bgr: np.ndarray, ts_ms: int = 0) -> np.ndarray | None:
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        res = self.det.detect_for_video(img, ts_ms) if self.video else self.det.detect(img)
        if len(res.face_landmarks) > 1:
            raise ValueError("여러 얼굴 검출")
        if not res.face_landmarks:
            return None
        self.shapes = {c.category_name: c.score for c in res.face_blendshapes[0]} if res.face_blendshapes else {}
        h, w = bgr.shape[:2]
        return np.array([(p.x * w, p.y * h) for p in res.face_landmarks[0]])

    @staticmethod
    def strokes(lm: np.ndarray, parts=tuple(PARTS), width: float = 2.0) -> list[Stroke]:
        out = []
        for name in parts:
            for seq in chain(PARTS[name]):
                pts = lm[seq]
                out.append(Stroke(pts, np.full(len(pts), width), source=f"lm:{name}"))
        return out

    @staticmethod
    def jaw(lm: np.ndarray, width: float = 2.5) -> Stroke:
        """얼굴 외곽 중 눈 높이 아래(턱선). 볼이 밝아 선화에서 잘 사라지는 부분을 채운다."""
        loop = max(chain(PARTS["face_oval"]), key=len)
        if loop[0] == loop[-1]:
            loop = loop[:-1]
        top = int(np.argmin(lm[loop, 1]))
        loop = loop[top:] + loop[:top]  # 이마 꼭대기에서 시작 → 아래쪽이 한 덩어리
        eye_idx = [c.start for c in PARTS["left_eye"]] + [c.start for c in PARTS["right_eye"]]
        eye_y = lm[eye_idx, 1].mean()
        low = [i for i in loop if lm[i, 1] > eye_y]
        pts = lm[low]
        return Stroke(pts, np.full(len(pts), width), source="lm:jaw")

    @staticmethod
    def pupils(lm: np.ndarray, frac: float = 0.4, width: float = 2.5) -> list[Stroke]:
        """홍채 랜드마크(468~477) 중심에 작은 원. 홍채 전체를 그리면 눈꺼풀에 가려진 부분까지 나와 어색하다."""
        out = []
        if len(lm) < 478:
            return out
        for name in ("left_iris", "right_iris"):
            conns = C.FACE_LANDMARKS_LEFT_IRIS if name == "left_iris" else C.FACE_LANDMARKS_RIGHT_IRIS
            idx = sorted({c.start for c in conns} | {c.end for c in conns})
            ring = lm[idx]
            c = ring.mean(0)
            r = max(1.5, frac * np.linalg.norm(ring - c, axis=1).mean())
            t = np.linspace(0, 2 * np.pi, 13)
            pts = c + r * np.stack([np.cos(t), np.sin(t)], 1)
            out.append(Stroke(pts, np.full(len(pts), width), source=f"lm:{name}"))
        return out

    @staticmethod
    def nose_base(lm: np.ndarray, width: float = 2.0) -> Stroke:
        """콧망울~인중 위 짧은 호. 인덱스(98,97,2,326,327)는 Face Mesh 표준 번호 — 그림으로 확인함."""
        pts = lm[[98, 97, 2, 326, 327]]
        return Stroke(pts, np.full(len(pts), width), source="lm:nose_base")

    @staticmethod
    def feature_mask(lm: np.ndarray, shape, grow_px: int = 6) -> np.ndarray:
        """눈·눈썹·입·코 영역(볼록 껍질 + 여유). 방식 C에서 이 안의 선화 획은 버린다."""
        m = np.zeros(shape[:2], np.uint8)
        for name in FEATURES:
            idx = sorted({c.start for c in PARTS[name]} | {c.end for c in PARTS[name]})
            hull = cv2.convexHull(lm[idx].astype(np.int32))
            cv2.fillConvexPoly(m, hull, 255)
        if grow_px > 0:
            m = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * grow_px + 1,) * 2))
        return m
