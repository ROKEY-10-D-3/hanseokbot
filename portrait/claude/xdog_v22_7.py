"""v22.7: v22.6 + 이마 경계선(머리와 이마 피부가 만나는 선). 나머지는 v22.6과 같다.

v22.6 문제: 이마 쪽 머리 경계가 v22 먹 조각에 맡겨져 있어 끊기거나 겹쳐 그려지고, 짧은 머리는 앞머리 끝선이 흐림.
v22.7:
  ① 머리 분할 가장자리 중 얼굴 피부 분할 가까이, 이마(윗눈꺼풀보다 위, 두 눈썹 바깥 끝보다 조금 넓게)만 고른다.
  ② 사진에서 실제로 보이는 곳만: 경계 안팎 밝기 차이(피부 − 머리)가 사진 밝기 범위의 CONTRAST 이상인 구간만 남김 (보이지 않는 곳은 안 그림).
  ③ 그 자리의 v22 먹 조각을 지우고, 매끈한 한 줄로 다시 그음. 굵기는 중간, 양 끝은 가늘게.
  ④ 시스루 뱅 자리(v22.5 판정)는 앞머리 끝이 가닥으로 그려지므로 빼고, 관자놀이 쪽만 남김.
  손으로: python3 xdog_v22_7.py 사진 ... --out 새폴더      (같은 프로세스에서 이전 버전과 함께 쓰지 말 것)
"""
import argparse, hashlib, sys, time
from pathlib import Path
import cv2, numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xdog_v22_6 as V6                                           # noqa: E402  (v22.5·v22 함수를 감싼 상태)
from photoline import _smooth, paths                              # noqa: E402

V, X = V6.V, V6.X
SIDE = .12          # 이마 범위: 눈썹 바깥 끝에서 옆으로 [얼굴 폭]
ABOVE_LID = .06     # 이마 범위 아래 끝: 윗눈꺼풀보다 이만큼 위 [얼굴 폭] (웹캠은 앞머리가 눈썹을 덮어 눈썹 기준이면 놓침)
NEAR = .025         # 머리 가장자리가 피부 분할에서 이만큼 안이면 이마 경계 [얼굴 폭]
CONTRAST = .07      # 경계 안팎 밝기 차이 ÷ 그 사진 머리·얼굴의 밝기 범위. 이 이상만 그림 (고정값이면 어두운 웹캠에서 다 버려짐)
BAND = .02          # 밝기 잴 띠 두께 [얼굴 폭]
MIN_LEN = .15       # 최소 길이 [얼굴 폭]
JOIN = .04          # 이만큼 끊긴 곳은 이어 한 줄로 (같은 경계) [얼굴 폭]
CLEAR = .012        # 이 선 둘레의 v22 먹은 지움 [얼굴 폭]
W_LINE = (1.0, 1.3) # 굵기: 가장 가는 선 × (끝, 가운데)

_v26_ink_map, _v26_ink_strokes = X.ink_map, X.ink_strokes
_st = {}


def hairline(im, conf, hat, lm, fw, zone):
    """→ 이마 경계선 [점 (N,2) px]. 머리·피부 분할 경계 중 이마에 있고 사진에서 밝기 차이가 보이는 구간."""
    hair = (X.blur(conf[1], 3) > .5) & (hat < .5)
    skin = X.blur(conf[3], 3) > .5
    rim = hair & ~(cv2.erode(hair.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0)          # 머리 분할 가장자리
    edge = rim & (cv2.distanceTransform(1 - skin.astype(np.uint8), cv2.DIST_L2, 5) < NEAR * fw)  # 두 분할 사이 틈이 있어 거리로
    b = lm[V.BROW_UP]; x0, x1 = b[:, 0].min() - SIDE * fw, b[:, 0].max() + SIDE * fw
    yy, xx = np.indices(hair.shape)
    lid = np.vstack([lm[e] for e in V.EYE_UP])[:, 1].min()                     # 윗눈꺼풀 꼭대기
    edge &= (xx > x0) & (xx < x1) & (yy < lid - ABOVE_LID * fw)
    if zone is not None:
        edge &= ~(cv2.dilate(zone.astype(np.uint8), X.disk(.03 * fw)) > 0)
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255
    s = BAND * fw
    mean = lambda m: cv2.GaussianBlur(g * m, (0, 0), s) / (cv2.GaussianBlur(m.astype(np.float32), (0, 0), s) + 1e-4)
    lo, hi = np.percentile(g[hair | skin], (1, 99))
    seen = (mean(skin & ~hair) - mean(hair & ~skin)) > CONTRAST * max(hi - lo, .15)
    edge &= seen
    out = []
    for p in paths(edge.astype(np.uint8) * 255, JOIN * fw):
        if np.linalg.norm(np.diff(p, axis=0), axis=1).sum() >= MIN_LEN * fw:
            out.append(_smooth(p.astype(float), .01 * fw))
    return out


def ink_map(im, conf, hat, fw, Z):
    m, person, H, g = _v26_ink_map(im, conf, hat, fw, Z)
    _st.clear()
    lm = X.locate(im)
    if lm is None:
        return m, person, H, g
    zone = V._st.get('zone') if V._st.get('info', (False,))[0] else None
    lines = hairline(im, conf, hat, lm, fw, zone)
    if lines:
        c = np.zeros(m.shape, np.uint8)
        for p in lines:
            cv2.polylines(c, [np.rint(p).astype(np.int32)], False, 1, max(1, int(2 * CLEAR * fw)))
        keep = V6._st.get('face', np.zeros(m.shape, bool))
        m = m & ~((c > 0) & ~keep)
    _st['lines'] = lines
    return m, person, H, g


def ink_strokes(m, u, lo, hi):
    st = _v26_ink_strokes(m, u, lo, hi)
    for p in _st.get('lines', []):
        t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
        f = np.clip(np.minimum(t, t[-1] - t) / (.2 * t[-1]), 0, 1)
        st.append((p, lo * (W_LINE[0] + (W_LINE[1] - W_LINE[0]) * f), 'line'))
    return st


X.ink_map, X.ink_strokes = ink_map, ink_strokes
convert, paint, save = X.convert, X.paint, X.save


if __name__ == '__main__':
    from PIL import Image
    ap = argparse.ArgumentParser(); ap.add_argument('photos', nargs='+', type=Path); ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args(); a.out.mkdir(parents=True)
    h = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()[:16]
    log = [' '.join(['python3'] + sys.argv), f'code {h(__file__)} v22.6 {h(V6.__file__)} v22.5 {h(V.__file__)} xdog {h(X.__file__)}']
    for i, f in enumerate(a.photos):
        im = np.array(Image.open(f).convert('RGB'))[..., ::-1].copy()
        t = time.perf_counter(); crop, m, st, hair, mm = convert(im); t = time.perf_counter() - t
        d = a.out / f'{i}'; d.mkdir(); save(d, st, crop.shape)
        cv2.imwrite(str(d / 'crop.png'), crop); cv2.imwrite(str(d / 'result.png'), paint(st, crop.shape))
        line = f"{i} {f.name} convert {t:.2f}s strokes {len(st)} 이마 경계선 {len(_st.get('lines', []))}"
        print(line); log.append(line)
    (a.out / 'RUN.txt').write_text('\n'.join(log) + '\n')
