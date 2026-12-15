"""웹캠 실시간 캐리커처 (고품질, 로봇 제약 없음).

    .venv\\Scripts\\python studio.py [--cam 1]

키: d 확산 그림(기본) ↔ 선화   p 확산 화풍 바꾸기   [ ] 확산 강도
    1 펜선(contour) 2 만화(anime) 3 연필(sketch) 4 혼합   w 담채 켜기/끄기
    c 과장 정도(0 → 0.6 → 1.0 → 1.5)   b 배경 제거   space 고해상도 저장   q/ESC 종료
"""
from __future__ import annotations

import argparse
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

import sys

from engine import Engine, LineNet, Settings

sys.path.insert(0, str(Path(__file__).parent / "realtime"))
sys.path.insert(0, str(Path(__file__).parent / "diffusion"))
PRESET_ORDER = ["korean", "watercolor", "cartoon", "ink"]

STYLE_KEYS = {ord("1"): "contour_style", ord("2"): "anime_style", ord("3"): "opensketch_style", ord("4"): "mix"}
CARI = [0.0, 0.4, 0.8, 1.2]
OUT = Path(__file__).parent / "captures"


def label(img, text, y, scale=0.55):
    cv2.putText(img, text, (12, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 3, cv2.LINE_AA)
    cv2.putText(img, text, (12, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (60, 50, 40), 1, cv2.LINE_AA)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cam", type=int, default=1)
    ap.add_argument("--size", type=int, default=512, help="실시간 처리 해상도(4의 배수)")
    ap.add_argument("--save-size", type=int, default=1024)
    ap.add_argument("--view", type=int, default=820, help="화면 그림 크기(px)")
    ap.add_argument("--no-diffusion", action="store_true", help="확산 모델 없이 선화만")
    a = ap.parse_args()

    cap = cv2.VideoCapture(a.cam, cv2.CAP_DSHOW)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    if not cap.isOpened():
        raise SystemExit(f"카메라 {a.cam}을 열 수 없습니다 (--cam 0 시도)")

    net = LineNet()
    eng = Engine(video=True, net=net)
    still = Engine(video=False, net=net)   # 저장용: 평활 없이 한 장
    st = Settings(size=a.size)
    st_d = Settings(size=a.size, style="contour_style", wash=0.0)   # 확산 입력용: 선화만, 빠르게
    sty, diff, pi = None, False, 0
    if not a.no_diffusion:
        from stylizer import PRESETS, Stylizer
        sty = Stylizer(PRESETS[PRESET_ORDER[0]], strength=0.5, art_mix=0.4)
        sty.whiten_bg = False     # engine이 이미 배경을 지움
        diff = True
    hq = {"fn": None}
    if not a.no_diffusion:
        import threading

        def _load_hq():  # 저장용 고품질 렌더러(SD1.5+ControlNet+LCM)를 미리 올려 둔다
            from render_hq import render_hq
            render_hq(np.full((512, 512, 3), 255, np.uint8))
            hq["fn"] = render_hq
            print("고품질 렌더러 준비됨")
        threading.Thread(target=_load_hq, daemon=True).start()
    show_until, shown = 0.0, None
    ci = CARI.index(st.caricature)
    fps, t_prev, flash = 0.0, time.perf_counter(), 0.0
    last_art = None
    win = "HANSEOKBOT caricature studio"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    V = a.view

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame = cv2.flip(frame, 1)
        cur = st_d if diff else st
        cur.caricature = st.caricature
        r = eng.render(frame, cur, int(time.monotonic() * 1000))
        if r is not None:
            last_art = sty(r["src"], r["art"]) if diff else r["art"]
        art = cv2.resize(last_art, (V, V), interpolation=cv2.INTER_AREA) if last_art is not None \
            else np.full((V, V, 3), 235, np.uint8)
        if r is None:
            label(art, "face not found", 30)
        # 카메라 작은 창
        pip_w = V // 4
        pip = cv2.resize(frame, (pip_w, pip_w * frame.shape[0] // frame.shape[1]))
        art[V - pip.shape[0] - 10:V - 10, V - pip_w - 10:V - 10] = pip
        mode = f"diffusion {PRESET_ORDER[pi]} {sty.strength if hasattr(sty, 'strength') else ''}" if diff else \
            f"{st.style.split('_')[0]}  wash {'on' if st.wash else 'off'}"
        label(art, f"{mode}  caricature {st.caricature:.1f}  {fps:4.1f} fps", 26, 0.5)
        if time.time() < show_until and shown is not None:   # 저장한 완성작을 잠깐 크게 보여준다
            art = cv2.resize(shown, (V, V), interpolation=cv2.INTER_AREA)
        if time.time() < flash:
            label(art, "saved", 56, 0.8)
        cv2.imshow(win, art)

        now = time.perf_counter()
        fps = 0.9 * fps + 0.1 / max(now - t_prev, 1e-3)
        t_prev = now
        k = cv2.waitKey(1) & 0xFF
        if k in (ord("q"), 27):
            break
        if k == ord("d") and sty is not None:
            diff = not diff
        elif k == ord("p") and sty is not None:
            pi = (pi + 1) % len(PRESET_ORDER)
            sty.set_prompt(PRESETS[PRESET_ORDER[pi]])
        elif k in (ord("["), ord("]")) and sty is not None:
            sty.set_strength(float(np.clip(getattr(sty, "strength", 0.5) + (0.05 if k == ord("]") else -0.05), 0.2, 0.8)))
        elif k in STYLE_KEYS:
            st.style = STYLE_KEYS[k]
            diff = False
        elif k == ord("w"):
            st.wash = 0.0 if st.wash else 1.0
        elif k == ord("c"):
            ci = (ci + 1) % len(CARI)
            st.caricature = CARI[ci]
        elif k == ord("b"):
            st.remove_bg = not st.remove_bg
        elif k == ord(" ") and r is not None:
            if diff:
                wait = art.copy()
                label(wait, "drawing..." if hq["fn"] else "drawing (loading HQ model)...", 90, 0.9)
                cv2.imshow(win, wait)
                cv2.waitKey(1)
                hr = still.render(frame, Settings(**{**st_d.__dict__, "size": 512}), still=True)
                if hr is not None:
                    if hq["fn"] is not None:
                        pic = hq["fn"](hr["src"])
                    else:
                        pic = sty(hr["src"], hr["art"])
                    hr["art"] = cv2.resize(pic, (a.save_size, a.save_size), interpolation=cv2.INTER_CUBIC)
            else:
                hr = still.render(frame, Settings(**{**st.__dict__, "size": a.save_size}), still=True)
            if hr is not None:
                shown, show_until = hr["art"], time.time() + 5.0
                OUT.mkdir(exist_ok=True)
                stem = OUT / datetime.now().strftime("studio_%Y%m%d_%H%M%S")
                cv2.imwrite(f"{stem}.png", hr["art"])
                cv2.imwrite(f"{stem}_camera.png", frame)
                print("saved", f"{stem}.png")
                flash = time.time() + 1.5

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
