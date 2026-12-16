"""options_lib: config/options.json 기본값·범위 검사·이력 (2026-12-15)"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import options_lib as O  # noqa: E402


def _write_text_parser():
    """write_text.main()의 argparse 부분만 꺼내 기본값을 본다 (로봇·설정 파일 없이).
    본체는 write_text_tilt.py (write_text.py는 같은 모듈을 가리키는 호환용 별칭, 12/15)"""
    src = (Path(__file__).resolve().parents[1] / 'write_text_tilt.py').read_text(encoding='utf-8')
    i, j = src.index('def main():'), src.index('    # 기본값 = config/options.json')
    ns = {}
    exec('import argparse\n__doc__ = ""\n' + src[i:j].replace('def main():', 'def _mk():') + '    return ap\n', ns)
    return ns['_mk']()


def test_defaults_match_write_text_argparse():
    ap = _write_text_parser()
    d = {a.dest: a.default for a in ap._actions}
    for k, v in O.defaults().items():
        if k in O.PORTRAIT_ONLY:
            continue
        assert k in d, k
        assert d[k] == v, (k, d[k], v)


def test_repo_options_json_is_valid_and_default():
    data = json.loads(O.OPTIONS_JSON.read_text(encoding='utf-8'))
    ok, errs = O.validate(data['write_text'])
    assert not errs
    assert O.load_options() == {**O.defaults(), **ok}


def test_range_check():
    assert O.check('speed', 6)[1] is None
    assert O.check('speed', 0.1)[1] and O.check('speed', 'x')[1]
    assert O.check('depth_max', None) == (None, None)
    assert O.check('warmup', 1)[1]                 # bool만
    assert O.check('nope', 1)[1]


def test_load_ignores_bad_values(tmp_path):
    p = tmp_path / 'options.json'
    p.write_text(json.dumps({'write_text': {'speed': 99, 'acc': 150, 'zzz': 1}}))
    warns = []
    v = O.load_options(p, warn=warns.append)
    assert v['speed'] == 6.0 and v['acc'] == 150.0 and len(warns) == 2


def test_save_keeps_history_and_refuses_bad(tmp_path):
    p = tmp_path / 'options.json'
    O.save_options({'speed': 7}, path=p)
    O.save_options({'speed': 8}, path=p)
    data = json.loads(p.read_text())
    assert data['write_text']['speed'] == 8.0 and data['version'] == 2
    assert len(list((tmp_path / 'history').glob('options_v1_*.json'))) == 1
    try:
        O.save_options({'speed': 0}, path=p)
        assert False
    except ValueError:
        pass
    assert json.loads(p.read_text())['write_text']['speed'] == 8.0


def test_save_is_atomic_no_tmp_left(tmp_path):
    """임시 파일에 쓰고 바꿔치기 (노드가 반쯤 쓰인 파일을 읽지 않게): 저장 뒤 .tmp가 남지 않고 내용이 온전함"""
    p = tmp_path / 'options.json'
    O.save_options({'speed': 7.0}, path=p, history=False)
    O.save_options({'speed': 8.0}, path=p, history=False)
    assert not (tmp_path / 'options.json.tmp').exists()
    assert O.load_options(p)['speed'] == 8.0


def test_end_choice():                             # 12/15 세로획 끝처리 D2 → D1 기본, options.json으로 고름
    assert O.defaults()['end'] == 'needle' and O.defaults()['needle_mm'] == 8.0
    assert O.check('end', 'hold') == ('hold', None) and O.check('end', 'off') == ('off', None)
    assert O.check('end', 'wave')[1] and O.check('end', 1)[1]
    assert O.check('needle_mm', 1.0)[1] and O.check('needle_mm', 5)[1] is None
