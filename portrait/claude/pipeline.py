"""프레임 한 장 → 얼굴 중심 크롭 + 선 마스크 + 랜드마크(크롭 좌표). 카메라와 분리해 사진으로도 시험 가능."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

from landmarks import PARTS, FaceParts, chain
from lineart import clean, xdog_response
from vectorize import Stroke, mask_to_strokes, order_strokes, simplify

SEG_MODEL = Path(__file__).parent / "models" / "selfie_segmenter.tflite"


@dataclass
class Params:
    size: int = 384           # 크롭 한 변(px) = 선화 해상도
    zoom: float = 2.1         # 크롭 한 변 / 얼굴 높이
    box_alpha: float = 0.2    # 크롭 위치 평활(작을수록 덜 흔들림)
    lm_alpha: float = 0.5     # 랜드마크 평활
    line_alpha: float = 0.5   # 선 응답 프레임 평균(깜빡임 감소)
    thresh: float = 0.5       # XDoG 임계값(클수록 선이 많아짐). ink>0이면 자동으로 정해짐
    ink: float = 0.15         # 자동 임계값: 사람 영역 중 선 비율 목표(웹캠 7장 실측 0.14~0.16에서 정함). 0이면 끔
    sigma: float = 0.9        # XDoG 크기(클수록 굵고 단순)
    remove_bg: bool = True
    min_len_px: float = 12.0      # 얼굴 안 최소 획 길이
    outer_min_len_px: float = 30.0  # 얼굴 밖(머리·옷) 최소 획 길이 — 잔획 줄이기


class Pipeline:
    def __init__(self, video: bool = True, params: Params | None = None):
        self.p = params or Params()
        self.video = video
        self.face = FaceParts(video=video)
        mode = vision.RunningMode.VIDEO if video else vision.RunningMode.IMAGE
        self.seg = vision.ImageSegmenter.create_from_options(vision.ImageSegmenterOptions(
            base_options=BaseOptions(model_asset_path=str(SEG_MODEL)), running_mode=mode,
            output_confidence_masks=True))
        self.box = None    # (cx, cy, side) 평활된 크롭 상자
        self.lm = None     # 평활된 랜드마크(원본 좌표)
        self.resp = None   # 평활된 XDoG 응답(크롭 좌표)
        self._ts = 0

    def _ts_next(self, ts_ms: int | None) -> int:
        ts = self._ts + 33 if ts_ms is None else max(ts_ms, self._ts + 1)
        self._ts = ts
        return ts

    def _person_mask(self, bgr, ts) -> np.ndarray:
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        r = self.seg.segment_for_video(img, ts) if self.video else self.seg.segment(img)
        return r.confidence_masks[0].numpy_view().astype(np.float32).squeeze()

    def process(self, bgr: np.ndarray, ts_ms: int | None = None) -> dict | None:
        p = self.p
        ts = self._ts_next(ts_ms)
        lm = self.face.landmarks(bgr, ts)
        if lm is None:
            return None
        self.lm = lm if self.lm is None or not self.video else (1 - p.lm_alpha) * self.lm + p.lm_alpha * lm
        lm = self.lm
        x0, y0 = lm.min(0)
        x1, y1 = lm.max(0)
        fh = y1 - y0
        target = np.array([(x0 + x1) / 2, (y0 + y1) / 2 - 0.12 * fh, p.zoom * fh])  # 머리카락 들어오게 살짝 위로
        if self.box is None or not self.video:
            self.box = target
        else:
            # 많이 움직이면 바로 따라가고, 작은 흔들림은 누른다
            a = 1.0 if np.abs(target[:2] - self.box[:2]).max() > 0.5 * self.box[2] else p.box_alpha
            self.box = (1 - a) * self.box + a * target
        cx, cy, side = self.box
        s = p.size / side
        M = np.array([[s, 0, p.size / 2 - s * cx], [0, s, p.size / 2 - s * cy]], np.float32)
        crop = cv2.warpAffine(bgr, M, (p.size, p.size), flags=cv2.INTER_AREA,
                              borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255))
        lm_c = lm * s + M[:, 2]

        if p.remove_bg:
            pm = self._person_mask(bgr, ts)
            pm = cv2.warpAffine(pm, M, (p.size, p.size), borderValue=0)
            pm = cv2.GaussianBlur(pm, (0, 0), 2)[..., None]
            src = (crop * pm + 255 * (1 - pm)).astype(np.uint8)  # 배경 → 흰색: 실루엣이 외곽선이 된다
        else:
            src = crop
        person = (pm[..., 0] > 0.5) if p.remove_bg else np.ones(src.shape[:2], bool)
        # 카메라 화면 밖(크롭이 화면을 넘는 곳)은 사람으로 쳐서, 화면 끝이 윤곽선으로 그려지지 않게 한다
        valid = cv2.warpAffine(np.ones(bgr.shape[:2], np.uint8), M, (p.size, p.size), borderValue=0)
        outside = cv2.dilate((valid == 0).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
        sil_mask = person | (outside & p.remove_bg)
        r = xdog_response(src, sigma=p.sigma)
        if self.resp is None or not self.video or self.resp.shape != r.shape:
            self.resp = r
        else:
            self.resp = (1 - p.line_alpha) * self.resp + p.line_alpha * r
        if p.ink > 0 and person.any():
            t = float(np.clip(np.quantile(self.resp[person], p.ink), 0.3, 0.98))
            p.thresh = t if not self.video else 0.8 * p.thresh + 0.2 * t
        mask = (self.resp < p.thresh).astype(np.uint8) * 255
        mask[cv2.dilate(outside.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0] = 0  # 화면 끝 경계선 제거
        if p.remove_bg:
            # 배경 선 지우기 (12/15 실기: 미리보기·로봇 모두 배경 물건 선이 그려짐). 배경을 흰색으로 섞어도 사람 확률이
            # 어중간한 곳(0.1~0.5)은 흐린 무늬가 남아 XDoG 선이 됨 → 사람 영역(조금 넓혀서, 머리카락 끝·외곽선 포함) 밖 선은 버림
            near = cv2.dilate(person.astype(np.uint8), np.ones((15, 15), np.uint8)) > 0
            mask[~near] = 0
        mask = clean(mask)
        # 사진 끝(크롭이 사진을 넘는 곳) 근처: 실루엣 윤곽에서 뺀다. 안 빼면 사진 끝을 따라 긴 직선이 그려짐 (12/15 실기)
        edge = cv2.dilate(outside.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
        return {"crop": crop, "src": src, "mask": mask, "lm": lm_c, "person": sil_mask, "edge": edge}


def silhouette(person: np.ndarray, border: int = 8, smooth: int = 7, min_len: float = 40.0,
               edge: np.ndarray | None = None) -> list[Stroke]:
    """배경 분리 마스크의 바깥 윤곽(머리 실루엣·어깨). 크롭 테두리와 사진 끝(edge, 크롭이 사진을 넘는 곳)에 붙은 부분은 뺀다."""
    m = person.astype(np.uint8) * 255
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs:
        return []
    c = max(cs, key=cv2.contourArea).reshape(-1, 2).astype(float)
    if smooth > 1 and len(c) > smooth:  # 닫힌 곡선 이동평균
        k = np.ones(smooth) / smooth
        c = np.stack([np.convolve(np.r_[c[-smooth:, i], c[:, i], c[:smooth, i]], k, "same")[smooth:-smooth]
                      for i in range(2)], 1)
    h, w = person.shape
    ok = (c[:, 0] > border) & (c[:, 0] < w - 1 - border) & (c[:, 1] > border) & (c[:, 1] < h - 1 - border)
    if edge is not None:
        xi = np.clip(c[:, 0].astype(int), 0, w - 1)
        yi = np.clip(c[:, 1].astype(int), 0, h - 1)
        ok &= ~edge[yi, xi]
    out, seg = [], []
    for pt, good in zip(c, ok):
        if good:
            seg.append(pt)
        elif seg:
            out.append(np.array(seg)); seg = []
    if seg:
        if out and ok[0]:  # 처음과 끝이 이어진 경우
            out[0] = np.vstack([np.array(seg), out[0]])
        else:
            out.append(np.array(seg))
    strokes = []
    for pts in out:
        pts = simplify(pts, 1.0)
        st = Stroke(pts, np.full(len(pts), 2.5), source="silhouette")
        if st.length() >= min_len:
            strokes.append(st)
    return strokes


def make_strokes(mode: str, mask: np.ndarray, lm: np.ndarray, min_len_px: float = 12.0,
                 outer_min_len_px: float = 30.0, person: np.ndarray | None = None,
                 edge: np.ndarray | None = None) -> list[Stroke]:
    """mode: lines(선화 획) | hybrid(부위는 랜드마크, 나머지는 선화) | landmarks(기존 방식)."""
    if mode == "landmarks":
        return order_strokes(FaceParts.strokes(lm))
    lines = mask_to_strokes(mask, min_len_px=min_len_px, source="line")
    # 얼굴 밖(머리카락 안쪽 결, 옷 무늬)의 짧은 획은 버린다
    oval = max(chain(PARTS["face_oval"]), key=len)
    face = np.zeros(mask.shape, np.uint8)
    cv2.fillPoly(face, [lm[oval].astype(np.int32)], 255)
    face = cv2.dilate(face, np.ones((9, 9), np.uint8))
    h, w = face.shape

    def inside(s, m):
        xi = np.clip(s.pts[:, 0].astype(int), 0, w - 1)
        yi = np.clip(s.pts[:, 1].astype(int), 0, h - 1)
        return (m[yi, xi] > 0).mean()

    lines = [s for s in lines if s.length() >= outer_min_len_px or inside(s, face) >= 0.5]
    if mode == "lines":
        return lines
    fm = FaceParts.feature_mask(lm, mask.shape)
    jaw = FaceParts.jaw(lm)
    dup = np.zeros_like(fm)  # 랜드마크 턱선·실루엣과 겹치는 선화는 길이와 상관없이 중복
    cv2.polylines(dup, [jaw.pts.astype(np.int32)], False, 255, 13)
    sil = silhouette(person, edge=edge) if person is not None and person.any() else []
    for st in sil:
        cv2.polylines(dup, [st.pts.astype(np.int32)], False, 255, 11)
    # 부위 안 짧은 선화 획만 버린다. 긴 획(안경테 등)은 부위를 지나가도 남긴다
    keep = [s for s in lines if inside(s, dup) < 0.5 and (inside(s, fm) < 0.5 or s.length() >= 60)]
    feats = FaceParts.strokes(lm, parts=("left_eye", "right_eye", "left_brow", "right_brow", "lips"))
    return order_strokes(keep + feats + FaceParts.pupils(lm) + [jaw, FaceParts.nose_base(lm)] + sil)
