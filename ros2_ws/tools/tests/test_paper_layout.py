import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paper_layout as P  # noqa: E402
import workspace_lib as W  # noqa: E402
import write_text as T  # noqa: E402

S = P.PaperSpec()
AX, AY, AW, AH = S.area                                       # 20, 20, 170, 108
FULL18 = '동해물과백두산이마르고닳도록하느님이'                # 띄어쓰기 없는 18자 = 최대 칸
CASES = {'1자': '봇', '6자': '대한민국만세', '띄어쓰기': '사랑해 대한민국', '18자': FULL18,
         '띄어쓰기 17칸': '동해물과 백두산이 마르고 닳도록'}


def text_cells(r):
    return [c for c in r['cells'] if c['role'] == 'text']


def name_cells(r):
    return [c for c in r['cells'] if c['role'] == 'name']


def ws():
    f = W.frame_from_anchor((420.0, 108.0), [210, 148], 20, '+x', '-y')
    return {'workspace': {**f, 'plane': {'a': 0.0, 'b': 0.0, 'c': 30.0}}, 'pen': {'length_mm': 95.0}}


def test_spec_matches_layout_json_and_robot_yaml():
    root = Path(__file__).resolve().parents[3]
    assert (S.cols, S.rows, S.max_cells, S.line) == (6, 3, 18, pytest.approx(28.75))
    j = P.spec_from_layout_json(root / 'hmi/static/layout.json')
    assert (j.cols, j.rows, j.cell, j.margin) == (6, 3, 25.0, 20.0) and j.line == pytest.approx(28.75)
    pytest.importorskip('yaml')
    y = P.spec_from_robot_yaml(root / 'ros2_ws/config/robot.yaml')
    assert (y.cols, y.rows, y.max_cells) == (S.cols, S.rows, S.max_cells)
    assert T.grid((210, 148), 20, 25) == (S.cols, S.rows)


@pytest.mark.parametrize('text', list(CASES.values()))
def test_top_left_is_same_as_write_text_layout(text):
    r = P.arrange(text, mode='top_left', spec=S)
    robot = [(u, v) for ch, (_, _, u, v) in zip(text, T.layout(ws(), len(text), 25.0)) if ch != ' ']
    assert [P.to_robot(c, S)[:2] for c in text_cells(r)] == pytest.approx(robot)


@pytest.mark.parametrize('mode', P.MODES)
@pytest.mark.parametrize('label', list(CASES))
def test_every_case_fits_with_and_without_name(mode, label):
    for name in ('', '한석봇'):
        r = P.arrange(CASES[label], name, S, mode)
        assert r['ok'], (mode, label, name, r['errors'])
        assert len(text_cells(r)) == len(CASES[label].replace(' ', ''))
        assert len(name_cells(r)) == len(name)
        x0, y0, x1, y1 = r['bbox']
        assert x0 >= AX - 1e-6 and y0 >= AY - 1e-6 and x1 <= AX + AW + 1e-6 and y1 <= AY + AH + 1e-6


def test_one_char_center_is_in_the_middle():
    c, = text_cells(P.arrange('봇', spec=S))
    assert c['x'] + 12.5 == pytest.approx(105.0)                      # 가로 가운데 = 종이 가운데
    assert c['y'] + S.ink_bottom * 25 / 2 == pytest.approx(74.0)       # 먹 범위 세로 가운데 = 종이 가운데
    t, = text_cells(P.arrange('봇', mode='top_left', spec=S))
    assert (t['x'], t['y']) == (20.0, 20.0)                             # 지금 방식은 왼쪽 위 구석


def test_six_chars_one_line_centered_uses_full_width():
    r = P.arrange('대한민국만세', spec=S)
    xs = [c['x'] for c in text_cells(r)]
    assert r['lines'] == ['대한민국만세'] and xs[0] == pytest.approx(30.0)   # (170 − 150) / 2 = 10 → 오른쪽 20 mm 쏠림 없음
    assert P.arrange('대한민국만세', mode='top_left', spec=S)['bbox'][2] == pytest.approx(170.0)   # 지금은 오른쪽 20 mm 빔


def test_space_breaks_line_by_word_and_is_not_drawn():
    r = P.arrange('사랑해 대한민국', spec=S)
    assert r['lines'] == ['사랑해', '대한민국'] and r['wrap'] == 'word'
    assert P.arrange('사랑해 대한민국', mode='top_left', spec=S)['lines'] == ['사랑해 대한', '민국']   # 어절이 잘림
    one = P.arrange('가 나', spec=S)                                       # 한 줄 안의 띄어쓰기 = 반 칸
    a, b = text_cells(one)
    assert b['x'] - a['x'] == pytest.approx(37.5)
    assert one['cells'][0]['x'] == pytest.approx(AX + (AW - 62.5) / 2)


def test_word_wrap_is_balanced_no_orphan_last_char():
    assert P.arrange('하늘과 바람과 별과 시', spec=S)['lines'] == ['하늘과 바람과', '별과 시']
    assert P.arrange('가나다라마바사아', spec=S)['lines'] == ['가나다라', '마바사아']      # 긴 어절은 6+2가 아니라 고르게



def test_eighteen_chars_three_full_lines_all_modes():
    for mode in P.MODES:
        r = P.arrange(FULL18, spec=S, mode=mode)
        assert r['lines'] == [FULL18[:6], FULL18[6:12], FULL18[12:]]


def test_word_wrap_falls_back_to_char_wrap_when_too_many_lines():
    text = '가나다 라마바사 아자차카 타파하거'                        # 18칸이지만 어절 단위면 4줄
    assert len(text) == 18 and len(P._wrap_words(text, S)) == 4
    r = P.arrange(text, spec=S)
    assert r['ok'] and r['wrap'] == 'char' and len(r['lines']) == 3


def test_overflow_is_reported_not_silently_cut():
    r = P.arrange(FULL18 + '가', spec=S)
    assert not r['ok'] and '최대 3줄' in r['errors'][0]
    assert not P.arrange(FULL18 + '가', mode='top_left', spec=S)['ok']
    assert not P.arrange('봇', '가나다라마바사아자', S)['ok']                   # 이름 9자 × 20 mm > 170 mm


def test_name_is_smaller_below_right_of_text():
    r = P.arrange('사랑해 대한민국', '한석봇', S)
    t, n = text_cells(r), name_cells(r)
    assert all(c['size'] == pytest.approx(20.0) for c in n)              # 이름 칸 = 0.8 × 25
    assert n[-1]['x'] + 20 == pytest.approx(max(c['x'] + 25 for c in t))  # 오른쪽 끝 맞춤
    assert n[0]['y'] == pytest.approx(max(c['y'] for c in t) + 25.5 + S.name_gap)   # 마지막 줄 먹 아래 + 간격
    x0, y0, x1, y1 = r['bbox']
    assert (y0 + y1) / 2 == pytest.approx(74.0)                           # 문구+이름 덩어리가 세로 가운데


def test_name_wider_than_text_is_centered_under_it():
    r = P.arrange('봇', '한석봇', S)
    n = name_cells(r)
    assert (n[0]['x'] + n[-1]['x'] + 20) / 2 == pytest.approx(105.0)


def test_name_fits_below_three_full_lines():
    for mode in P.MODES:
        r = P.arrange(FULL18, '한석봇', S, mode)
        assert r['ok'], (mode, r['errors'])
        assert min(c['y'] for c in name_cells(r)) > max(c['y'] for c in text_cells(r)) + 25.5


def test_input_is_cleaned_and_bad_mode_rejected():
    assert P.arrange('  사랑해   대한민국 ', spec=S)['lines'] == ['사랑해', '대한민국']
    assert P.arrange('', '한석봇', S)['ok']
    with pytest.raises(ValueError):
        P.arrange('봇', mode='right')
