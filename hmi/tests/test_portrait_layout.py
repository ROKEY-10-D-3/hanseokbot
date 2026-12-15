"""붓 초상화 배치 (hmi/portrait.py layout): 글 칸이 쓰기 영역 안, 초상화 칸과 겹치지 않음, 글자 수 제한."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import portrait as P  # noqa: E402

AREA = (P.MARGIN, P.MARGIN, P.PAPER_W - P.MARGIN, P.PAPER_H - P.MARGIN)


def inside(c):
    x0, y0, x1, y1 = AREA
    return c['x'] >= x0 - 1e-6 and c['y'] >= y0 - 1e-6 and c['x'] + c['size'] <= x1 + 1e-6 \
        and c['y'] + P.INK_BOTTOM * c['size'] <= y1 + 1e-6


@pytest.mark.parametrize('text', ['손', '홍길동', '김 철수', '사랑해 대한민국', '가나다라마바사아'])
@pytest.mark.parametrize('direction', ['vertical', 'horizontal'])
def test_cells_inside_and_clear_of_portrait(text, direction):
    try:
        lay = P.layout(text, direction)
    except P.PortraitError:
        assert direction == 'horizontal' and len(text.replace(' ', '')) > 4    # 가로는 4글자 안팎까지
        return
    bx, by, bs = lay['box']
    assert bx >= P.MARGIN and bx + bs <= P.PAPER_W - P.MARGIN and by + bs <= P.PAPER_H - P.MARGIN + 1e-6
    assert [c['ch'] for c in lay['cells']] == list(text.replace(' ', ''))
    for c in lay['cells']:
        assert inside(c)
        assert c['size'] >= P.NAME_CELL_MIN
        assert c['x'] >= bx + bs + P.NAME_GAP - 1e-6                 # 초상화 칸 오른쪽
    last = lay['cells'][-1]
    assert last['y'] + P.INK_BOTTOM * last['size'] == pytest.approx(AREA[3], abs=0.02)   # 아래쪽 맞춤


def test_vertical_portrait_centered_in_free_width():
    lay = P.layout('홍길동')
    bx, _, bs = lay['box']
    free_right = lay['cells'][0]['x'] - P.NAME_GAP
    assert bx - P.MARGIN == pytest.approx(free_right - (bx + bs))


def test_too_long_is_refused():
    with pytest.raises(P.PortraitError):
        P.layout('가' * (P.NAME_MAX + 1))
