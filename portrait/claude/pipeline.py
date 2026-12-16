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
import headwear
import photoline
from parts import BROWS, EYES, HAIR, LIP_LOW, LIP_TOP, PARTS_MODEL, OTHER, features, glasses, part_strokes, irises, open_lids, scale_eyes, tidy, with_bridge, zoom_eyes, zoom_lids
from parts import _at, _near, _runs, _stroke, curve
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
    detail: int = 2           # 선화(lineart) 자세함 1~3 (photoline.DETAIL)
    fill: int = 2             # 붓펜 초상화(brush)의 머리: 1 테두리만 · 2 결이 보이게 · 3 촘촘히 (portrait_ink.FILL)
    eye_size: int = 3         # 눈 크기 1~5, 3 보통(기본) (parts.EYE_SIZE, ink는 parts.EYE_ZOOM)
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
        self.tall = None   # 머리 장식 꼭대기 높이 ((턱 − 꼭대기) / 얼굴 높이). 있으면 크롭을 위로 넓힘
        self._hat_miss = 0
        self._ts = 0

    def forget(self):
        """앞 사진에서 남은 얼굴 정보를 지운다."""
        self.box = self.lm = self.resp = self.conf = self.tall = None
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
        bgr, box, ts, pm, M, lm = r.pop("_rest")
        hi = _pool.submit(self._hires, bgr, box)
        r["parts"] = self._parts(r["crop"], ts)
        r["hi"] = hi.result()
        r["hat"] = self._headwear(r, bgr, pm, M, lm)
        return r

    def _headwear(self, r, bgr, pm, M, lm) -> np.ndarray | None:
        """머리띠 위로 솟은 장식(토끼 귀)을 원본 사진에서 찾아 크롭 좌표로. 꼭대기 높이는 다음 크롭을 넓히는 데 쓴다."""
        hat = None
        if pm is not None and r["parts"] is not None:
            cat, _, band = tidy(r["parts"].argmax(0), r["lm"], float(np.linalg.norm(r["lm"][454] - r["lm"][234])))
            if band.any():
                back = lambda m: cv2.warpAffine(m.astype(np.uint8), M, bgr.shape[1::-1],
                                                flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP) > 0
                hat = headwear.find(bgr, lm, back(band), back((cat == HAIR) & ~band), pm)
        if hat is None:
            self._hat_miss += 1
            if self._hat_miss > 8 or not self.video:           # 실시간: 몇 장 놓쳐도 크롭이 들썩이지 않게
                self.tall = None
            return None
        self._hat_miss = 0
        chin = lm[:, 1].max()
        tall = float((chin - np.nonzero(hat.any(1))[0][0]) / np.ptp(lm[:, 1]))
        self.tall = tall if self.tall is None or not self.video else 0.8 * self.tall + 0.2 * tall
        return cv2.warpAffine(hat.astype(np.uint8) * 255, M, (self.p.size,) * 2) > 127

    def process(self, bgr: np.ndarray, ts_ms: int | None = None, full: bool = True) -> dict | None:
        """full=False면 enrich()를 나중에 부른다."""
        if not self.video:
            self.tall = None
        r = self._process(bgr, ts_ms, full)
        if r is not None and full and not self.video and self.tall:    # 사진: 장식이 잘렸으면 넓혀서 한 번 더
            cy, side = self.box[1:]
            if self.lm[:, 1].max() - self.tall * np.ptp(self.lm[:, 1]) < cy - 0.49 * side:
                r = self._process(bgr, ts_ms, full)
        return r

    def _process(self, bgr: np.ndarray, ts_ms: int | None, full: bool) -> dict | None:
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
        if self.tall:                                          # 머리 장식 꼭대기 ~ 턱 아래 목 조금
            need = (self.tall + 0.22) * fh * 1.04
            if y1 - self.tall * fh < target[1] - 0.49 * target[2]:
                side = max(need, 0.95 * target[2])
                target = np.array([target[0], y1 + 0.22 * fh - side / 2, side])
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
                "shapes": self.face.shapes, "eye": p.eye_size, "detail": p.detail, "fill": p.fill,
                "face_px": float(x1 - x0), "_rest": (bgr, (cx, cy, side), ts, pm_full, M, lm)}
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


def face_lineart(r: dict, lm: np.ndarray) -> list[Stroke]:
    """얼굴 사진의 선화: 눈·눈썹만 랜드마크 획(작아서 사진선으로는 끊김), 나머지는 모두 사진에서 딴 선."""
    n = r["crop"].shape[0]
    fw = float(np.linalg.norm(lm[454] - lm[234]))
    gray = cv2.cvtColor(r["crop"], cv2.COLOR_BGR2GRAY)
    hi = cv2.cvtColor(r["hi"], cv2.COLOR_BGR2GRAY)
    keep = [s for s in features(lm, gray, r.get("eye", 3), hi, HI_K) if s.source in ("lm:eye", "lm:iris", "lm:brow")]
    specs, cover = False, np.zeros((n, n), bool)
    if r.get("parts") is not None:
        cat = r["parts"].argmax(0)
        specs = bool(glasses(cat, r["parts"][OTHER], lm, gray))
        cover = cat == HAIR
    fixed = []
    for s in keep:
        if s.source == "lm:eye":
            s.width = np.clip(0.8 * s.width, 1.0, 2.0)
        if s.source == "lm:brow":                              # 앞머리에 가린 눈썹은 뺌
            s.width = np.clip(0.8 * s.width, 1.0, 2.4)
            xy = s.pts.round().astype(int).clip(0, n - 1)
            if cover[xy[:, 1], xy[:, 0]].mean() > 0.4:
                continue
        fixed.append(s)
    ban = np.zeros((n, n), np.uint8)
    big = scale_eyes(lm, r.get("eye", 3))
    hull = lambda ids: cv2.convexHull(np.vstack([lm[ids], big[ids]]).round().astype(np.int32))
    for (a, b), (c, d) in zip(EYES, BROWS):
        # 안경을 쓰면 테가 눈과 눈썹 사이를 지나므로 눈만 막는다
        for ids in ([a + b] if specs else [a + b + c + d]):
            cv2.fillConvexPoly(ban, hull(ids), 1)
    ban = cv2.dilate(ban, np.ones((int(0.05 * fw) | 1,) * 2, np.uint8)) > 0
    oval = np.zeros((n, n), np.uint8)
    cv2.fillPoly(oval, [lm[max(chain(PARTS["face_oval"]), key=len)].round().astype(np.int32)], 1)
    person = r["person"] if r.get("hat") is None else r["person"] | r["hat"]
    moles = [s for s in small_marks(r, lm) if s.source == "img:mole"] if r.get("parts") is not None else []
    return photoline.lineart(r["hi"], person, r.get("detail", 2), 1 + cv2.GaussianBlur(oval.astype(np.float32), (0, 0), 4),
                             r["edge"], fixed + moles, ban & ~(cover & ~cv2.erode(ban.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)))


MIN_LEN = 12.0             # 3 mm보다 짧은 획은 로봇 쪽에서 버린다 (hmi/portrait.py MIN_STROKE_MM)
# 먹 그림에서 부위 획(뼈대)의 굵기 배율. 눈·입보다 무겁지 않게
BONE = {"seg:hair": 0.7, "seg:jaw": 0.7, "seg:ear": 0.65, "seg:hair_flow": 0.6, "seg:glasses": 0.85, "seg:band": 0.7}


def _split(s: Stroke, hit: np.ndarray, min_len: float) -> list[Stroke]:
    """hit 위를 지나는 부분을 잘라 낸 나머지 획 (굵기 유지)."""
    u = np.r_[0, np.cumsum(np.linalg.norm(np.diff(s.pts, axis=0), axis=1))]
    if u[-1] < 1:
        return []
    d = np.linspace(0, u[-1], int(u[-1]) + 2)
    q = np.stack([np.interp(d, u, s.pts[:, k]) for k in range(2)] + [np.interp(d, u, s.width)], 1)
    xy = q[:, :2].round().astype(int).clip(0, np.array(hit.shape)[::-1] - 1)
    ok = ~hit[xy[:, 1], xy[:, 0]]
    cut = np.flatnonzero(np.diff(ok.astype(int))) + 1
    out = []
    for part, o in zip(np.split(q, cut), np.split(ok, cut)):
        if o[0] and len(part) >= max(min_len, 3):
            p = simplify(part[:, :2], 0.5)
            w = part[[np.linalg.norm(part[:, :2] - a, axis=1).argmin() for a in p], 2]
            out.append(Stroke(p, w, s.source))
    return out


def face_ink(r: dict, lm: np.ndarray, bones: list[Stroke]) -> list[Stroke]:
    """얼굴 사진의 먹 그림. 뼈대(턱·머리 윤곽·귀·안경·코)는 부위 획 bones를 가늘게, 눈은 사진선 마스크, 입은 선화,
    머릿결은 사진에 보이는 결을 먼저 쓰고 빈 곳만 부위 획으로 채운다.
    사진선만으로는 턱처럼 양쪽 밝기가 같은 윤곽과 앞머리가 안 나온다 (12/16 웹캠 녹화 85장에서 확인)."""
    n = r["crop"].shape[0]
    fw = float(np.linalg.norm(lm[454] - lm[234]))
    ell = lambda k: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(k * fw) | 1,) * 2)
    zone = lambda ids, k: cv2.dilate(cv2.fillConvexPoly(np.zeros((n, n), np.uint8), cv2.convexHull(ids.round().astype(np.int32)), 1), ell(k)) > 0
    lids = zoom_lids(lm, r.get("eye", 3))
    iris = irises(open_lids(lids))                             # 눈동자: 안경 반사·저화질에서 마스크가 깨져 부위 획으로
    eyes = np.any([zone(lids[a + b], 0.05) for a, b in EYES], 0)
    mouth = zone(lm[LIP_TOP + LIP_LOW], 0.08)
    cat = r["parts"].argmax(0) if r.get("parts") is not None else np.zeros((n, n), int)
    oval = np.zeros((n, n), np.uint8)
    cv2.fillPoly(oval, [lm[max(chain(PARTS["face_oval"]), key=len)].round().astype(np.int32)], 1)
    oval[cat == HAIR] = 0                                      # 이마를 덮은 앞머리는 얼굴로 치지 않음 (검게 메우면 얼룩)
    person = r["person"] if r.get("hat") is None else r["person"] | r["hat"]
    hi = zoom_eyes(r["hi"], lm * HI_K + (HI_K - 1) / 2, r.get("eye", 3))
    photo = photoline.ink(hi, person, r.get("detail", 2), 1 + cv2.GaussianBlur(oval.astype(np.float32), (0, 0), 4),
                          r["edge"], cv2.erode(oval, ell(0.14)) > 0, mouth)

    base, flow, lips = [], [], []
    for s in bones:
        if s.source == "lm:lips":
            lips.append(s)
        if s.source.startswith("lm:") and s.source not in ("lm:nose", "lm:bridge", "lm:brow") or s.source == "img:lip_shadow":
            continue                                           # 눈·입은 사진에서
        if s.source != "img:mole":
            s.width = np.clip(BONE.get(s.source, 0.8) * s.width, 1.0, 2.0)
        (flow if s.source == "seg:hair_flow" else base).append(s)
    near = lambda st, px: _near((n, n), st, px)
    specs = [s for s in base if s.source == "seg:glasses"]
    taken = (near(base, 13) & ~eyes) | near(specs, int(0.12 * fw) | 1)
    ball = np.zeros((n, n), np.uint8)
    for s in iris:
        cv2.fillConvexPoly(ball, cv2.convexHull(s.pts.round().astype(np.int32)), 1)
        cv2.polylines(ball, [s.pts.round().astype(np.int32)], False, 1, 5)
    lidz = np.any([zone(lids[a + b], 0.02) for a, b in EYES], 0)
    inner = cv2.erode(oval, ell(0.05)) > 0
    out = []
    for s in photo:
        x, y = s.pts.mean(0).round().astype(int).clip(0, n - 1)
        if eyes[y, x]:
            out += _split(s, (ball > 0) | near(specs, 7) | ~lidz, 6)      # 눈꺼풀 바로 밖의 짧은 선은 대개 렌즈 반사
        elif mouth[y, x]:
            if s.length() >= 0.1 * fw:
                out.append(s)
        elif not inner[y, x]:                                  # 머리·옷: 뼈대와 겹치지 않는 긴 선만
            out += _split(s, taken, 0.16 * fw)
    lash = []                                                  # 사진선이 놓친 위 눈꺼풀 (안경 반사·먼 쪽 눈)
    for up, _ in EYES:
        c = curve(lids[up])
        miss = ~_at(near(out, 7), c)
        lash += [_stroke(q, 1.6, "lm:eye", 0.3) for q in _runs(c, miss, 0.15 * len(c), closed=False)]
    at_mouth = [s for s in out if mouth[tuple(s.pts.mean(0).astype(int).clip(0, n - 1)[::-1])]]
    if len(at_mouth) > 5:                                      # 크게 벌린 입: 이·입술 주름까지 나와 겹치므로 부위 획만
        out = [s for s in out if not any(s is q for q in at_mouth)]
        at_mouth = []
    said = near(at_mouth, 9)
    for s in lips:                                             # 사진선에 없는 입술선(주로 아랫입술)은 부위 획으로
        s.width = np.clip(0.75 * s.width, 1.0, 1.4)
        lash += _split(s, said, 0.09 * fw)
    hair = near([s for s in out if s.source in ("ink", "edge", "line")], int(0.11 * fw) | 1)
    flow = [q for s in flow for q in _split(s, hair, 0.14 * fw)]
    done = []
    for s in base + flow + out + lash + iris:
        if s.source != "img:mole" and s.length() < MIN_LEN:
            gap = float(np.linalg.norm(s.pts[-1] - s.pts[0]))
            if gap < 4.4 or not eyes[tuple(s.pts.mean(0).astype(int).clip(0, n - 1)[::-1])]:
                continue
            k = int(np.ceil(MIN_LEN / gap)) + 1                # 눈꺼풀 조각은 왕복해서 살린다 (변 1.1 mm 이상)
            s = Stroke(np.array([s.pts[[0, -1][i % 2]] for i in range(k)]), np.full(k, float(s.width.mean())), s.source)
        done.append(s)
    return done


def make_strokes(mode: str, mask: np.ndarray, lm: np.ndarray, min_len_px: float = 12.0,
                 outer_min_len_px: float = 30.0, person: np.ndarray | None = None,
                 edge: np.ndarray | None = None, extra: dict | None = None) -> list[Stroke]:
    """mode: brush(신경망 붓펜 초상화, portrait_ink.py) | ink(사진선 마스크를 굵기 그대로) | lineart(사진 윤곽을 딴 선화, photoline.py) | lines(선화 획) | hybrid(부위는 랜드마크, 나머지는 부위 경계) | landmarks(기존 방식).
    extra: process() 결과 전체 — 부위 확률·사진으로 머리카락·귀·점·주름 등을 그린다. 부위 확률이 없으면 나머지를 선화 + 실루엣으로 그린다."""
    if mode == "brush" and extra is not None and extra.get("hi") is not None:
        import portrait_ink                                    # 모델이 커서 쓸 때만 연다
        return order_strokes(portrait_ink.draw(portrait_ink.shared(), extra, extra.get("fill", 2), extra.get("eye", 3)))
    if mode == "ink" and extra is not None and extra.get("hi") is not None:
        bones = make_strokes("hybrid", mask, lm, min_len_px, outer_min_len_px, person, edge, extra)
        return order_strokes(face_ink(extra, lm, [Stroke(b.pts, b.width.copy(), b.source) for b in bones]))
    if mode == "lineart" and extra is not None and extra.get("hi") is not None:
        return order_strokes(with_bridge(face_lineart(extra, lm), lm, cv2.cvtColor(extra["crop"], cv2.COLOR_BGR2GRAY)))
    if mode == "hybrid" and extra is not None and extra.get("parts") is not None:
        sil = silhouette(person, edge=edge) if person is not None and person.any() else []
        marks = _pool.submit(small_marks, extra, lm)
        st = part_strokes(extra["parts"], lm, edge, sil, cv2.cvtColor(extra["crop"], cv2.COLOR_BGR2GRAY),
                          extra.get("eye", 3), None if extra.get("hi") is None else cv2.cvtColor(extra["hi"], cv2.COLOR_BGR2GRAY),
                          extra.get("hat"), extra["crop"])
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
