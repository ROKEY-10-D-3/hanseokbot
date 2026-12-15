"""교사(BrushSD) 붓펜 선화를 실시간 생성기로 증류.
구조: engine._generator (Informative Drawings 생성기, MIT 코드). 입력 RGB [0,1] → 선(1=종이).
손실: 먹 픽셀 가중 L1 + 작은 해상도 L1(전체 형태) + 기울기 L1(선 가장자리)."""
import argparse
import glob
import random
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as F

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import _generator  # noqa: E402

OUT = ROOT / "models" / "own_brush"


class Pairs(torch.utils.data.Dataset):
    def __init__(self, root, crop):
        self.src = sorted(glob.glob(str(Path(root) / "src" / "*.png")))
        self.crop = crop

    def __len__(self):
        return len(self.src)

    def __getitem__(self, i):
        s = cv2.cvtColor(cv2.imread(self.src[i]), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
        l = cv2.imread(self.src[i].replace("src", "line"), cv2.IMREAD_GRAYSCALE).astype(np.float32) / 255
        # 증강: 크기·좌우·밝기/대비/색
        sc = random.uniform(0.85, 1.15)
        n = int(512 * sc)
        s = cv2.resize(s, (n, n), interpolation=cv2.INTER_AREA)
        l = cv2.resize(l, (n, n), interpolation=cv2.INTER_AREA)
        c = self.crop
        if n < c:
            pad = c - n
            s = cv2.copyMakeBorder(s, 0, pad, 0, pad, cv2.BORDER_CONSTANT, value=(1, 1, 1))
            l = cv2.copyMakeBorder(l, 0, pad, 0, pad, cv2.BORDER_CONSTANT, value=1)
            n = c
        y, x = random.randint(0, n - c), random.randint(0, n - c)
        s, l = s[y:y + c, x:x + c], l[y:y + c, x:x + c]
        if random.random() < 0.5:
            s, l = s[:, ::-1], l[:, ::-1]
        s = s * random.uniform(0.8, 1.15) + random.uniform(-0.08, 0.08)
        s = s * np.array([random.uniform(0.92, 1.08) for _ in range(3)], np.float32)
        s = np.clip(s, 0, 1)
        return torch.from_numpy(s.copy()).permute(2, 0, 1), torch.from_numpy(l.copy())[None]


def grad(x):
    return x[..., 1:, :] - x[..., :-1, :], x[..., :, 1:] - x[..., :, :-1]


def loss_fn(p, t):
    w = 1 + 4 * (1 - t)                             # 먹(어두운) 픽셀 가중
    l1 = (w * (p - t).abs()).mean()
    ls = F.l1_loss(F.avg_pool2d(p, 4), F.avg_pool2d(t, 4))
    (py, px), (ty, tx) = grad(p), grad(t)
    lg = (py - ty).abs().mean() + (px - tx).abs().mean()
    return l1 + ls + 0.5 * lg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--minutes", type=float, default=25)
    ap.add_argument("--crop", type=int, default=320)
    ap.add_argument("--bs", type=int, default=8)
    ap.add_argument("--blocks", type=int, default=6)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--resume", default="")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    dev = "cuda"
    net = _generator(n_blocks=a.blocks).to(dev)
    if a.resume:
        net.load_state_dict(torch.load(a.resume, map_location="cpu", weights_only=True))
    ds = Pairs(a.data, a.crop)
    dl = torch.utils.data.DataLoader(ds, batch_size=a.bs, shuffle=True, num_workers=4, drop_last=True,
                                     persistent_workers=True)
    opt = torch.optim.AdamW(net.parameters(), lr=a.lr, betas=(0.5, 0.999), weight_decay=1e-4)
    scaler = torch.amp.GradScaler()
    t0, step, ema = time.time(), 0, None
    total = a.minutes * 60
    print(f"pairs {len(ds)}, blocks {a.blocks}, crop {a.crop}", flush=True)
    while time.time() - t0 < total:
        for s, l in dl:
            s, l = s.to(dev, non_blocking=True), l.to(dev, non_blocking=True)
            frac = (time.time() - t0) / total
            for g in opt.param_groups:
                g["lr"] = a.lr * (0.5 * (1 + np.cos(np.pi * min(frac, 1))))
            with torch.autocast("cuda", dtype=torch.bfloat16):
                p = net(s)
            loss = loss_fn(p.float(), l)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            ema = loss.item() if ema is None else 0.98 * ema + 0.02 * loss.item()
            step += 1
            if step % 200 == 0:
                print(f"step {step} loss {ema:.4f} {time.time() - t0:.0f}s", flush=True)
                torch.save(net.state_dict(), OUT / "netG.pth")
            if time.time() - t0 >= total:
                break
    torch.save(net.state_dict(), OUT / "netG.pth")
    (OUT / "TRAIN.txt").write_text(f"blocks={a.blocks} crop={a.crop} bs={a.bs} lr={a.lr} steps={step} "
                                   f"minutes={a.minutes} pairs={len(ds)} loss_ema={ema:.4f}\n", encoding="utf-8")
    print("done", step, f"{time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
