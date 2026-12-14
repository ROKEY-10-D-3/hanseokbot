"""고품질 캐리커처 엔진 (로봇 제약 없음).

프레임 → 얼굴 추적·크롭 → 배경 제거 → 캐리커처 변형(머리·눈 과장) → 신경망 선화(GPU)
→ 마감 렌더(종이 질감, 선택적 담채). 실시간 미리보기와 고해상도 저장을 같은 경로로 처리한다.

신경망: Informative Drawings (Chan, Durand, Isola, CVPR 2022), 공식 저장소 model.py의 Generator 그대로.
가중치: 공식 README의 model.zip → models/informative/<style>/netG_A_latest.pth
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

HERE = Path(__file__).parent
MODELS = HERE / "models"
STYLES = ("contour_style", "anime_style", "opensketch_style")


# ---------------------------------------------------------------- 신경망 선화
def _generator(n_blocks: int = 3):
    import torch.nn as nn

    norm = nn.InstanceNorm2d

    class ResidualBlock(nn.Module):
        def __init__(self, c):
            super().__init__()
            self.conv_block = nn.Sequential(nn.ReflectionPad2d(1), nn.Conv2d(c, c, 3), norm(c), nn.ReLU(inplace=True),
                                            nn.ReflectionPad2d(1), nn.Conv2d(c, c, 3), norm(c))

        def forward(self, x):
            return x + self.conv_block(x)

    class Generator(nn.Module):
        def __init__(self):
            super().__init__()
            self.model0 = nn.Sequential(nn.ReflectionPad2d(3), nn.Conv2d(3, 64, 7), norm(64), nn.ReLU(inplace=True))
            m1, c = [], 64
            for _ in range(2):
                m1 += [nn.Conv2d(c, c * 2, 3, stride=2, padding=1), norm(c * 2), nn.ReLU(inplace=True)]
                c *= 2
            self.model1 = nn.Sequential(*m1)
            self.model2 = nn.Sequential(*[ResidualBlock(c) for _ in range(n_blocks)])
            m3 = []
            for _ in range(2):
                m3 += [nn.ConvTranspose2d(c, c // 2, 3, stride=2, padding=1, output_padding=1), norm(c // 2),
                       nn.ReLU(inplace=True)]
                c //= 2
            self.model3 = nn.Sequential(*m3)
            self.model4 = nn.Sequential(nn.ReflectionPad2d(3), nn.Conv2d(64, 1, 7), nn.Sigmoid())

        def forward(self, x):
            return self.model4(self.model3(self.model2(self.model1(self.model0(x)))))

    return Generator()


class LineNet:
    """스타일별 생성기를 GPU에 올려 두고 바로 바꿔 쓴다."""

    def __init__(self, styles=STYLES):
        import torch
        self.torch = torch
        self.dev = "cuda" if torch.cuda.is_available() else "cpu"
        self.nets = {}
        for s in styles:
            w = MODELS / "informative" / s / "netG_A_latest.pth"
            if not w.exists():
                continue
            net = _generator()
            net.load_state_dict(torch.load(str(w), map_location="cpu", weights_only=True), strict=True)
            net.to(self.dev).eval()
            if self.dev == "cuda":
                net.half()
            self.nets[s] = net
        if not self.nets:
            raise SystemExit(f"가중치 없음: {MODELS / 'informative'} (README의 준비 절차 참고)")

    def __call__(self, rgb: np.ndarray, style: str) -> np.ndarray:
        """rgb uint8 (H,W,3), H·W는 4의 배수 → 선 이미지 float (H,W), 1=흰 바탕."""
        torch = self.torch
        net = self.nets.get(style) or next(iter(self.nets.values()))
        x = torch.from_numpy(rgb).to(self.dev).permute(2, 0, 1)[None].float() / 255.0
        if self.dev == "cuda":
            x = x.half()
        with torch.inference_mode():
            y = net(x)[0, 0].float().cpu().numpy()
        return y


# ---------------------------------------------------------------- 캐리커처 변형
def bulge_maps(shape, bulges):
    """여러 볼록 렌즈 변형을 한 번의 remap으로 합친다. bulges: [(cx, cy, R, s)], s>0 확대.
    출력 픽셀 p는 c + (p-c)·(1 - s·(1-(d/R)²)²)에서 가져온다(경계에서 연속)."""
    h, w = shape[:2]
    X, Y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    mx, my = X.copy(), Y.copy()
    for cx, cy, R, s in bulges:  # 순서대로 합성: 앞 변형의 결과 좌표에 다음 변형 적용
        dx, dy = mx - cx, my - cy
        d2 = (dx * dx + dy * dy) / (R * R)
        f = np.where(d2 < 1, 1 - s * (1 - d2) ** 2, 1).astype(np.float32)  # s<0이면 f>1 → 축소
        mx, my = cx + dx * f, cy + dy * f
    return mx.astype(np.float32), my.astype(np.float32)


def caricature_bulges(lm: np.ndarray, amount: float):
    """랜드마크(크롭 좌표) → 머리 크게, 눈 크게, 입 살짝. amount 0=원본."""
    if amount <= 0:
        return []
    face_h = lm[152, 1] - lm[10, 1]            # 이마(10)~턱(152)
    head_c = (lm[10] + lm[152]) / 2 - [0, 0.15 * face_h]
    le, re = lm[[33, 133]].mean(0), lm[[362, 263]].mean(0)   # 눈 양끝 평균
    eye_w = np.linalg.norm(lm[33] - lm[133])
    mouth = lm[[13, 14]].mean(0)
    a = amount
    return [
        (*(lm[152] + [0, 1.7 * face_h]), 1.25 * face_h, -0.40 * a),  # 몸 작게(음수=축소), 얼굴에 닿지 않게
        (*head_c, 1.45 * face_h, 0.42 * a),     # 큰 머리
        # 눈 확대는 뺐다: 사진 변형으로 키우면 어두운 눈두덩까지 커져 무섭게 보임(실사용 피드백)
        (*mouth, 1.4 * eye_w, 0.08 * a),        # 입 살짝
    ]


# ---------------------------------------------------------------- 마감
def paper_texture(h, w, seed=7):
    rng = np.random.default_rng(seed)
    n = rng.normal(0, 1, (h // 2 + 1, w // 2 + 1)).astype(np.float32)
    n = cv2.resize(cv2.GaussianBlur(n, (0, 0), 1.2), (w, h))
    fib = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), 0.6)
    t = 0.975 + 0.012 * n + 0.006 * fib
    return np.clip(t, 0.9, 1.0)[..., None] * np.array([1.0, 0.985, 0.955], np.float32)  # 따뜻한 미색 종이


_RNG = np.random.default_rng(3)
_NOISE = {}


def _noise(h, w, scale):
    k = (h, w, scale)
    if k not in _NOISE:
        n = _RNG.normal(0, 1, (max(2, h // scale), max(2, w // scale))).astype(np.float32)
        n = cv2.resize(cv2.GaussianBlur(n, (0, 0), 1), (w, h), interpolation=cv2.INTER_CUBIC)
        _NOISE[k] = n / (n.std() + 1e-6)
    return _NOISE[k]


def watercolor(rgb: np.ndarray, person: np.ndarray, amount: float = 1.0) -> np.ndarray:
    """사진 → 수채 물감 농도(0=종이, 1=진한 물감), RGB별. 종이에 곱하는 방식(out = paper·(1-D)).
    색 보정(자동 레벨) → 뭉친 붓 색 → 옅게 → 가장자리 진하게(물감 고임) → 종이 입자 → 번진 경계."""
    h, w = rgb.shape[:2]
    c = rgb.astype(np.float32) / 255
    pm = person > 0.5
    if pm.any():  # 웹캠의 칙칙한 색을 사람 영역 기준으로 펴기
        lo = np.percentile(c[pm], 2, axis=0)
        hi = np.percentile(c[pm], 98, axis=0)
        c = np.clip((c - lo) / np.maximum(hi - lo, 1e-3), 0, 1)
    small = cv2.resize(c, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
    for _ in range(2):
        small = cv2.bilateralFilter(small, 7, 0.15, 5)
    c = cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)          # 큰 붓 터치
    lab = cv2.cvtColor(np.clip(c, 0, 1), cv2.COLOR_RGB2LAB)            # L 0..100
    L = lab[..., 0]
    hair = np.clip((35 - L) / 20, 0, 1)                                    # 어두운 곳 = 머리·옷
    lab[..., 0] = 88 + 8 * (L / 100) - 30 * hair                           # 피부는 아주 밝게, 머리만 먹빛
    lab[..., 1:] *= (1.25 * (1 - hair))[..., None]                         # 피부색은 살리고 머리는 무채
    c = np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB), 0, 1)
    D = 1 - c
    D = 0.6 * D + 0.4 * np.round(D * 6) / 6                                # 농도 몇 단계로 뭉침
    blur = cv2.GaussianBlur(D, (0, 0), 3)
    D = D + 0.9 * np.abs(D - blur)                                        # 경계에 물감 고임
    D = D * (0.95 + 0.05 * _noise(h, w, 2)[..., None]) * (0.9 + 0.1 * _noise(h, w, 32)[..., None])
    pe = cv2.erode(person.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(np.float32)
    m = cv2.GaussianBlur(pe, (0, 0), 6) + 0.12 * _noise(h, w, 16)
    m = np.clip((m - 0.5) / 0.2, 0, 1)[..., None]                        # 번진 듯 불규칙한 바깥선
    return np.clip(D * m * amount, 0, 0.9)


def warp_points(pts: np.ndarray, bulges) -> np.ndarray:
    """bulge_maps의 역방향(출력→입력) 변형을 점에 대해 거꾸로 풀어 변형 후 위치를 구한다(고정점 반복)."""
    out = pts.astype(np.float32).copy()
    for _ in range(8):
        mx, my = out[:, 0].copy(), out[:, 1].copy()
        for cx, cy, R, s in bulges:
            dx, dy = mx - cx, my - cy
            d2 = (dx * dx + dy * dy) / (R * R)
            f = np.where(d2 < 1, 1 - s * (1 - d2) ** 2, 1)
            mx, my = cx + dx * f, cy + dy * f
        out += pts - np.stack([mx, my], 1)  # 변형한 점이 원래 점에 오도록
    return out


def _lab_color(rgb01, mask, L, chroma=1.0):
    """mask 영역 사진색의 중앙값 색상을 밝기 L(0~100)로 다시 칠한 RGB 한 색."""
    sel = rgb01[mask > 0.5]
    if len(sel) < 30:
        return None
    lab = cv2.cvtColor(np.median(sel, 0).reshape(1, 1, 3).astype(np.float32), cv2.COLOR_RGB2LAB)[0, 0]
    lab = np.array([L, lab[1] * chroma, lab[2] * chroma], np.float32)
    return np.clip(cv2.cvtColor(lab.reshape(1, 1, 3), cv2.COLOR_LAB2RGB)[0, 0], 0, 1)


def illustrate(rgb: np.ndarray, cls: np.ndarray, person: np.ndarray, lm=None) -> np.ndarray:
    """부위별 평면 채색 + 부드러운 음영 → 물감 농도 D(0=종이).
    피부는 맑은 살구색, 머리는 먹 번짐, 옷은 낮은 채도. 사진의 그늘은 약하게만 쓴다."""
    h, w = rgb.shape[:2]
    c = rgb.astype(np.float32) / 255
    L = cv2.cvtColor(c, cv2.COLOR_RGB2LAB)[..., 0]
    hair, skin, cloth, other = [cls[..., i] for i in range(4)]
    soft = lambda m, sg=2.0: cv2.GaussianBlur(np.clip(m, 0, 1), (0, 0), sg)

    def shade(mask, k):  # 영역 평균보다 어두운 곳을 k만큼 진하게(큰 붓으로 뭉갠 그늘)
        sel = L[mask > 0.5]
        if len(sel) < 30:
            return np.zeros((h, w), np.float32)
        g = np.clip((np.median(sel) - L) / 35, 0, 1)
        g = cv2.GaussianBlur(cv2.resize(g, (w // 4, h // 4), interpolation=cv2.INTER_AREA), (0, 0), 2)
        return k * np.round(cv2.resize(g, (w, h)) * 3) / 3       # 3단계 명암

    D = np.zeros((h, w, 3), np.float32)
    for mask, Lv, chroma, k in ((skin, 90, 1.25, 0.22), (cloth, 72, 0.7, 0.25), (other, 80, 0.6, 0.1)):
        col = _lab_color(c, mask, Lv, chroma)
        if col is None:
            continue
        d = (1 - col)[None, None, :] * (1 + shade(mask, k * 4)[..., None])
        D += soft(mask)[..., None] * d
    # 머리: 먹 번짐(위쪽이 진하고 가장자리로 갈수록 옅게) + 사진 밝은 결은 하이라이트로
    hm = soft(hair, 1.5)
    hl = np.clip((L - np.median(L[hair > 0.5]) if (hair > 0.5).any() else L * 0) / 25, 0, 1) if (hair > 0.5).any() else 0
    hd = 0.62 - 0.3 * cv2.GaussianBlur(np.asarray(hl, np.float32) + np.zeros((h, w), np.float32), (0, 0), 2)
    D += (hm * hd)[..., None] * np.array([0.78, 0.78, 0.72], np.float32)
    if lm is not None and len(lm) >= 468:
        # 볼 홍조와 입술: 귀여운 캐리커처 느낌
        cheek = np.zeros((h, w), np.float32)
        r = 0.28 * np.linalg.norm(lm[33] - lm[263])
        for i in (205, 425):
            cv2.ellipse(cheek, tuple(int(v) for v in lm[i]), (int(r), int(r * 0.65)), 0, 0, 360, 1.0, -1)
        cheek = cv2.GaussianBlur(cheek, (0, 0), r * 0.5) * 0.18
        lips = np.zeros((h, w), np.float32)
        lip_idx = [61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146]
        cv2.fillPoly(lips, [lm[lip_idx].astype(np.int32)], 0.35)
        inner = [78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95]
        cv2.fillPoly(lips, [lm[inner].astype(np.int32)], 0.0)              # 벌린 입 속은 칠하지 않음
        lips = cv2.GaussianBlur(lips, (0, 0), 1.5)
        rose = np.array([0.05, 0.55, 0.45], np.float32)
        D += (cheek + lips)[..., None] * rose
    blur = cv2.GaussianBlur(D, (0, 0), 3)
    D = D + 0.8 * np.abs(D - blur)                                     # 경계 물감 고임
    D = D * (0.95 + 0.05 * _noise(h, w, 2)[..., None]) * (0.9 + 0.1 * _noise(h, w, 32)[..., None])
    pe = cv2.erode((person > 0.5).astype(np.uint8), np.ones((5, 5), np.uint8)).astype(np.float32)
    m = cv2.GaussianBlur(pe, (0, 0), 4) + 0.1 * _noise(h, w, 16)
    m = np.clip((m - 0.45) / 0.2, 0, 1)[..., None]
    return np.clip(D * m, 0, 0.92)


def finish(line: np.ndarray, rgb: np.ndarray, person: np.ndarray, paper: np.ndarray,
           wash: float = 0.0, ink=(0.10, 0.09, 0.12), gamma: float = 1.6, cls=None, lm=None) -> np.ndarray:
    """line(1=흰) → 종이에 먹선. wash>0이면 사진 색을 옅은 담채로 깐다. 반환 BGR uint8."""
    l = np.clip(line, 0, 1) ** gamma                      # 선을 진하게, 바탕은 유지
    ink_a = (1 - l)[..., None]
    out = paper.copy()
    if wash > 0:
        D = illustrate(rgb, cls, person, lm) if cls is not None else watercolor(rgb, person > 0.5)
        out = out * (1 - D * wash)
    out = out * (1 - ink_a) + np.array(ink, np.float32) * ink_a
    return cv2.cvtColor((np.clip(out, 0, 1) * 255).astype(np.uint8), cv2.COLOR_RGB2BGR)


_CLAHE = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(6, 6))


def normalize_light(rgb: np.ndarray, ref_mask: np.ndarray, target: float = 150.0) -> np.ndarray:
    """조명 보정: 얼굴(피부) 평균 밝기를 목표로 감마 + 국소 대비 복원(CLAHE 반만).
    밝은 조명에서 얼굴이 하얗게 날아가 선이 사라지는 문제, 어두울 때 뭉개지는 문제 둘 다 줄인다."""
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    L = lab[..., 0].astype(np.float32)
    sel = L[ref_mask > 0.5]
    mean = float(sel.mean()) if len(sel) > 200 else float(L.mean())
    g = np.clip(np.log(target / 255) / np.log(max(mean, 1) / 255), 0.6, 2.2)
    L = 255 * (L / 255) ** g
    eq = _CLAHE.apply(L.astype(np.uint8)).astype(np.float32)
    lab[..., 0] = np.clip(0.5 * L + 0.5 * eq, 0, 255).astype(np.uint8)
    return cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)


# ---------------------------------------------------------------- 파이프라인
@dataclass
class Settings:
    size: int = 512
    style: str = "mix"
    caricature: float = 0.8
    wash: float = 1.0
    zoom: float = 2.3
    temporal: float = 0.45      # 선 출력 프레임 평균(깜빡임 감소), 0=끔
    remove_bg: bool = True
    classes: bool = False       # 채색 없이도 머리·피부·옷 분할(cls)을 계산(구조선용)
    no_art: bool = False        # 완성 그림(art)을 만들지 않음(선만 쓰는 brushpen용, 프레임당 약 7 ms 절약)
    seg_every: int = 1          # 영상에서 다중 분할을 몇 프레임마다 돌릴지(1=매 프레임)


class Engine:
    def __init__(self, video: bool = True, net: LineNet | None = None):
        self.video = video
        mode = vision.RunningMode.VIDEO if video else vision.RunningMode.IMAGE
        self.face = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(MODELS / "face_landmarker.task")),
            running_mode=mode, num_faces=1))
        mk = lambda f: vision.ImageSegmenter.create_from_options(vision.ImageSegmenterOptions(
            base_options=BaseOptions(model_asset_path=str(MODELS / f)), running_mode=mode, output_confidence_masks=True))
        self.seg = mk("selfie_multiclass_256x256.tflite")   # 채색용: 머리·피부·옷 구분
        self.seg_fast = mk("selfie_segmenter.tflite")         # 채색 안 할 때: 사람/배경만
        self.net = net or LineNet()
        self.box = self.lm = self.prev = None
        self._ts = 0
        self._paper = {}

    def _paper_for(self, n):
        if n not in self._paper:
            self._paper[n] = paper_texture(n, n)
        return self._paper[n]

    def render(self, bgr: np.ndarray, st: Settings, ts_ms: int | None = None, still: bool = False):
        """still=True: 평활 없이 이 프레임만으로(저장용 고해상도)."""
        ts = self._ts + 33 if ts_ms is None else max(ts_ms, self._ts + 1)
        self._ts = ts
        rgb_full = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        ds = min(1.0, 640 / bgr.shape[1])   # MediaPipe는 절반 해상도로(속도 2배, 랜드마크는 정규화 좌표라 그대로)
        small = rgb_full if ds == 1.0 else cv2.resize(rgb_full, None, fx=ds, fy=ds, interpolation=cv2.INTER_AREA)
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(small))
        res = self.face.detect_for_video(img, ts) if self.video else self.face.detect(img)
        if not res.face_landmarks:
            return None
        h0, w0 = bgr.shape[:2]
        lm = np.array([(p.x * w0, p.y * h0) for p in res.face_landmarks[0]], np.float32)
        smooth = self.video and not still
        self.lm = lm if (self.lm is None or not smooth) else 0.5 * self.lm + 0.5 * lm
        lm = self.lm

        # 얼굴 중심 정사각 크롭(평활)
        x0, y0 = lm.min(0); x1, y1 = lm.max(0)
        fh = y1 - y0
        tgt = np.array([(x0 + x1) / 2, (y0 + y1) / 2 - 0.05 * fh, st.zoom * fh])
        if self.box is None or not smooth or np.abs(tgt[:2] - self.box[:2]).max() > 0.4 * self.box[2]:
            self.box = tgt
        else:
            self.box = 0.8 * self.box + 0.2 * tgt
        cx, cy, side = self.box
        N = st.size
        s = N / side
        M = np.float32([[s, 0, N / 2 - s * cx], [0, s, N / 2 - s * cy]])
        crop = cv2.warpAffine(rgb_full, M, (N, N), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT,
                              borderValue=(255, 255, 255))
        valid = cv2.warpAffine(np.ones((h0, w0), np.float32), M, (N, N), borderValue=0)
        lmc = lm * s + M[:, 2]

        if st.remove_bg:
            Ms = np.float32(np.hstack([M[:, :2] / ds, M[:, 2:]]))   # 축소 영상 좌표 → 크롭
        if st.remove_bg and st.wash <= 0 and not st.classes:
            seg = self.seg_fast
            r = seg.segment_for_video(img, ts) if self.video else seg.segment(img)
            pm = cv2.warpAffine(r.confidence_masks[0].numpy_view().astype(np.float32).squeeze(), Ms, (N, N),
                                flags=cv2.INTER_LINEAR, borderValue=0)
            pm = cv2.GaussianBlur(np.clip((pm - 0.3) / 0.4, 0, 1), (0, 0), 1.5)
            cls = None
        elif st.remove_bg:
            # 다중 분할은 느려서(라이브에서 가장 큰 비용) 영상에서는 seg_every 프레임마다 한 번만 돌리고
            # 그 사이 프레임은 축소 영상 좌표의 마지막 결과를 현재 크롭 변환으로 다시 펴서 쓴다
            self._seg_n = getattr(self, "_seg_n", 0) + 1
            cache = getattr(self, "_seg_cache", None)
            if (not self.video or still or cache is None or cache[0] != small.shape
                    or self._seg_n % max(1, st.seg_every) == 0):
                r = self.seg.segment_for_video(img, ts) if self.video else self.seg.segment(img)
                self._seg_cache = (small.shape, [m.numpy_view().astype(np.float32).squeeze()
                                                 for m in r.confidence_masks])
            cm = self._seg_cache[1]
            # 0 배경 1 머리 2 몸 피부 3 얼굴 피부 4 옷 5 기타(안경 등)
            parts = [cm[1], cm[2] + cm[3], cm[4], cm[5]]
            cls = np.stack([cv2.warpAffine(m, Ms, (N, N), flags=cv2.INTER_LINEAR, borderValue=0) for m in parts], -1)
            pm = cv2.warpAffine(1 - cm[0], Ms, (N, N), flags=cv2.INTER_LINEAR, borderValue=0)
            pm = cv2.GaussianBlur(np.clip((pm - 0.3) / 0.4, 0, 1), (0, 0), 1.5)
        else:
            pm = np.ones((N, N), np.float32)
            cls = None
        crop = normalize_light(crop, cls[..., 1] if cls is not None else pm)
        # 카메라 화면 아래 끝: 몸이 잘린 곳은 아래로 갈수록 옅게 사라지게(세로 줄무늬 방지)
        fade = cv2.erode(valid, np.ones((3, 3), np.uint8))
        fade = cv2.GaussianBlur(fade, (0, 0), 12) * fade
        pm = pm * np.clip(fade * 1.6 - 0.3, 0, 1)

        # 캐리커처 변형(사진과 마스크에 같이)
        bl = caricature_bulges(lmc, st.caricature)
        if bl:
            q = 4  # 변형은 매끄러워서 1/4 해상도로 계산 후 확대(20 ms → 2 ms)
            mx, my = bulge_maps((N // q, N // q), [(x / q, y / q, R / q, k) for x, y, R, k in bl])
            mx = cv2.resize(mx, (N, N), interpolation=cv2.INTER_LINEAR) * q
            my = cv2.resize(my, (N, N), interpolation=cv2.INTER_LINEAR) * q
            crop = cv2.remap(crop, mx, my, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
            pm = cv2.remap(pm, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            if cls is not None:
                cls = cv2.remap(cls, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            lmc = warp_points(lmc, bl)

        src = (crop.astype(np.float32) * pm[..., None] + 255 * (1 - pm[..., None])).astype(np.uint8)
        if st.style == "mix":
            bold = self.net(src, "contour_style")
            fine = self.net(src, "anime_style")
            if cls is not None:  # 얼굴 안쪽에서는 굵은 선을 약하게(그늘이 먹덩어리가 되지 않게)
                inner = cv2.GaussianBlur(cv2.erode((cls[..., 1] > 0.5).astype(np.uint8), np.ones((15, 15), np.uint8))
                                         .astype(np.float32), (0, 0), 4)
                bold = 1 - (1 - bold) * (1 - 0.55 * inner)
            line = np.minimum(bold, 1 - 0.6 * (1 - fine))
        else:
            line = self.net(src, st.style)
        if smooth and st.temporal > 0 and self.prev is not None and self.prev.shape == line.shape:
            line = (1 - st.temporal) * line + st.temporal * self.prev
        self.prev = line
        line = 1 - (1 - line) * np.clip(pm + 0.15, 0, 1)        # 배경 쪽 잔선 약하게
        art = None if st.no_art else finish(line, crop, pm, self._paper_for(N), wash=st.wash, cls=cls, lm=lmc)
        return {"art": art, "crop": cv2.cvtColor(crop, cv2.COLOR_RGB2BGR), "line": line,
                "src": cv2.cvtColor(src, cv2.COLOR_RGB2BGR), "pm": pm, "cls": cls, "lm": lmc}
