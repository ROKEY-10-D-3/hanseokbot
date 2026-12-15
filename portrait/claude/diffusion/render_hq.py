"""고품질 캡처 렌더러 (확산 모델 img2img). 실시간이 아니라 '저장' 순간에 한 장 그린다.

    ..\\.venv\\Scripts\\python render_hq.py 사진.png ... --out 결과폴더 [--preset toon] [--caricature 1.0]

흐름: 사진 → engine.Engine 캐리커처 크롭(배경 흰색) → ControlNet lineart 전처리기로 선 추출
→ SD1.5 + ControlNet(lineart) + LCM-LoRA img2img(시작점=평탄화한 크롭, 6단계) → 원본 색(a,b) 복원.
HQRenderer(sd-turbo 단독)는 비교용으로 남겨 둠: 사진이 실사로 남거나 강도를 올리면 얼굴이 바뀌었다.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

MODEL_ID = "stabilityai/sd-turbo"

PRESETS = {
    "toon": dict(
        prompt="caricature cartoon portrait, clean bold black ink outlines, flat cel shading, big head, "
               "playful exaggerated features, white background, professional illustration",
        strength=0.75, steps=6),
    "cari": dict(
        prompt="caricature, funny exaggerated portrait illustration, big head, expressive ink linework with soft "
               "watercolor wash, white background, editorial cartoon, high quality",
        strength=0.8, steps=6),
    "ink": dict(
        prompt="caricature portrait, expressive black ink brush drawing on white paper, bold confident lines, "
               "minimal shading, korean ink painting style, masterpiece illustration",
        strength=0.55, steps=4),
    "pen": dict(
        prompt="caricature portrait, clean black pen line art on white paper, cartoon illustration, "
               "big head, expressive, high contrast, simple shapes",
        strength=0.55, steps=4),
    "watercolor": dict(
        prompt="caricature portrait, loose watercolor and ink illustration on white paper, soft colors, "
               "playful cartoon, expressive brush strokes",
        strength=0.5, steps=4),
}


class HQRenderer:
    def __init__(self, model_id: str = MODEL_ID):
        from diffusers import AutoPipelineForImage2Image
        self.pipe = AutoPipelineForImage2Image.from_pretrained(model_id, torch_dtype=torch.float16, variant="fp16")
        self.pipe.to("cuda")
        self.pipe.set_progress_bar_config(disable=True)

    def __call__(self, bgr: np.ndarray, preset: str = "ink", seed: int = 0, size: int = 512, **over) -> np.ndarray:
        cfg = {**PRESETS[preset], **over}
        rgb = cv2.cvtColor(cv2.resize(bgr, (size, size), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        steps, strength = cfg["steps"], cfg["strength"]
        # sd-turbo img2img: 실제 단계 수 = int(steps*strength) 이상 1
        steps = max(steps, int(np.ceil(1 / strength)))
        g = torch.Generator("cuda").manual_seed(seed)
        out = self.pipe(prompt=cfg["prompt"], image=Image.fromarray(rgb), num_inference_steps=steps,
                        strength=strength, guidance_scale=0.0, generator=g).images[0]
        return cv2.cvtColor(np.array(out), cv2.COLOR_RGB2BGR)


class CNRenderer:
    """SD1.5 + ControlNet(lineart) + LCM-LoRA. 선화로 형태(안경·머리·얼굴형)를 고정하고 화풍만 바꾼다.
    init(담채 그림)에서 시작하는 img2img라 색·명암 배치도 따라간다."""

    BASE = "stable-diffusion-v1-5/stable-diffusion-v1-5"
    CN = "lllyasviel/control_v11p_sd15_lineart"
    LCM = "latent-consistency/lcm-lora-sdv1-5"

    def __init__(self):
        from diffusers import ControlNetModel, LCMScheduler, StableDiffusionControlNetImg2ImgPipeline
        cn = ControlNetModel.from_pretrained(self.CN, torch_dtype=torch.float16)
        self.pipe = StableDiffusionControlNetImg2ImgPipeline.from_pretrained(
            self.BASE, controlnet=cn, torch_dtype=torch.float16, variant="fp16", safety_checker=None)
        self.pipe.scheduler = LCMScheduler.from_config(self.pipe.scheduler.config)
        self.pipe.load_lora_weights(self.LCM)
        self.pipe.fuse_lora()
        self.pipe.to("cuda")
        self.pipe.set_progress_bar_config(disable=True)

    NEG = ("photo, realistic, 3d render, blurry, deformed, extra eyes, text, watermark, signature, "
           "lipstick, makeup, blue eyes, grey hair, dark skin, tan")

    def __call__(self, init_bgr: np.ndarray, line: np.ndarray, prompt: str, strength: float = 0.7,
                 steps: int = 6, cn_scale: float = 0.9, guidance: float = 1.5, seed: int = 0,
                 size: int = 512) -> np.ndarray:
        """line: float (H,W) 1=흰 바탕·0=선 → 컨트롤넷 입력(검은 바탕 흰 선)."""
        init = Image.fromarray(cv2.cvtColor(cv2.resize(init_bgr, (size, size)), cv2.COLOR_BGR2RGB))
        ctl = (255 * (1 - np.clip(cv2.resize(line, (size, size)), 0, 1))).astype(np.uint8)
        ctl = Image.fromarray(np.stack([ctl] * 3, -1))
        g = torch.Generator("cuda").manual_seed(seed)
        out = self.pipe(prompt=prompt, negative_prompt=self.NEG, image=init, control_image=ctl,
                        strength=strength, num_inference_steps=max(steps, int(np.ceil(1 / strength))),
                        controlnet_conditioning_scale=cn_scale, guidance_scale=guidance, generator=g).images[0]
        return cv2.cvtColor(np.array(out), cv2.COLOR_RGB2BGR)


class LineartAnnotator:
    """ControlNet lineart 전처리기(lllyasviel/Annotators sk_model.pth). 구조는 Informative Drawings 생성기와 같다."""

    def __init__(self):
        from huggingface_hub import hf_hub_download
        from engine import _generator
        self.net = _generator()
        w = hf_hub_download("lllyasviel/Annotators", "sk_model.pth")
        self.net.load_state_dict(torch.load(w, map_location="cpu", weights_only=True), strict=True)
        self.net.to("cuda").eval()

    def __call__(self, bgr: np.ndarray) -> np.ndarray:
        x = torch.from_numpy(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)).cuda().permute(2, 0, 1)[None].float() / 255
        with torch.inference_mode():
            return self.net(x)[0, 0].float().cpu().numpy()   # 1=흰 바탕


def flatten(bgr: np.ndarray) -> np.ndarray:
    """사진 질감을 눌러 그림 같은 시작점으로(양방향 필터 두 번 + 살짝 밝게)."""
    x = cv2.bilateralFilter(bgr, 9, 40, 7)
    x = cv2.bilateralFilter(x, 9, 40, 7)
    return cv2.convertScaleAbs(x, alpha=1.08, beta=8)


def keep_colors(out_bgr: np.ndarray, ref_bgr: np.ndarray, amount: float = 0.8) -> np.ndarray:
    """결과의 밝기(L)는 두고 색(a,b)을 원본 쪽으로 — 피부·머리색이 모델 편향으로 바뀌지 않게."""
    ref = cv2.resize(ref_bgr, out_bgr.shape[1::-1])
    o = cv2.cvtColor(out_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    r = cv2.cvtColor(cv2.GaussianBlur(ref, (0, 0), 3), cv2.COLOR_BGR2LAB).astype(np.float32)
    o[..., 1:] = (1 - amount) * o[..., 1:] + amount * r[..., 1:]
    return cv2.cvtColor(o.clip(0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)


def prep_both(bgr: np.ndarray, caricature: float = 1.0, size: int = 512, wash: float = 0.85):
    """사진 → (담채 그림, 선 이미지). engine 한 번 실행."""
    from engine import Engine, Settings
    if not hasattr(prep_both, "eng"):
        prep_both.eng = Engine(video=False)
    r = prep_both.eng.render(bgr, Settings(size=size, caricature=caricature, wash=wash, style="contour_style"))
    return None if r is None else (r["art"], r["line"])


# 채택 기본값 (2026-12-15, 웹캠 7장 비교 시트 s5~s6에서 고름)
DEFAULT = dict(preset="toon", strength=0.85, cn_scale=0.8, steps=6, guidance=1.5, colorfix=0.8)


class HQ:
    """선화(사진) → ControlNet 구조 고정, 평탄화한 사진 → img2img 시작점, 원본 색 복원."""

    def __init__(self):
        self.cn = CNRenderer()
        self.annot = LineartAnnotator()

    def __call__(self, crop_bgr: np.ndarray, seed: int = 0, **over) -> np.ndarray:
        c = {**DEFAULT, **over}
        line = self.annot(crop_bgr)
        art = self.cn(flatten(crop_bgr), line, PRESETS[c["preset"]]["prompt"], c["strength"], c["steps"],
                      c["cn_scale"], c["guidance"], seed)
        return keep_colors(art, crop_bgr, c["colorfix"]) if c["colorfix"] > 0 else art


_R = None


def render_hq(bgr_crop: np.ndarray, seed: int = 0, **over) -> np.ndarray:
    """얼굴 크롭(BGR, 배경 흰색, 정사각; prep_crop 결과 권장) → 그림(BGR, 512). 첫 호출에 모델을 올린다."""
    global _R
    if _R is None:
        _R = HQ()
    return _R(bgr_crop, seed, **over)


# ---------------------------------------------------------------- 입력 준비
def prep_init(bgr: np.ndarray, caricature: float = 1.0, size: int = 512, wash: float = 0.85,
              style: str = "contour_style") -> np.ndarray | None:
    """사진 → engine의 선화(담채) 결과. 사진 대신 이것을 img2img 시작점으로 쓰면 그림 화풍이 유지된다."""
    from engine import Engine, Settings
    if not hasattr(prep_init, "eng"):
        prep_init.eng = Engine(video=False)
    r = prep_init.eng.render(bgr, Settings(size=size, caricature=caricature, wash=wash, style=style))
    return None if r is None else r["art"]


def prep_crop(bgr: np.ndarray, caricature: float = 1.0, size: int = 512) -> np.ndarray | None:
    """사진 → engine의 캐리커처 크롭 → 배경 흰색."""
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision
    from engine import MODELS, Engine, Settings
    if not hasattr(prep_crop, "eng"):
        prep_crop.eng = Engine(video=False)
        prep_crop.seg = vision.ImageSegmenter.create_from_options(vision.ImageSegmenterOptions(
            base_options=BaseOptions(model_asset_path=str(MODELS / "selfie_segmenter.tflite")),
            output_confidence_masks=True))
    r = prep_crop.eng.render(bgr, Settings(size=size, caricature=caricature))
    if r is None:
        return None
    crop = r["crop"]
    img = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(crop, cv2.COLOR_BGR2RGB))
    pm = prep_crop.seg.segment(img).confidence_masks[0].numpy_view().astype(np.float32).squeeze()
    pm = cv2.GaussianBlur(np.clip((pm - 0.3) / 0.4, 0, 1), (0, 0), 1.5)[..., None]
    return (crop * pm + 255 * (1 - pm)).astype(np.uint8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--preset", default=DEFAULT["preset"], choices=list(PRESETS))
    ap.add_argument("--caricature", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    R = HQ()
    for p in a.images:
        crop = prep_crop(cv2.imread(p), a.caricature)
        if crop is None:
            print("얼굴 없음:", p)
            continue
        t = time.perf_counter()
        art = R(crop, seed=a.seed, preset=a.preset)
        torch.cuda.synchronize()
        print(f"{Path(p).name}: {time.perf_counter() - t:.2f}s")
        cv2.imwrite(str(out / f"{Path(p).stem}_{a.preset}.png"), art)


if __name__ == "__main__":
    main()
