import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'export_available_chars.py'


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True)


def test_exports_only_hangul_syllables_with_strokes(tmp_path):
    glyphs = {'가': {'s': [[[0, 0, 1]]]}, '나': {'s': []}, 'A': {'s': [[[0, 0, 1]]]}, 'ㄱ': {'s': [[[0, 0, 1]]]},
              '힣': {'s': [[[1, 1, 1]]]}}
    (tmp_path / 'g.json').write_text(json.dumps(glyphs, ensure_ascii=False))
    adopted = tmp_path / 'adopted.json'
    adopted.write_text(json.dumps({'name': 't', 'robot_glyphs': str(tmp_path / 'g.json')}))
    out = tmp_path / 'out.json'
    assert run('--adopted', adopted, '--out', out).returncode == 0
    d = json.loads(out.read_text())
    assert d['chars'] == '가힣' and d['count'] == 2
    assert run('--adopted', adopted, '--out', out, '--check').returncode == 0
    glyphs['나']['s'] = [[[0, 0, 1]]]
    (tmp_path / 'g.json').write_text(json.dumps(glyphs, ensure_ascii=False))
    assert run('--adopted', adopted, '--out', out, '--check').returncode == 1
