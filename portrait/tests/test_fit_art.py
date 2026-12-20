"""Full-sheet CLI geometry and offline planning. No robot, network or face models."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fit_art


@pytest.mark.parametrize('extent,turn', [((150, 90), False), ((90, 150), True), ((80, 80), False)])
def test_orientation_preserves_shape(extent, turn):
    xy = np.array([[18, 35], [18 + extent[0], 35], [18, 35 + extent[1]]])
    transform, scale, clockwise = fit_art.fit(xy, [210, 148], 25, 1)
    assert clockwise == turn
    pts = transform(xy)
    np.testing.assert_allclose(np.linalg.norm(pts[1:] - pts[0], axis=1), np.array(extent) * scale)
    assert np.linalg.det(pts[1:] - pts[0]) > 0
    np.testing.assert_allclose(pts.min(0) + pts.max(0), [210, 148])
    assert pts.min() == pytest.approx(26.)


def test_tall_design_on_wide_canvas_uses_long_axis():
    writer = fit_art.hmi._robot_writer()
    if writer.ws['workspace']['size_mm'] != [210, 148]:
        pytest.skip('A5 landscape calibration required')
    image = np.full((420, 720, 3), 255, np.uint8)
    cv2.line(image, (80, 40), (80, 370), (0, 0, 0), 3)
    cv2.line(image, (80, 370), (184, 370), (0, 0, 0), 3)
    job, groups, report = fit_art.plan(image, writer)
    assert report['clockwise_deg'] == 90
    margin = report['margin_mm']
    assert margin <= report['minimum_clearance_mm'] < margin + .5
    assert report['ink_mm'][0] > 210 - 2*margin - 4
    assert len(groups) == job['total']
    assert set(job['name']['cells']) == set()


def test_photo_keeps_separate_feature_paths():
    writer = fit_art.hmi._robot_writer()
    image = np.full((320, 500, 3), 255, np.uint8)
    cv2.line(image, (20, 80), (470, 80), (0, 0, 0), 3)
    features = [(np.array([[x, 130.], [x+18, 133.]]), np.ones(2), 'line') for x in (100, 350)]
    job, groups, report = fit_art.plan(image, writer, features)
    assert len(groups) == job['total'] == 3
    assert report['minimum_clearance_mm'] >= report['margin_mm']


@pytest.mark.parametrize('draw', [False, True])
def test_cli_draw_only_on_request(tmp_path, monkeypatch, draw):
    import json
    image = np.full((120, 200, 3), 255, np.uint8)
    cv2.line(image, (15, 25), (165, 90), (0, 0, 0), 2)
    source = tmp_path / '부모님 선화'
    source.write_bytes(cv2.imencode('.png', image)[1].tobytes())
    out = tmp_path / '이번 작업'
    calls = []
    monkeypatch.setattr(fit_art.os, 'execv', lambda exe, argv: calls.append(argv))
    monkeypatch.setattr(sys, 'argv', ['fit_art.py', str(source), '--out', str(out)] + (['--draw'] if draw else []))
    fit_art.main()
    assert json.loads((out / 'job.json').read_text())['total'] > 0
    assert (tmp_path / '부모님 선화_예상.png').read_bytes() == (out / 'upright.png').read_bytes()
    script = fit_art.hmi.ROOT / 'ros2_ws/tools/draw_portrait.py'
    assert calls == ([[sys.executable, str(script), str(out / 'job.json')]] if draw else [])


def test_extension_resolution(tmp_path):
    path = tmp_path / '선화'
    with pytest.raises(ValueError, match='찾을 수 없습니다'):
        fit_art.resolve_image(path)
    png = path.with_suffix('.PNG')
    png.touch()
    assert fit_art.resolve_image(path) == png
    path.with_suffix('.jpg').touch()
    with pytest.raises(ValueError, match='여러 개'):
        fit_art.resolve_image(path)
    assert fit_art.resolve_image(png) == png
    path.touch()
    assert fit_art.resolve_image(path) == path


def test_preview_preserves_existing_file(tmp_path):
    from_image = tmp_path / '가족.봄.jpg'
    preview = tmp_path / 'upright.png'
    preview.write_bytes(b'new')
    existing = tmp_path / '가족.봄_예상.png'
    existing.write_bytes(b'old')
    target = fit_art.save_preview(from_image, preview)
    assert target.name == '가족.봄_예상_2.png'
    assert target.read_bytes() == b'new'
    assert existing.read_bytes() == b'old'
