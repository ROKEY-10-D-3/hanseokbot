"""사진의 종류나 얼굴 모델에 의존하지 않는 윤곽선 변환."""
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import face_lines as f


def test_non_face_and_export(tmp_path):
    photo = np.full((240,360,3),255,np.uint8)
    cv2.rectangle(photo,(80,60),(280,160),(0,0,0),-1)
    path = tmp_path/'rectangle.png'
    cv2.imwrite(str(path),photo)
    out = tmp_path/'result'
    f.convert(path,out,68,.25,2)
    job = json.loads((out/'job.json').read_text())
    paths = job['portrait']['strokes']
    assert job['total'] == len(paths) == len(ET.parse(out/'face.svg').getroot())
    assert job['portrait']['pen_up_between']
    pts = np.vstack(paths)
    assert np.ptp(pts[:,0]) == pytest.approx(68)
    assert np.ptp(pts[:,1]) == pytest.approx(34,abs=1)
    assert np.allclose(pts[:,2],.25)
    assert cv2.imread(str(out/'render.png'),0).min() < 50


def test_flat_image():
    with pytest.raises(ValueError, match='윤곽'):
        f.build(np.zeros((128,128,3),np.uint8),60,.3)


@pytest.mark.parametrize('width, pen', [(0,.25),(60,float('nan'))])
def test_invalid_units(width,pen):
    with pytest.raises(ValueError):
        f.build(None,width,pen)


def test_highlight_lifts_pen():
    paths = f.reserve_highlight([np.array([[0.,0.],[20.,0.]])],np.array([10.,0.]),3)
    assert len(paths)==2
    assert paths[0][:,0].max() <= 7
    assert paths[1][:,0].min() >= 13


def test_dark_marks_on_light_surface():
    im = np.full((260,320,3),220,np.uint8)
    cv2.ellipse(im,(145,115),(38,8),-10,0,360,(96,106,125),-1)
    cv2.ellipse(im,(145,155),(35,7),-10,0,360,(35,35,40),-1)
    cover, paths = f.tone_paths(im,2.5)
    assert paths and cover[115,145]
    assert not cover[:70].any()
    assert all(len(p)>1 and np.isfinite(p).all() for p in paths)
