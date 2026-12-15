"""웹캠 → 붓펜 인물 선화 실시간.

    .venv\\Scripts\\python brushpen.py [--cam 1]                # 연구용: QMUPD(TPAMI 2022, 라이선스 표기 없음)
    .venv\\Scripts\\python brushpen.py --commercial             # 상업 허용 조합만(확인 필요): 라이브=우리 코드,
                                                                 # 저장=SD1.5+ControlNet+LCM(OpenRAIL 계열)

키: 1 굵은 붓 2 선 위주(기본) 3 먹 면 많이   [ ] 화풍 섞기(1↔2↔3 사이)   space 저장   q 종료
"""
from __future__ import annotations

import argparse
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from engine import Engine, Settings, paper_texture
from lineart import xdog_response

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE / "commercial"))
sys.path.insert(0, str(HERE / "distill"))
OUT = Path(__file__).parent / "captures"
STYLES = {ord("1"): 0.0, ord("2"): 1.0, ord("3"): 2.0}


def style_vec(t: float):
    """0~2 사이 값 → 이웃한 두 화풍을 섞은 3차원 벡터."""
    v = np.zeros(3, np.float32)
    i = int(np.clip(np.floor(t), 0, 1))
    f = float(np.clip(t - i, 0, 1))
    v[i], v[i + 1] = 1 - f, f
    return tuple(v)


def ink_on_paper(line: np.ndarray, paper: np.ndarray, ink=(0.08, 0.07, 0.09)) -> np.ndarray:
    a = (1 - np.clip(line, 0, 1))[..., None]
    out = paper * (1 - a) + np.array(ink, np.float32) * a
    return cv2.cvtColor((np.clip(out, 0, 1) * 255).astype(np.uint8), cv2.COLOR_RGB2BGR)


def brushify(line: np.ndarray, width: int = 3) -> np.ndarray:
    """가는 선 → 붓펜처럼 굵게. 먹을 width px 넓히고 가장자리를 부드럽게(선 겹친 곳은 더 진해짐)."""
    if width <= 1:
        return line
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (width, width))
    thick = cv2.erode(line, k)                       # 흰 바탕 기준 erode = 먹이 번짐
    out = np.minimum(line, 0.35 * line + 0.65 * thick)
    out = cv2.GaussianBlur(out, (0, 0), 0.6)
    return np.clip((out - 0.5) * 1.4 + 0.5, 0, 1)


def weighted_lines(line: np.ndarray, r: dict, thick: int = 5, thin: int = 2, big_len: float = 140.0) -> np.ndarray:
    """선 굵기 위계: 바깥 윤곽·얼굴 윤곽·긴 큰 선은 굵게, 안쪽 잔선(머리결·주름·옷 무늬)은 얇게."""
    h, w = line.shape
    ink = (line < 0.5).astype(np.uint8)
    # 1) 윤곽 위치: 사람 실루엣 + 얼굴(피부) 윤곽 + 턱선
    outline = np.zeros((h, w), np.uint8)
    pm = (r["pm"] > 0.5).astype(np.uint8)
    cs, _ = cv2.findContours(pm, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    cv2.drawContours(outline, cs, -1, 255, 3)
    cls = r.get("cls")
    if cls is not None:
        face = (cv2.GaussianBlur(cls[..., 1], (0, 0), 2) > 0.5).astype(np.uint8)
        cs, _ = cv2.findContours(face, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        if cs:
            cv2.drawContours(outline, [max(cs, key=cv2.contourArea)], -1, 255, 3)
    lm = r.get("lm")
    if lm is not None and len(lm) >= 468:
        cv2.polylines(outline, [lm[FACE_OVAL[8:29]].astype(np.int32)], False, 255, 3)
    near_outline = cv2.dilate(outline, np.ones((9, 9), np.uint8)) > 0
    # 2) 길게 이어진 큰 선(세선화 길이로 판단)
    skel = cv2.ximgproc.thinning(ink * 255)
    n, lab, st, _ = cv2.connectedComponentsWithStats((skel > 0).astype(np.uint8), connectivity=8)
    big = np.zeros(n, bool)
    big[1:] = st[1:, cv2.CC_STAT_AREA] >= big_len
    big_mask = cv2.dilate(((near_outline | big[lab]) & (skel > 0)).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    feat_mask = np.zeros((h, w), bool)
    if lm is not None and len(lm) >= 468:                                  # 눈·눈썹·코·입은 중간 굵기
        feat = np.zeros((h, w), np.uint8)
        for idx in (EYE_L, EYE_R, BROW_L, BROW_R, NOSE):
            cv2.fillConvexPoly(feat, cv2.convexHull(lm[idx].astype(np.int32)), 255)
        feat_mask = cv2.dilate(feat, np.ones((13, 13), np.uint8)) > 0
        lip = np.zeros((h, w), np.uint8)                                   # 입술은 얇게(덩어리면 콧수염처럼 보임)
        cv2.fillConvexPoly(lip, cv2.convexHull(lm[LIPS].astype(np.int32)), 255)
        lip_mask = cv2.dilate(lip, np.ones((9, 9), np.uint8)) > 0
        feat_mask &= ~lip_mask
        big_mask &= ~lip_mask
    # 세 굵기 판 중 하나를 고른다(반투명으로 섞으면 회색 덩어리가 생김)
    thick_l = brushify(line, thick)
    mid_l = brushify(line, max(thin + 1, thick - 2))
    sk = cv2.dilate(skel, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (thin, thin)))
    thin_l = 1 - cv2.GaussianBlur(sk.astype(np.float32) / 255, (0, 0), 0.6)
    thin_l = np.clip((thin_l - 0.5) * 1.5 + 0.5, 0, 1)
    out = np.where(feat_mask, mid_l, thin_l)
    out = np.where(big_mask & ~feat_mask, thick_l, out)
    return out


# Face Mesh 부위 번호(눈·눈썹·입술·코 아래)
EYE_L = [33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246]
EYE_R = [263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466]
BROW_L = [70, 63, 105, 66, 107, 55, 65, 52, 53, 46]
BROW_R = [300, 293, 334, 296, 336, 285, 295, 282, 283, 276]
LIPS = [61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146]
NOSE = [98, 97, 2, 326, 327, 294, 278, 1, 48, 64]

NOSE_BASE = [98, 97, 2, 326, 327]      # 왼 콧방울 → 코밑 → 오른 콧방울
UPPER_LIP = [39, 37, 0, 267, 269]      # 윗입술 위 가장자리(왼→오)


def clean_philtrum(line: np.ndarray, lm) -> np.ndarray:
    """코 밑 그늘(콧구멍~인중)이 수염처럼 먹 덩어리가 되는 것을 지우고, 코 밑에 가는 선 하나만 남긴다."""
    if lm is None or len(lm) < 468:
        return line
    top, lip = lm[NOSE_BASE].astype(np.float32), lm[UPPER_LIP].astype(np.float32)
    d = lip - top
    upper = top - 0.6 * d                  # 콧구멍 그늘까지 덮도록 조금 위에서
    lower = top + 0.8 * d                  # 윗입술 선은 남기도록 입술 조금 위까지
    zone = np.zeros(line.shape, np.uint8)
    cv2.fillPoly(zone, [np.vstack([upper, lower[::-1]]).astype(np.int32)], 255)
    zone = cv2.GaussianBlur(zone.astype(np.float32) / 255, (0, 0), 2)
    out = 1 - (1 - line) * (1 - zone)      # 영역 안 먹을 지움(가장자리는 부드럽게)
    nose = np.full(line.shape, 255, np.uint8)
    for wing in ([64, 98, 97], [294, 327, 326]):           # 양쪽 콧방울만 짧은 곡선으로(가운데는 비움)
        pts = lm[wing].astype(np.float32)
        pts[-1] = pts[-2] + 0.6 * (pts[-1] - pts[-2])       # 안쪽 끝은 조금 짧게
        cv2.polylines(nose, [pts.astype(np.int32)], False, 0, 2, cv2.LINE_AA)
    return np.minimum(out, nose.astype(np.float32) / 255)


def clean_clothes(line: np.ndarray, r: dict, min_area: int = 160) -> np.ndarray:
    """옷 안쪽의 무늬(니트·체크 등) 잔선 지우기: 옷 영역 안의 작은 먹 조각만 없애고 긴 주름·윤곽은 남긴다."""
    cls = r.get("cls")
    if cls is None:
        return line
    cloth = cv2.erode((cv2.GaussianBlur(cls[..., 2], (0, 0), 2) > 0.5).astype(np.uint8), np.ones((9, 9), np.uint8))
    ink = (line < 0.5).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    inside = np.bincount(lab.ravel(), weights=cloth.ravel(), minlength=n) / np.maximum(st[:, cv2.CC_STAT_AREA], 1)
    drop = (st[:, cv2.CC_STAT_AREA] < min_area) & (inside > 0.6)
    drop[0] = False
    out = line.copy()
    out[drop[lab]] = 1.0
    return out


# MediaPipe Face Mesh 얼굴 외곽 순서(이마 꼭대기 10에서 시계 방향). 454~234 구간이 귀 아래~턱~반대쪽 귀
FACE_OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152,
             148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]


def structure_lines(line: np.ndarray, r: dict, gap: int = 5) -> np.ndarray:
    """선화에서 빠진 구조선 채우기(APDrawingGAN류 '부위 정보로 구조 보장' 아이디어를 랜드마크·분할로).
    턱선(랜드마크) + 머리/피부/옷/배경 경계(분할) 중, 기존 먹선에서 gap px 넘게 떨어진 곳만 더한다."""
    h, w = line.shape
    cand = np.zeros((h, w), np.uint8)
    lm = r.get("lm")
    if lm is not None and len(lm) >= 468:
        jaw = lm[FACE_OVAL[8:29]].astype(np.int32)
        cv2.polylines(cand, [jaw], False, 255, 2, cv2.LINE_AA)
    cls = r.get("cls")
    if cls is not None:
        bg = 1 - np.clip(r["pm"], 0, 1)
        soft = np.dstack([bg, cls]).astype(np.float32)                    # 배경·머리·피부·옷·기타
        soft = cv2.GaussianBlur(soft, (0, 0), 2.5)
        lab = np.argmax(soft, -1).astype(np.uint8)
        edge = (cv2.morphologyEx(lab, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0).astype(np.uint8) * 255
        cand = np.maximum(cand, edge)
    b = 8                                                                  # 크롭 테두리(화면 끝)는 빼기
    cand[:b], cand[-b:], cand[:, :b], cand[:, -b:] = 0, 0, 0, 0
    # 카메라 화면 아래 끝에서 사람 마스크가 잘린 곳(가로 경계)도 빼기: 사람 영역이 옅어지는 곳 근처
    fade = cv2.dilate((r["pm"] < 0.98).astype(np.uint8) & (np.arange(h)[:, None] > h * 0.75), np.ones((15, 15), np.uint8))
    edge_bottom = (cand > 0) & (fade > 0) & (np.abs(cv2.Sobel(cand.astype(np.float32), cv2.CV_32F, 0, 1)) >
                                            np.abs(cv2.Sobel(cand.astype(np.float32), cv2.CV_32F, 1, 0)))
    cand[edge_bottom] = 0
    have = cv2.dilate((line < 0.5).astype(np.uint8), np.ones((2 * gap + 1,) * 2, np.uint8))
    add = (cand > 0) & (have == 0)
    n, labs, st, _ = cv2.connectedComponentsWithStats(add.astype(np.uint8), connectivity=8)
    keep = np.zeros(n, bool)
    keep[1:] = st[1:, cv2.CC_STAT_AREA] >= 25                             # 너무 짧은 조각은 버림
    add = keep[labs].astype(np.float32)
    add = cv2.GaussianBlur(cv2.dilate(add, np.ones((2, 2), np.uint8)), (0, 0), 0.7)
    return np.minimum(line, 1 - 0.95 * np.clip(add * 1.5, 0, 1))


class OwnLine:
    """상업용 라이브 선화: 우리 모델(distill 학습 결과)이 있으면 쓰고, 없으면 XDoG(알고리즘)."""

    def __init__(self):
        self.m = None
        if (HERE / "models" / "own_brush" / "netG.pth").exists():
            try:
                from own_model import OwnBrush
                self.m = OwnBrush()
            except Exception as e:  # 학습 중이거나 형식이 다르면 알고리즘으로
                print("own model 사용 안 함:", e)

    def __call__(self, src, style=None):
        if self.m is not None:
            return self.m(src)
        # 니트·피부 같은 잔질감은 먼저 지운다(가장자리는 남기는 중앙값·양방향 필터)
        smooth = cv2.bilateralFilter(cv2.medianBlur(src, 5), 9, 50, 7)
        r = xdog_response(smooth, sigma=1.1)
        line = np.clip((r - 0.35) / 0.4, 0, 1)
        # 작은 먹 점(점선 노이즈) 지우기
        ink = (line < 0.5).astype(np.uint8)
        n, lab, st, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
        small = np.zeros(n, bool)
        small[1:] = st[1:, cv2.CC_STAT_AREA] < 45
        line[small[lab]] = 1.0
        return line


class BrushPen:
    def __init__(self, video=True, size=512, commercial=False, model=None, brush=1):
        self.brush = brush
        if model is not None:
            self.q = model
        elif commercial:
            self.q = OwnLine()
        else:
            from qmupd import QMUPD
            self.q = QMUPD()
        # engine은 얼굴 크롭·배경 제거·조명 보정만 쓴다(선화 신경망은 건너뜀)
        self.eng = Engine(video=video, net=lambda src, style: np.ones(src.shape[:2], np.float32))
        self.st = Settings(size=size, style="contour_style", wash=0.0, caricature=0.0, zoom=2.0, temporal=0.0,
                           classes=True, seg_every=3 if video else 1, no_art=True)
        self.structure = True
        self.weighted = True    # 선 굵기 위계(윤곽 굵게, 안쪽 잔선 얇게)
        self.paper = paper_texture(size, size)
        self.prev = None
        self.video = video

    def __call__(self, bgr, style_t=1.0, ts=None, smooth=0.35, out_size=None):
        r = self.eng.render(bgr, self.st, ts)
        if r is None:
            return None
        line = self.q(r["src"], style_vec(style_t))
        keep = cv2.dilate((r["pm"] > 0.2).astype(np.uint8), np.ones((9, 9), np.uint8)).astype(np.float32)
        line = 1 - (1 - line) * cv2.GaussianBlur(keep, (0, 0), 3)            # 사람 밖 잔먹 지우기
        if self.video and smooth > 0 and self.prev is not None:
            line = (1 - smooth) * line + smooth * self.prev   # 프레임 사이 깜빡임 줄이기
        self.prev = line
        line = clean_philtrum(line, r.get("lm"))
        line = clean_clothes(line, r)
        if self.structure:
            line = structure_lines(line, r)
        line = weighted_lines(line, r, thick=max(self.brush, 3) + 1, thin=3) if self.weighted \
            else brushify(line, self.brush)
        if out_size and out_size != line.shape[0]:   # 모델은 512에서 학습 → 512로 그리고 부드럽게 키운다
            line = cv2.resize(line, (out_size, out_size), interpolation=cv2.INTER_CUBIC)
            line = np.clip((line - 0.5) * 1.6 + 0.5, 0, 1)                    # 확대로 무른 가장자리를 다시 또렷하게
            paper = paper_texture(out_size, out_size)
        else:
            paper = self.paper
        return ink_on_paper(line, paper), r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cam", type=int, default=1)
    ap.add_argument("--view", type=int, default=820)
    ap.add_argument("--commercial", action="store_true", help="상업 허용 조합만 사용(라이선스 확인 필요)")
    ap.add_argument("--brush", type=int, default=3, help="붓 굵기 보정(px, 1=끔)")
    ap.add_argument("--keep-camera", action="store_true",
                    help="그림과 함께 카메라 원본도 저장(얼굴 사진=개인정보, 동의받았을 때만)")
    a = ap.parse_args()
    cap = cv2.VideoCapture(a.cam, cv2.CAP_DSHOW)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    if not cap.isOpened():
        raise SystemExit(f"카메라 {a.cam}을 열 수 없습니다 (--cam 0 시도)")
    # QMUPD는 이미 붓 느낌이라 굵기 보정은 상업용(가는 선)에만 기본 적용
    bp = BrushPen(video=True, commercial=a.commercial, brush=a.brush if a.commercial else 1)
    hi = BrushPen(video=False, model=bp.q, brush=bp.brush)   # 저장용: 평활 없이 한 장, 1024로 키워 저장
    hq = {"state": "off"}
    if a.commercial:
        hq["state"] = "loading"

        def _load_sd():  # 저장용 SD1.5+ControlNet(상업 허용 계열)을 뒤에서 올린다
            try:
                from brush_sd import BrushSD
                sd = BrushSD()
                hi.q = lambda src, style=None: sd(src, strength=0.7)[0]
                hi.brush = max(a.brush, 5)   # 저장 그림(1024)은 붓 굵기 5가 가장 붓펜다웠음(비교 그림 확인)
                hq["state"] = "ready"
                print("저장용 고품질 렌더러 준비됨")
            except Exception as e:   # 실패하면 화면에 표시(조용히 저화질로 저장하지 않게)
                hq["state"] = "failed"
                print("저장용 렌더러 로드 실패:", repr(e))
        threading.Thread(target=_load_sd, daemon=True).start()
    t_style, fps, t_prev, show_until, shown = 1.0, 0.0, time.perf_counter(), 0.0, None
    last = None
    V = a.view
    win = "HANSEOKBOT brush-pen portrait"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame = cv2.flip(frame, 1)
        res = bp(frame, t_style, int(time.monotonic() * 1000))
        if res is not None:
            last = res[0]
        view = cv2.resize(last, (V, V), interpolation=cv2.INTER_AREA) if last is not None \
            else np.full((V, V, 3), 240, np.uint8)
        if time.time() < show_until and shown is not None:
            view = cv2.resize(shown, (V, V), interpolation=cv2.INTER_AREA)
            cv2.putText(view, "saved", (12, 56), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 120, 0), 2, cv2.LINE_AA)
        pw = V // 4
        pip = cv2.resize(frame, (pw, pw * frame.shape[0] // frame.shape[1]))
        view[V - pip.shape[0] - 10:V - 10, V - pw - 10:V - 10] = pip
        cv2.putText(view, (f"commercial  HQ {hq['state']}  " if a.commercial else f"style {t_style:.1f}  ")
                    + f"{fps:4.1f} fps" + ("" if res else "  face not found"), (12, 26),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (90, 80, 70), 1, cv2.LINE_AA)
        cv2.imshow(win, view)
        now = time.perf_counter()
        fps = 0.9 * fps + 0.1 / max(now - t_prev, 1e-3)
        t_prev = now
        k = cv2.waitKey(1) & 0xFF
        if k in (ord("q"), 27):
            break
        if k in STYLES:
            t_style = STYLES[k]
        elif k == ord("["):
            t_style = max(0.0, t_style - 0.25)
        elif k == ord("]"):
            t_style = min(2.0, t_style + 0.25)
        elif k == ord(" ") and a.commercial and hq["state"] == "loading":
            cv2.putText(view, "HQ model loading... try again", (12, 90), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                        (40, 40, 200), 2, cv2.LINE_AA)
            cv2.imshow(win, view)
            cv2.waitKey(800)
        elif k == ord(" "):
            wait = view.copy()
            cv2.putText(wait, "drawing...", (12, 90), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (40, 40, 160), 2, cv2.LINE_AA)
            cv2.imshow(win, wait)
            cv2.waitKey(1)
            out = hi(frame, t_style, out_size=1024)
            if out is not None:
                OUT.mkdir(exist_ok=True)
                stem = OUT / datetime.now().strftime("brushpen_%Y%m%d_%H%M%S")
                cv2.imwrite(f"{stem}.png", out[0])
                if a.keep_camera:
                    cv2.imwrite(f"{stem}_camera.png", frame)
                shown, show_until = out[0], time.time() + 3.0
                print("saved", f"{stem}.png")
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
