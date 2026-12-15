"""프레임 한 장 → 얼굴 중심 크롭 + 선 마스크 + 랜드마크(크롭 좌표). 카메라와 분리해 사진으로도 시험 가능."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

from details import HI_K, clothes_lines, small_marks
from landmarks import PARTS, FaceParts, chain
from lineart import clean, xdog_response
from parts import PARTS_MODEL, part_strokes
from vectorize import Stroke, mask_to_strokes, order_strokes, simplify

_pool = ThreadPoolExecutor(3, thread_name_prefix="portrait")   # 서로 기다릴 필요 없는 단계용
SEG_MODEL = Path(__file__).parent / "models" / "selfie_segmenter.tflite"


@dataclass
class Params:
    size: int = 384           # 크롭 한 변(px) = 선화 해상도
    zoom: float = 1.75        # 크롭 한 변 / 얼굴 높이 (작을수록 얼굴이 크게). 머리가 크면 zoom_max까지 자동으로 넓힘
    zoom_max: float = 2.3
    box_alpha: float = 0.2    # 크롭 위치 평활(작을수록 덜 흔들림)
    lm_alpha: float = 0.5     # 랜드마크 평활
    line_alpha: float = 0.5   # 선 응답 프레임 평균(깜빡임 감소)
    thresh: float = 0.5       # XDoG 임계값(클수록 선이 많아짐). ink>0이면 자동으로 정해짐
    ink: float = 0.15         # 자동 임계값: 사람 영역 중 선 비율 목표(웹캠 7장 실측 0.14~0.16에서 정함). 0이면 끔
    sigma: float = 0.9        # XDoG 크기(클수록 굵고 단순)
    remove_bg: bool = True
    eye_size: int = 2         # 눈 크기 1 사진 그대로 · 2 보통(기본) · 3 크게 (parts.EYE_SIZE)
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
        # 부위 구분 모델은 선택: 없으면 예전 '혼합'(선화 + 실루엣)으로 그린다
        self.multi = None
        if PARTS_MODEL.exists():
            self.multi = vision.ImageSegmenter.create_from_options(vision.ImageSegmenterOptions(
                base_options=BaseOptions(model_asset_path=str(PARTS_MODEL)), running_mode=mode,
                output_confidence_masks=True))
        self.conf = None   # 평활된 부위 확률(크롭 좌표)
        self.box = None    # (cx, cy, side) 평활된 크롭 상자
        self.lm = None     # 평활된 랜드마크(원본 좌표)
        self.resp = None   # 평활된 XDoG 응답(크롭 좌표)
        self._ts = 0

    def forget(self):
        """앞 사진에서 남은 얼굴 정보를 지운다."""
        self.box = self.lm = self.resp = self.conf = None
        self.face.shapes = {}

    def _ts_next(self, ts_ms: int | None) -> int:
        ts = self._ts + 33 if ts_ms is None else max(ts_ms, self._ts + 1)
        self._ts = ts
        return ts

    def _person_mask(self, bgr, ts) -> np.ndarray:
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        r = self.seg.segment_for_video(img, ts) if self.video else self.seg.segment(img)
        return r.confidence_masks[0].numpy_view().astype(np.float32).squeeze()

    def _parts(self, crop, ts) -> np.ndarray | None:
        """크롭의 부위 확률 (6, H, W). 얼굴 둘레만 넣어 256 px 모델의 해상도를 얼굴에 쓴다."""
        if self.multi is None:
            return None
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(crop, cv2.COLOR_BGR2RGB))
        r = self.multi.segment_for_video(img, ts) if self.video else self.multi.segment(img)
        c = np.stack([m.numpy_view().squeeze() for m in r.confidence_masks]).astype(np.float32)
        a = self.p.line_alpha
        self.conf = c if self.conf is None or not self.video or self.conf.shape != c.shape else (1 - a) * self.conf + a * c
        return self.conf

    def _hires(self, bgr, box) -> np.ndarray:
        """같은 자리를 원본 화질로 자른 크롭 (한 변 size × HI_K). 작은 특징을 찾는 데 쓴다."""
        cx, cy, side = box
        n = self.p.size * HI_K
        s = n / side
        return cv2.warpAffine(bgr, np.array([[s, 0, n / 2 - s * cx], [0, s, n / 2 - s * cy]], np.float32), (n, n),
                              flags=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)

    def enrich(self, r: dict) -> dict:
        """무거운 나머지(부위 확률·원본 화질 크롭)를 채운다. 실시간 창은 화면이 안 끊기게 이 부분만 다른 스레드에서 부른다."""
        bgr, box, ts = r.pop("_rest")
        hi = _pool.submit(self._hires, bgr, box)
        r["parts"] = self._parts(r["crop"], ts)
        r["hi"] = hi.result()
        return r

    def process(self, bgr: np.ndarray, ts_ms: int | None = None, full: bool = True) -> dict | None:
        """full=False면 enrich()를 나중에 부른다."""
        p = self.p
        ts = self._ts_next(ts_ms)
        person = _pool.submit(self._person_mask, bgr, ts) if p.remove_bg else None      # 얼굴 찾기와 동시에
        lm = self.face.landmarks(bgr, ts)
        pm_full = person.result() if person else None          # 얼굴이 없어도 끝나기를 기다림 (다음 장과 겹치지 않게)
        if lm is None:
            return None
        self.lm = lm if self.lm is None or not self.video else (1 - p.lm_alpha) * self.lm + p.lm_alpha * lm
        lm = self.lm
        x0, y0 = lm.min(0)
        x1, y1 = lm.max(0)
        fh = y1 - y0
        target = np.array([(x0 + x1) / 2, (y0 + y1) / 2 - 0.12 * fh, p.zoom * fh])  # 머리카락 들어오게 살짝 위로
        if pm_full is not None:
            target[2] = fh * np.clip(head_span(pm_full > 0.5, target, x1 - x0, y1) / fh, p.zoom, max(p.zoom, p.zoom_max))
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
            pm = cv2.warpAffine(pm_full, M, (p.size, p.size), borderValue=0)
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
        out = {"crop": crop, "src": src, "mask": mask, "lm": lm_c, "person": sil_mask, "edge": edge,
                "shapes": self.face.shapes, "eye": p.eye_size,
                "face_px": float(x1 - x0), "_rest": (bgr, (cx, cy, side), ts)}
        return self.enrich(out) if full else out


def head_span(person: np.ndarray, center: np.ndarray, face_w: float, chin_y: float) -> float:
    """머리(턱 위 사람 영역)가 다 들어오는 크롭 한 변. center = 크롭 중심 (x, y, ...)."""
    h, w = person.shape
    x0, x1 = int(max(0, center[0] - 1.3 * face_w)), int(min(w, center[0] + 1.3 * face_w))
    ys, xs = np.nonzero(person[:int(np.clip(chin_y, 1, h)), x0:x1])
    if not len(ys):
        return 0.0
    top = np.quantile(ys, 0.002)                               # 튀는 점 몇 개는 무시
    side = np.quantile(np.abs(xs + x0 - center[0]), 0.998)
    return 2 * 1.06 * float(max(center[1] - top, side))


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
                 edge: np.ndarray | None = None, extra: dict | None = None) -> list[Stroke]:
    """mode: lines(선화 획) | hybrid(부위는 랜드마크, 나머지는 부위 경계) | landmarks(기존 방식).
    extra: process() 결과 전체 — 부위 확률·사진으로 머리카락·귀·점·주름 등을 그린다. 부위 확률이 없으면 나머지를 선화 + 실루엣으로 그린다."""
    if mode == "hybrid" and extra is not None and extra.get("parts") is not None:
        sil = silhouette(person, edge=edge) if person is not None and person.any() else []
        marks = _pool.submit(small_marks, extra, lm)
        st = part_strokes(extra["parts"], lm, edge, sil, cv2.cvtColor(extra["crop"], cv2.COLOR_BGR2GRAY),
                          extra.get("eye", 2), None if extra.get("hi") is None else cv2.cvtColor(extra["hi"], cv2.COLOR_BGR2GRAY))
        fw = float(np.linalg.norm(lm[454] - lm[234]))
        st += clothes_lines(mask, extra["parts"].argmax(0), extra["edge"], st, fw)
        return order_strokes(st + marks.result())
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
