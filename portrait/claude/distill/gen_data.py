"""합성 인물 사진(SD1.5+LCM) → engine 크롭 → BrushSD(교사) 붓펜 선화 쌍 생성.
실사 데이터셋(FFHQ/CelebA 등)·웹 사진은 쓰지 않는다."""
import argparse
import random
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "commercial"))
from engine import Engine, Settings  # noqa: E402
from brush_sd import BrushSD  # noqa: E402

AGE = ["teenage", "young adult", "20s", "30s", "40s", "50s", "60s", "70s"]
WHO = ["korean man", "korean woman", "korean man", "korean woman", "korean boy", "korean girl",
       "japanese man", "chinese woman", "east asian man", "east asian woman", "caucasian man", "caucasian woman",
       "black man", "black woman", "south asian man", "latina woman", "middle eastern man"]
HAIR = ["short hair", "long straight hair", "bangs", "curly hair", "buzz cut", "bald", "ponytail", "bob cut",
        "messy hair", "wavy hair", "two-block haircut", "gray hair", "dyed brown hair", "long hair tied up"]
ACC = ["", "", "", "wearing round glasses", "wearing thick black glasses", "wearing thin metal glasses",
       "wearing a beanie", "wearing a baseball cap", "wearing earphones"]
EXPR = ["neutral expression", "smiling", "big smile showing teeth", "open mouth", "surprised face", "serious face",
        "slight smile", "laughing"]
LIGHT = ["bright office lighting", "dim room lighting", "backlit by window", "warm indoor lamp light",
         "fluorescent light", "evening room light", "soft daylight"]
CLOTH = ["hoodie", "t-shirt", "knit sweater", "dress shirt", "jacket", "patterned shirt", "school uniform",
         "suit jacket", "padded jacket"]
POSE = ["facing camera", "facing camera", "head slightly turned left", "head slightly turned right",
        "head slightly tilted", "looking slightly up"]
BG = ["cluttered room background", "plain wall background", "office background", "bookshelf background",
      "door and wall background", "living room background", "classroom background"]
NEG = "cartoon, drawing, painting, anime, 3d render, deformed, extra fingers, blurry face, multiple people, text"


def prompt(r):
    return (f"webcam selfie photo of a {r.choice(AGE)} {r.choice(WHO)}, {r.choice(HAIR)}, {r.choice(ACC)}, "
            f"{r.choice(EXPR)}, {r.choice(POSE)}, {r.choice(CLOTH)}, {r.choice(LIGHT)}, {r.choice(BG)}, "
            f"upper body, realistic photo, natural skin").replace(" , ", " ")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=1500)
    ap.add_argument("--start", type=int, default=0)
    a = ap.parse_args()
    out = Path(a.out)
    (out / "src").mkdir(parents=True, exist_ok=True)
    (out / "line").mkdir(parents=True, exist_ok=True)
    from diffusers import StableDiffusionPipeline
    sd = BrushSD()
    comp = {k: v for k, v in sd.pipe.components.items() if k != "controlnet"}
    t2i = StableDiffusionPipeline(**comp, requires_safety_checker=False)
    t2i.set_progress_bar_config(disable=True)
    eng = Engine(video=False, net=lambda src, style: np.ones(src.shape[:2], np.float32))
    st = Settings(size=512, style="contour_style", wash=0.0, caricature=0.0, zoom=2.0)
    r = random.Random(a.start)
    log = open(out / "prompts.txt", "a", encoding="utf-8")
    t0, made, tried = time.time(), 0, 0
    i = a.start
    while made < a.n:
        i += 1
        tried += 1
        p = prompt(r)
        g = torch.Generator("cuda").manual_seed(i)
        w, h = r.choice([(512, 512), (640, 480), (512, 640)])
        img = t2i(prompt=p, negative_prompt=NEG, num_inference_steps=5, guidance_scale=1.5, width=w, height=h,
                  generator=g).images[0]
        bgr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
        res = eng.render(bgr, st)
        if res is None:
            continue
        line, _ = sd(res["src"], strength=0.7, cn_scale=1.0, guidance=1.5, seed=i)
        name = f"{i:06d}.png"
        cv2.imwrite(str(out / "src" / name), res["src"])
        cv2.imwrite(str(out / "line" / name), (line * 255).astype(np.uint8))
        log.write(f"{name}\t{p}\n")
        made += 1
        if made % 25 == 0:
            el = time.time() - t0
            print(f"{made}/{a.n} pairs, tried {tried}, {el:.0f}s, {el / made:.2f}s/pair", flush=True)
    print("done", made, tried, f"{time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
