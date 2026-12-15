"""상업 이용 가능 조합(라이선스는 확인 필요)으로 붓펜 인물화.

- 기반: stable-diffusion-v1-5 (CreativeML OpenRAIL-M), ControlNet lineart v1.1 (OpenRAIL),
  LCM-LoRA sdv1.5 (OpenRAIL++). 모두 사용 제한 조항 있는 상업 허용 계열로 알고 있음 — 확인 필요.
- 구조 입력: 우리 코드의 XDoG 선(알고리즘) → 출처 불명 가중치(sk_model 등) 없음.
- 사진 → engine 크롭(배경 흰색·조명 보정) → XDoG 선 → ControlNet이 붓펜 먹선으로 다시 그림.
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
import torch
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lineart import xdog_response  # noqa: E402  (우리 코드, 알고리즘)

BASE = "stable-diffusion-v1-5/stable-diffusion-v1-5"
CN = "lllyasviel/control_v11p_sd15_lineart"
LCM = "latent-consistency/lcm-lora-sdv1-5"

PROMPT = ("brush pen line drawing portrait, black ink outlines only on plain white paper, "
          "expressive calligraphic contour lines with varying thickness, no fill, no shading, "
          "sketchbook drawing, accurate likeness")
NEG = ("color, photo, realistic, 3d, solid black fill, large black areas, gray shading, gradient, screentone, "
       "smudge, blurry, deformed face, extra eyes, makeup, text, watermark, signature, frame, border")


def control_lines(bgr: np.ndarray, sigma: float = 1.0, thresh: float = 0.6) -> np.ndarray:
    """XDoG 선 → ControlNet 입력(검은 바탕 흰 선, uint8)."""
    r = xdog_response(bgr, sigma=sigma)
    return ((r < thresh) * 255).astype(np.uint8)


class BrushSD:
    def __init__(self):
        from diffusers import (ControlNetModel, LCMScheduler, StableDiffusionControlNetImg2ImgPipeline,
                               StableDiffusionControlNetPipeline)
        cn = ControlNetModel.from_pretrained(CN, torch_dtype=torch.float16)
        self.pipe = StableDiffusionControlNetPipeline.from_pretrained(
            BASE, controlnet=cn, torch_dtype=torch.float16, variant="fp16", safety_checker=None)
        self.pipe.scheduler = LCMScheduler.from_config(self.pipe.scheduler.config)
        self.pipe.load_lora_weights(LCM)
        self.pipe.fuse_lora()
        self.pipe.to("cuda")
        self.pipe.set_progress_bar_config(disable=True)
        self.i2i = StableDiffusionControlNetImg2ImgPipeline(**self.pipe.components)   # 같은 가중치 공유
        self.i2i.set_progress_bar_config(disable=True)

    @torch.inference_mode()
    def __call__(self, bgr_src: np.ndarray, steps: int = 6, cn_scale: float = 1.0, guidance: float = 1.5,
                 seed: int = 0, prompt: str = PROMPT, sigma: float = 1.0, thresh: float = 0.6, size: int = 512,
                 strength: float = 1.0):
        """strength<1: 사진(흑백·밝게)에서 시작하는 img2img → 얼굴 비례·인상이 더 남는다."""
        src = cv2.resize(bgr_src, (size, size), interpolation=cv2.INTER_AREA)
        ctl = control_lines(src, sigma, thresh)
        g = torch.Generator("cuda").manual_seed(seed)
        cimg = Image.fromarray(np.stack([ctl] * 3, -1))
        if strength >= 1.0:
            out = self.pipe(prompt=prompt, negative_prompt=NEG, image=cimg, num_inference_steps=steps,
                            controlnet_conditioning_scale=cn_scale, guidance_scale=guidance, generator=g).images[0]
        else:
            gray = cv2.cvtColor(src, cv2.COLOR_BGR2GRAY)
            init = cv2.addWeighted(gray, 0.3, np.full_like(gray, 255), 0.7, 0)          # 아주 옅은 흑백 사진
            init = cv2.multiply(init, 255 - ctl, scale=1 / 255)                        # 위에 선을 얹어 시작
            out = self.i2i(prompt=prompt, negative_prompt=NEG, image=Image.fromarray(np.stack([init] * 3, -1)),
                           control_image=cimg, strength=strength,
                           num_inference_steps=max(steps, int(np.ceil(1 / strength))),
                           controlnet_conditioning_scale=cn_scale, guidance_scale=guidance, generator=g).images[0]
        gray = cv2.cvtColor(np.array(out), cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
        line = np.clip((gray - 0.3) / 0.3, 0, 1)       # 회색 잔톤은 종이로, 진한 곳만 먹으로
        return line, ctl
