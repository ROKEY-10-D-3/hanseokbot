"""QMUPD 인물 선화 (Yi, Liu, Lai, Rosin, TPAMI 2022, "Quality Metric Guided Portrait Line Drawing
Generation from Unpaired Training Data"). 공식 저장소 models/networks.py의 ResnetStyle2Generator를 옮김.
가중치: 저장소 README의 Google Drive → models/qmupd/200_net_G_A.pth. 저장소에 라이선스 표기 없음(확인 필요).
입력: RGB 512, [-1,1] 정규화. 화풍: 3차원 원-핫 벡터(1,0,0)/(0,1,0)/(0,0,1), 섞을 수도 있다.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn as nn

W = Path(__file__).parent / "models" / "qmupd" / "200_net_G_A.pth"


class ResnetBlock(nn.Module):
    def __init__(self, d):
        super().__init__()
        n = lambda: nn.InstanceNorm2d(d)
        self.conv_block = nn.Sequential(nn.ReflectionPad2d(1), nn.Conv2d(d, d, 3, bias=True), n(), nn.ReLU(True),
                                        nn.ReflectionPad2d(1), nn.Conv2d(d, d, 3, bias=True), n())

    def forward(self, x):
        return x + self.conv_block(x)


class ResnetStyle2Generator(nn.Module):
    def __init__(self, input_nc=3, output_nc=1, ngf=64, n_blocks=9, extra_channel=3):
        super().__init__()
        n = nn.InstanceNorm2d
        m0 = [nn.ReflectionPad2d(3), nn.Conv2d(input_nc, ngf, 7, bias=True), n(ngf), nn.ReLU(True)]
        for i in range(2):
            k = 2 ** i
            m0 += [nn.Conv2d(ngf * k, ngf * k * 2, 3, stride=2, padding=1, bias=True), n(ngf * k * 2), nn.ReLU(True)]
        k = 4
        m = [nn.Conv2d(ngf * k + extra_channel, ngf * k, 3, padding=1, bias=True), n(ngf * k), nn.ReLU(True)]
        m += [ResnetBlock(ngf * k) for _ in range(n_blocks)]
        for i in range(2):
            k = 2 ** (2 - i)
            m += [nn.ConvTranspose2d(ngf * k, ngf * k // 2, 3, stride=2, padding=1, output_padding=1, bias=True),
                  n(ngf * k // 2), nn.ReLU(True)]
        m += [nn.ReflectionPad2d(3), nn.Conv2d(ngf, output_nc, 7), nn.Tanh()]
        self.model0, self.model = nn.Sequential(*m0), nn.Sequential(*m)

    def forward(self, x, style):
        f = self.model0(x)
        s = style.view(1, 3, 1, 1).expand(f.shape[0], 3, f.shape[2], f.shape[3])
        return self.model(torch.cat([f, s], 1))


class QMUPD:
    def __init__(self, weights: Path = W):
        self.dev = "cuda" if torch.cuda.is_available() else "cpu"
        self.net = ResnetStyle2Generator()
        sd = torch.load(str(weights), map_location="cpu", weights_only=True)
        self.net.load_state_dict(sd, strict=True)
        self.net.to(self.dev).eval()
        if self.dev == "cuda":
            self.net.half()

    @torch.inference_mode()
    def __call__(self, bgr: np.ndarray, style=(1, 0, 0)) -> np.ndarray:
        """bgr (H,W 4의 배수) → 선화 float (H,W), 1=흰 종이."""
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        x = torch.from_numpy(rgb).to(self.dev).permute(2, 0, 1)[None].float() / 127.5 - 1
        s = torch.tensor(style, dtype=torch.float32, device=self.dev)
        if self.dev == "cuda":
            x, s = x.half(), s.half()
        y = self.net(x, s)[0, 0].float()
        return ((y + 1) / 2).clamp(0, 1).cpu().numpy()
