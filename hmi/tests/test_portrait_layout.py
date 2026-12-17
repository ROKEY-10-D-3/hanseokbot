"""붓 초상화 배치 (hmi/portrait.py layout): 글 칸 20 mm 고정·줄 바꿈, 쓰기 영역 안, 초상화 칸과 겹치지 않음."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import portrait as P  # noqa: E402

AREA = (P.MARGIN, P.MARGIN, P.PAPER_W - P.MARGIN, P.PAPER_H - P.MARGIN)
TEXTS = ['손', '홍길동', '김 철수', '사랑해 대한민국', '가나다라마바사', '무궁화 삼천리', '가나다라마바사아']


def inside(c):
    x0, y0, x1, y1 = AREA
    return c['x'] >= x0 - 1e-6 and c['y'] >= y0 - 1e-6 and c['x'] + c['size'] <= x1 + 1e-6 \
        and c['y'] + P.INK_BOTTOM * c['size'] <= y1 + 1e-6


@pytest.mark.parametrize('text', TEXTS)
@pytest.mark.parametrize('direction', ['vertical', 'horizontal'])
def test_cells_inside_and_clear_of_portrait(text, direction):
    try:
        lay = P.layout(text, direction)
    except P.PortraitError:
        assert direction == 'horizontal'                       # 가로는 초상화 오른쪽 폭이 좁아 짧은 글만
        return
    bx, by, bs = lay['box']
    assert bx >= P.MARGIN - 1e-6 and bx + bs <= AREA[2] and by + bs <= AREA[3] + 1e-6
    assert [c['ch'] for c in lay['cells']] == list(text.replace(' ', ''))
    assert all(c['size'] == P.NAME_CELL for c in lay['cells'])   # 줄이지 않음
    for c in lay['cells']:
        assert inside(c)
        assert c['x'] >= bx + bs + P.NAME_GAP - 1e-6           # 초상화 칸 오른쪽
    assert max(c['y'] + P.INK_BOTTOM * c['size'] for c in lay['cells']) == pytest.approx(AREA[3], abs=0.02)   # 아래쪽 맞춤


def test_vertical_wraps_by_word_right_to_left():
    lay = P.layout('사랑해 대한민국')
    assert lay['lines'] == ['사랑해', '대한민국']
    first = [c for c in lay['cells'] if c['ch'] in '사랑해']
    second = [c for c in lay['cells'] if c['ch'] in '대한민국']
    assert {c['x'] for c in first} == {AREA[2] - P.NAME_CELL}                    # 첫 열이 오른쪽 끝
    assert all(c['x'] == pytest.approx(AREA[2] - P.NAME_CELL * (1 + P.NAME_LINE)) for c in second)   # 다음 열은 왼쪽
    assert P.layout('가나다라마바사')['lines'] == ['가나다라', '마바사']          # 긴 어절은 고르게 (6+1 아님)


def test_portrait_centered_on_paper():
    """12/17: 글을 써도 그림은 종이 가운데. 글이 2열이라 겹치면 글 왼쪽 5 mm에 붙임"""
    for t in ('', '홍길동'):
        bx, _, bs = P.layout(t)['box']
        assert bx + bs / 2 == pytest.approx(P.PAPER_W / 2)
    lay = P.layout('사랑해 대한민국')
    bx, _, bs = lay['box']
    assert bx + bs + P.NAME_GAP == pytest.approx(min(c['x'] for c in lay['cells']))


def test_too_long_is_refused():
    with pytest.raises(P.PortraitError):
        P.layout('가' * (P.NAME_MAX + 1))
    with pytest.raises(P.PortraitError):
        P.layout('가나다 라마바 사아자')                        # 어절마다 한 열 → 3열
