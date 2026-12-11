"""robot.yaml must parse and keep the keys the scripts read."""
from pathlib import Path

import yaml

CFG = Path(__file__).resolve().parents[2] / 'config' / 'robot.yaml'


def test_robot_yaml_parses_with_required_keys():
    c = yaml.safe_load(CFG.read_text())
    r = c['robot']
    for k in ('id', 'model', 'tool', 'tcp', 'probe_tcp', 'probe_grip_width_mm', 'home_posj', 'orientation', 'speed', 'safe_height'):
        assert k in r, k
    assert set(r['speed']) >= {'travel_j', 'fine_l'}
    for k in ('size_mm', 'margin_mm', 'right_axis', 'down_axis'):
        assert k in c['paper'], k
    assert isinstance(c.get('tcps', {}), dict) and 'touch' in c and 'zero' in c
