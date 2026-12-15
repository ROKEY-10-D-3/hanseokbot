"""우리 붓펜 생성기(BrushSD 교사를 증류). 가중치: models/own_brush/netG.pth (TRAIN.txt에 설정 기록)."""
import re
import sys
from pathlib import Path

import cv2
import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import _generator  # noqa: E402

W = ROOT / "models" / "own_brush" / "netG.pth"


class OwnBrush:
    def __init__(self, weights: Path = W):
        sd = torch.load(str(weights), map_location="cpu", weights_only=True)
        blocks = len({k.split(".")[1] for k in sd if k.startswith("model2.")})
        self.dev = "cuda" if torch.cuda.is_available() else "cpu"
        self.net = _generator(n_blocks=blocks)
        self.net.load_state_dict(sd, strict=True)
        self.net.to(self.dev).eval()
        if self.dev == "cuda":
            self.net.half()

    @torch.inference_mode()
    def __call__(self, bgr: np.ndarray) -> np.ndarray:
        """bgr (H,W는 4의 배수, 512 권장) → 선 float (H,W), 1=종이."""
        x = torch.from_numpy(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)).to(self.dev).permute(2, 0, 1)[None].float() / 255
        if self.dev == "cuda":
            x = x.half()
        return self.net(x)[0, 0].float().clamp(0, 1).cpu().numpy()
