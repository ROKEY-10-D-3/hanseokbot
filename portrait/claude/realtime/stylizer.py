"""실시간 확산 스타일 변환: SD-Turbo 1스텝 img2img + TAESD (StreamDiffusion식 단순화).

입력: 얼굴 크롭(BGR, 512) [+ 선화 art(BGR, 512)] → 출력 BGR 512.
- 프롬프트 임베딩은 한 번만 계산해 둔다.
- 노이즈를 고정(시드 고정)해 프레임 사이 깜빡임을 줄인다.
- 스케줄러 없이 한 번의 UNet 호출: x_t = √ᾱ·x0 + √(1-ᾱ)·ε → ε̂ → x0̂.
모델: stabilityai/sd-turbo (epsilon 예측), madebyollin/taesd.
"""
from __future__ import annotations

import time

import cv2
import numpy as np
import torch

SD = "stabilityai/sd-turbo"
TAESD = "madebyollin/taesd"

PRESETS = {
    "ink": "cute caricature of a young man, big head, clean bold black ink lines, smooth skin, "
           "soft pastel watercolor wash, plain white paper background, charming illustration, masterpiece",
    "watercolor": "cute caricature portrait of a young person, smooth skin, loose watercolor painting "
                  "with crisp ink outlines, bright cheerful colors, plain white background, high quality",
    "korean": "cute caricature of a young person, korean ink painting style, elegant sumi-e brush outlines, "
              "smooth skin, light color wash, plain white hanji paper background, masterpiece",
    "cartoon": "cute cartoon caricature avatar of a young person, big head, clean thick outlines, flat soft colors, "
               "smooth skin, plain white background, pixar style illustration",
}


class Stylizer:
    def __init__(self, prompt: str = PRESETS["korean"], strength: float = 0.5, art_mix: float = 0.4,
                 size: int = 512, seed: int = 1234, compile: bool = False):
        from diffusers import AutoencoderTiny, UNet2DConditionModel
        from transformers import CLIPTextModel, CLIPTokenizer

        self.dev, dt = "cuda", torch.float16
        self.dt = dt
        self.unet = UNet2DConditionModel.from_pretrained(SD, subfolder="unet", variant="fp16", torch_dtype=dt).to(self.dev)
        self.unet.to(memory_format=torch.channels_last)
        self.vae = AutoencoderTiny.from_pretrained(TAESD, torch_dtype=dt).to(self.dev)
        tok = CLIPTokenizer.from_pretrained(SD, subfolder="tokenizer")
        te = CLIPTextModel.from_pretrained(SD, subfolder="text_encoder", variant="fp16", torch_dtype=dt).to(self.dev)
        self._tok, self._te = tok, te
        betas = torch.linspace(0.00085 ** 0.5, 0.012 ** 0.5, 1000, dtype=torch.float64) ** 2
        self.acp = torch.cumprod(1 - betas, 0)
        self.size = size
        g = torch.Generator(self.dev).manual_seed(seed)
        self.noise = torch.randn((1, 4, size // 8, size // 8), generator=g, device=self.dev, dtype=dt)
        self.art_mix = art_mix
        self._seg = None
        self.whiten_bg = True
        self.keep_color = 0.8   # 원래 피부·머리 색 유지 정도(LAB 색도 평균·분산 맞추기)
        self.set_prompt(prompt)
        self.set_strength(strength)
        if compile:
            self.unet = torch.compile(self.unet, mode="reduce-overhead")

    def whiten(self, bgr: np.ndarray) -> np.ndarray:
        """배경을 흰색으로(셀피 분할). 배경 물건이 손·붓 같은 헛것으로 바뀌는 것을 막는다."""
        if self._seg is None:
            import mediapipe as mp
            from mediapipe.tasks.python import BaseOptions, vision
            from pathlib import Path
            m = Path(__file__).resolve().parents[1] / "models" / "selfie_segmenter.tflite"
            self._mp = mp
            self._seg = vision.ImageSegmenter.create_from_options(vision.ImageSegmenterOptions(
                base_options=BaseOptions(model_asset_path=str(m)), output_confidence_masks=True))
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        r = self._seg.segment(self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb))
        pm = cv2.GaussianBlur(r.confidence_masks[0].numpy_view().astype(np.float32).squeeze(), (0, 0), 2)[..., None]
        return (bgr * pm + 255 * (1 - pm)).astype(np.uint8)

    @torch.inference_mode()
    def set_prompt(self, prompt: str):
        ids = self._tok(prompt, padding="max_length", max_length=self._tok.model_max_length,
                        truncation=True, return_tensors="pt").input_ids.to(self.dev)
        self.emb = self._te(ids)[0]

    def set_strength(self, s: float):
        self.strength = round(float(s), 2)
        self.t = int(np.clip(round(999 * s), 1, 999))
        a = self.acp[self.t]
        self.sa, self.s1a = float(a.sqrt()), float((1 - a).sqrt())
        self.tt = torch.tensor([self.t], device=self.dev)

    @torch.inference_mode()
    def __call__(self, bgr: np.ndarray, art: np.ndarray | None = None) -> np.ndarray:
        bgr = normalize_exposure(bgr)
        if self.whiten_bg:
            bgr = self.whiten(bgr)
        if art is None or self.art_mix <= 0:
            x = bgr
        else:  # 선화는 곱하기로: 선만 진하게, 얼굴을 하얗게 만들지 않음
            a_ = cv2.resize(art, (bgr.shape[1], bgr.shape[0])).astype(np.float32) / 255
            a_ = cv2.cvtColor(a_, cv2.COLOR_BGR2GRAY)[..., None]
            x = (bgr.astype(np.float32) * (1 - self.art_mix * (1 - a_) * 1.6).clip(0, 1)).astype(np.uint8)
        if x.shape[0] != self.size:
            x = cv2.resize(x, (self.size, self.size), interpolation=cv2.INTER_AREA)
        img = torch.from_numpy(cv2.cvtColor(x, cv2.COLOR_BGR2RGB)).to(self.dev).permute(2, 0, 1)[None]
        img = img.to(self.dt) / 127.5 - 1
        lat = self.vae.encode(img).latents  # TAESD: 스케일 1
        xt = self.sa * lat + self.s1a * self.noise
        eps = self.unet(xt, self.tt, encoder_hidden_states=self.emb).sample
        x0 = (xt - self.s1a * eps) / self.sa
        out = self.vae.decode(x0).sample.clamp(-1, 1)
        out = ((out[0].permute(1, 2, 0) + 1) * 127.5).to(torch.uint8).cpu().numpy()
        out = cv2.cvtColor(out, cv2.COLOR_RGB2BGR)
        if self.keep_color > 0:
            out = match_color(out, bgr, self.keep_color)
        return out


def normalize_exposure(bgr: np.ndarray, target_l: float = 150.0) -> np.ndarray:
    """어두운·붉은 웹캠 영상 보정: 회색세계 화이트밸런스(절반) + 밝기를 목표 평균으로.
    어두운 입력이 피부를 어둡게 바꾸는 문제를 프롬프트가 아니라 입력에서 막는다."""
    f = bgr.astype(np.float32)
    m = f.reshape(-1, 3).mean(0)
    f *= (0.5 + 0.5 * m.mean() / (m + 1e-3))
    lab = cv2.cvtColor(np.clip(f, 0, 255).astype(np.uint8), cv2.COLOR_BGR2LAB).astype(np.float32)
    L = lab[..., 0]
    g = np.log(target_l / 255) / np.log(max(L.mean(), 1) / 255)  # 감마로 평균 맞춤
    lab[..., 0] = 255 * (L / 255) ** np.clip(g, 0.5, 1.5)
    return cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)


def match_color(out: np.ndarray, ref: np.ndarray, k: float = 1.0) -> np.ndarray:
    """out의 색도(a,b)를 ref(사람 영역)에 맞춘다. 밝기(L)는 그림 그대로 둔다.
    프롬프트로 피부색을 정하지 않고, 사진 속 사람의 색을 따른다."""
    lo = cv2.cvtColor(out, cv2.COLOR_BGR2LAB).astype(np.float32)
    lr = cv2.cvtColor(ref, cv2.COLOR_BGR2LAB).astype(np.float32)
    mo = lo[..., 0] < 235          # 흰 종이는 빼고
    mr = lr[..., 0] < 235
    if mo.sum() < 100 or mr.sum() < 100:
        return out
    for c in (1, 2):
        so, sr = lo[..., c][mo], lr[..., c][mr]
        adj = (lo[..., c] - so.mean()) * (sr.std() + 1e-3) / (so.std() + 1e-3) + sr.mean()
        lo[..., c] = np.where(mo, (1 - k) * lo[..., c] + k * adj, lo[..., c])
    return cv2.cvtColor(np.clip(lo, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)


def bench(st: Stylizer, bgr, art=None, n=30):
    outs, ts = [], []
    for i in range(n):
        sh = np.roll(bgr, (i % 3) - 1, axis=1)
        torch.cuda.synchronize(); t = time.perf_counter()
        outs.append(st(sh, art))
        torch.cuda.synchronize(); ts.append(time.perf_counter() - t)
    flick = np.mean([np.abs(outs[i].astype(int) - outs[i - 1]).mean() for i in range(1, n)])
    return float(np.median(ts[5:]) * 1000), float(flick), outs[-1]
