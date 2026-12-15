import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paper_layout as P  # noqa: E402
import workspace_lib as W  # noqa: E402
import write_text_tilt as T  # noqa: E402

S = P.PaperSpec()
AX, AY, AW, AH = S.area                                       # 25, 25, 160, 98 (12/15 여백 20 → 25)
FULL18 = '무궁화삼천리화려강산대한사람대한으로'                # 띄어쓰기 없는 18자 = 최대 칸 (모든 글자 데이터 있음)
CASES = {'1자': '봇', '6자': '대한민국만세', '띄어쓰기': '사랑해 대한민국', '18자': FULL18,
         '띄어쓰기 17칸': '무궁화 삼천리 화려강산 대한사람'}


def text_cells(r):
    return r['cells']


def ws():
    f = W.frame_from_anchor((420.0, 108.0), [210, 148], 20, '+x', '-y')   # 기준점은 20 mm 안쪽에서 가르침
    f['margin_mm'] = S.margin                                                # 쓰기 여백은 25 (12/15, calibrate와 같은 방식)
    return {'workspace': {**f, 'plane': {'a': 0.0, 'b': 0.0, 'c': 30.0}}, 'pen': {'length_mm': 95.0}}


def test_spec_matches_layout_json_and_robot_yaml():
    root = Path(__file__).resolve().parents[3]
    assert (S.cols, S.rows, S.max_cells, S.line) == (6, 3, 18, pytest.approx(28.75))
    j = P.spec_from_layout_json(root / 'hmi/static/layout.json')
    assert (j.cols, j.rows, j.cell, j.margin) == (6, 3, 25.0, 25.0) and j.line == pytest.approx(28.75)
    pytest.importorskip('yaml')
    y = P.spec_from_robot_yaml(root / 'ros2_ws/config/robot.yaml')
    assert (y.cols, y.rows, y.max_cells) == (S.cols, S.rows, S.max_cells)
    assert T.grid((210, 148), 25, 25) == (S.cols, S.rows)


@pytest.mark.parametrize('text', list(CASES.values()))
def test_top_left_is_same_as_write_text_layout(text):
    r = P.arrange(text, mode='top_left', spec=S)
    robot = [(u, v) for ch, (_, _, u, v) in zip(text, T.layout(ws(), len(text), 25.0)) if ch != ' ']
    assert [P.to_robot(c, S)[:2] for c in text_cells(r)] == pytest.approx(robot)


@pytest.mark.parametrize('mode', P.MODES)
@pytest.mark.parametrize('label', list(CASES))
def test_every_case_fits(mode, label):
    r = P.arrange(CASES[label], S, mode)
    assert r['ok'], (mode, label, r['errors'])
    assert len(text_cells(r)) == len(CASES[label].replace(' ', ''))
    x0, y0, x1, y1 = r['bbox']
    assert x0 >= AX - 1e-6 and y0 >= AY - 1e-6 and x1 <= AX + AW + 1e-6 and y1 <= AY + AH + 1e-6


def test_one_char_center_is_in_the_middle():
    c, = text_cells(P.arrange('봇', spec=S))
    assert c['x'] + 12.5 == pytest.approx(105.0)                      # 가로 가운데 = 종이 가운데
    assert c['y'] + S.ink_bottom * 25 / 2 == pytest.approx(74.0)       # 먹 범위 세로 가운데 = 종이 가운데
    t, = text_cells(P.arrange('봇', mode='top_left', spec=S))
    assert (t['x'], t['y']) == (25.0, 25.0)                             # 예전 방식은 왼쪽 위 구석 (여백 25)


def test_six_chars_one_line_centered_uses_full_width():
    r = P.arrange('대한민국만세', spec=S)
    xs = [c['x'] for c in text_cells(r)]
    assert r['lines'] == ['대한민국만세'] and xs[0] == pytest.approx(30.0)   # 25 + (160 − 150) / 2 = 30 → 쏠림 없음
    assert P.arrange('대한민국만세', mode='top_left', spec=S)['bbox'][2] == pytest.approx(175.0)   # 왼쪽 위부터면 오른쪽 10 mm 빔


def test_space_breaks_line_by_word_and_is_not_drawn():
    r = P.arrange('사랑해 대한민국', spec=S)
    assert r['lines'] == ['사랑해', '대한민국'] and r['wrap'] == 'word'
    assert P.arrange('사랑해 대한민국', mode='top_left', spec=S)['lines'] == ['사랑해 대한', '민국']   # 어절이 잘림
    one = P.arrange('가 나', spec=S)                                       # 한 줄 안의 띄어쓰기 = 반 칸
    a, b = text_cells(one)
    assert b['x'] - a['x'] == pytest.approx(37.5)
    assert one['cells'][0]['x'] == pytest.approx(AX + (AW - 62.5) / 2)


def test_word_wrap_is_balanced_no_orphan_last_char():
    # 여백 25(쓰기 폭 160 mm)부터 '3자 + 띄어쓰기 + 3자' = 6.5칸(162.5 mm)은 한 줄에 안 들어감 (여백 20이면 들어갔음)
    assert P.arrange('하늘과 바람과 별과 시', spec=S)['lines'] == ['하늘과', '바람과', '별과 시']
    assert P.arrange('하늘과 바람과 별과 시', spec=P.PaperSpec(margin=20.0))['lines'] == ['하늘과 바람과', '별과 시']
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


def test_name_only_is_written_like_text_in_the_middle():
    r = P.arrange('한석봇', spec=S)
    assert r['lines'] == ['한석봇'] and all(c['size'] == 25.0 for c in r['cells'])
    x0, y0, x1, y1 = r['bbox']
    assert ((x0 + x1) / 2, (y0 + y1) / 2) == pytest.approx((105.0, 74.0))


def test_input_is_cleaned_and_bad_mode_rejected():
    assert P.arrange('  사랑해   대한민국 ', spec=S)['lines'] == ['사랑해', '대한민국']
    assert not P.arrange('', S)['ok'] and P.arrange('  ', S)['errors'] == ['문구가 비어 있음']
    bad = P.arrange('abc 가!', S)
    assert not bad['ok'] and bad['errors'] == ['완성형 한글·띄어쓰기만 쓸 수 있음: ! a b c']
    assert P.arrange('ㅡ', S, hangul_only=False)['ok']
    with pytest.raises(ValueError):
        P.arrange('봇', mode='right')
