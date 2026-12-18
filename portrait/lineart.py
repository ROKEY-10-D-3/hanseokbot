"""사진 → 선 마스크(선=255). 백엔드: xdog(바로 실행), informative(torch+가중치 필요)."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


_CLAHE = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))


def xdog_response(bgr: np.ndarray, sigma: float = 0.9, k: float = 1.6, p: float = 20.0,
                  eps: float = 0.02, phi: float = 10.0) -> np.ndarray:
    """Extended Difference of Gaussians (Winnemöller 2012) 연속 응답(1=흰 바탕, 0=선).
    실시간에서는 이 값을 프레임 사이 평균해 깜빡임을 줄인 뒤 임계값을 건다."""
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    g = _CLAHE.apply(g).astype(np.float32) / 255.0  # 조명 차이 보정
    g = cv2.bilateralFilter(g, 7, 0.1, 5)  # 피부 질감 줄이기
    g1 = cv2.GaussianBlur(g, (0, 0), sigma)
    g2 = cv2.GaussianBlur(g, (0, 0), sigma * k)
    d = (1 + p) * g1 - p * g2
    return np.where(d >= eps, 1.0, 1.0 + np.tanh(phi * (d - eps))).astype(np.float32)


def xdog(bgr: np.ndarray, thresh: float = 0.5, **kw) -> np.ndarray:
    """파라미터는 초기값, 사진 보고 조정."""
    return clean((xdog_response(bgr, **kw) < thresh).astype(np.uint8) * 255)


def clean(mask: np.ndarray, min_area: int = 20) -> np.ndarray:
    """작은 얼룩 제거."""
    n, lab, st, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    keep = np.zeros(n, bool)
    keep[1:] = st[1:, cv2.CC_STAT_AREA] >= min_area
    return (keep[lab]).astype(np.uint8) * 255


# --- Informative Drawings (Chan, Durand, Isola, CVPR 2022) ---------------------------
# 생성기 구조는 공식 저장소 model.py의 Generator(n_residual_blocks=3)를 옮긴 것.
# 확인 필요: 저장소 코드와 정확히 같은지 — 가중치를 strict=True로 읽어 어긋나면 바로 오류가 난다.
# 가중치: 공식 저장소 README의 checkpoints(contour_style 등)를 models/에 둔다. 사용 조건 확인 필요.

def _build_generator():
    import torch.nn as nn

    class ResidualBlock(nn.Module):
        def __init__(self, c):
            super().__init__()
            self.conv_block = nn.Sequential(
                nn.ReflectionPad2d(1), nn.Conv2d(c, c, 3), nn.InstanceNorm2d(c), nn.ReLU(inplace=True),
                nn.ReflectionPad2d(1), nn.Conv2d(c, c, 3), nn.InstanceNorm2d(c))

        def forward(self, x):
            return x + self.conv_block(x)

    class Generator(nn.Module):
        def __init__(self, input_nc=3, output_nc=1, n_residual_blocks=3, sigmoid=True):
            super().__init__()
            self.model0 = nn.Sequential(nn.ReflectionPad2d(3), nn.Conv2d(input_nc, 64, 7),
                                        nn.InstanceNorm2d(64), nn.ReLU(inplace=True))
            m1, cin = [], 64
            for _ in range(2):
                m1 += [nn.Conv2d(cin, cin * 2, 3, stride=2, padding=1), nn.InstanceNorm2d(cin * 2),
                       nn.ReLU(inplace=True)]
                cin *= 2
            self.model1 = nn.Sequential(*m1)
            self.model2 = nn.Sequential(*[ResidualBlock(cin) for _ in range(n_residual_blocks)])
            m3 = []
            for _ in range(2):
                m3 += [nn.ConvTranspose2d(cin, cin // 2, 3, stride=2, padding=1, output_padding=1),
                       nn.InstanceNorm2d(cin // 2), nn.ReLU(inplace=True)]
                cin //= 2
            self.model3 = nn.Sequential(*m3)
            m4 = [nn.ReflectionPad2d(3), nn.Conv2d(64, output_nc, 7)]
            if sigmoid:
                m4 += [nn.Sigmoid()]
            self.model4 = nn.Sequential(*m4)

        def forward(self, x, cond=None):
            return self.model4(self.model3(self.model2(self.model1(self.model0(x)))))

    return Generator()


class InformativeDrawings:
    def __init__(self, weights: str | Path, size: int = 512, device: str | None = None):
        try:
            import torch
        except ImportError as e:
            raise SystemExit("informative 백엔드는 torch가 필요합니다: pip install torch") from e
        self.torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.net = _build_generator()
        state = torch.load(str(weights), map_location="cpu")
        self.net.load_state_dict(state, strict=True)
        self.net.to(self.device).eval()
        self.size = size

    def __call__(self, bgr: np.ndarray, thresh: float = 0.5) -> np.ndarray:
        torch = self.torch
        h, w = bgr.shape[:2]
        rgb = cv2.cvtColor(cv2.resize(bgr, (self.size, self.size)), cv2.COLOR_BGR2RGB)
        x = torch.from_numpy(rgb).float().permute(2, 0, 1)[None] / 255.0  # 확인 필요: 공식 test.py는 정규화 없이 [0,1]
        with torch.no_grad():
            y = self.net(x.to(self.device))[0, 0].cpu().numpy()  # 흰 바탕(1)·검은 선(0)
        y = cv2.resize(y, (w, h))
        return clean(((y < thresh) * 255).astype(np.uint8))


def get_backend(name: str, weights: str | None = None):
    if name == "xdog":
        return xdog
    if name == "informative":
        if not weights:
            raise SystemExit("--weights 경로가 필요합니다 (예: models/contour_style.pth)")
        return InformativeDrawings(weights)
    raise SystemExit(f"알 수 없는 백엔드: {name}")
