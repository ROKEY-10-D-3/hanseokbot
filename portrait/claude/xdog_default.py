"""기본 선화 = v22.8 (2026-12-17 사용자 결정). 사이트(hmi/portrait.py)가 쓰는 입구.

v22.5~v22.8 파일은 사진 한 장을 큰 크기로 바꾸는 용도라 사이트의 실시간 미리보기에 그대로 쓰면
  ① 따로 긋는 선(턱·이마 경계·앞머리 눈썹)이 미리보기에 안 보이고, 찍으면 미리보기 크기(640)의 좌표 그대로 큰 그림에 찍힘
  ② 굵기·간격 [mm]가 큰 크기(1440) 기준이라 미리보기에서 2배 넘게 굵음
  ③ 캐릭터·그림을 바꿀 때 앞 사람 얼굴의 턱선이 섞임
→ draw()에서 따로 긋는 선을 머릿결 획과 같이 넘기고, 계산하는 동안만 크기를 맞추고, 끝나면 앞 사진 계산을 지운다.
되돌리기: HANSEOK_PORTRAIT=v22 (hmi/portrait.py).  이 모듈과 v22 단독(xdog_portrait)을 한 프로세스에서 같이 쓰지 말 것.
"""
import numpy as np

import xdog_v22_8 as V8

X, V7, V6, V5 = V8.X, V8.V7, V8.V6, V8.V
_draw, _locate, _lines, _clumps = X.draw, X.locate, V8.ink_strokes, V6.clumps
X.ink_strokes = V5._ink_strokes                                   # 먹 → 획은 v22 그대로 (따로 긋는 선은 draw에서)
_lm = {}                                                          # 한 장 계산 안에서만


def locate(im):
    """한 장에 네 번 부르던 얼굴 자리 찾기를 한 번만"""
    if _lm.get('im') is not im:
        _lm.update(im=im, lm=_locate(im))
    return _lm['lm']


def clumps():
    """머리 덩어리 나누기도 한 장에 한 번만"""
    if 'clumps' not in _lm:
        _lm['clumps'] = _clumps()
    return _lm['clumps']


def clear():
    _lm.clear()
    for m in (V5, V6, V7, V8):
        m._st.clear()


def draw(im, size, fast=False, scope='face'):
    if scope == X.PICTURE:
        return _draw(im, size, fast, scope)
    big = X.W
    X.W = size                                                    # mm ↔ px 환산을 지금 크기로
    try:
        im, m, hair, fw, at, weight = _draw(im, size, fast, scope)
        lo, hi = (v * size / X.BOX for v in X.W_MM)
        return im, m, _lines(np.zeros(m.shape, bool), fw / 400, lo, hi) + hair, fw, at, weight
    finally:
        X.W = big
        clear()


X.locate, X.draw, V6.clumps = locate, draw, clumps
convert, live, paint, paint_ink, save = X.convert, X.live, X.paint, X.paint_ink, X.save
BOX, PICTURE = X.BOX, X.PICTURE
