"""Independent checks for static ellipse evaluation used only in ZIP review."""
import math
import numpy as np
from scripts.review_check import ellipse_mask,nib_bounds
from hangeul_audit.geometry import Grid,segment_contains


def glyph(angle):
    return {'s':[{'p':[[0,0,0]],'n':[[0,0,0,80,20,angle]]}]}


def test_static_ellipse_area_and_rotation():
    grid=Grid(-60,-60,0.5,240,240)
    for angle in [0,0.37,math.pi/2]:
        m=ellipse_mask(glyph(angle),grid)
        assert abs(m.sum()*0.25-math.pi*40*10)<16
    assert np.array_equal(ellipse_mask(glyph(0),grid).T,ellipse_mask(glyph(math.pi/2),grid))


def test_rotated_ellipse_analytic_bounds():
    box=nib_bounds(glyph(math.pi/2))[0]
    assert np.allclose(box,[-10,-40,10,40])
    box=nib_bounds(glyph(math.pi/4))[0]
    half=math.sqrt((40**2+10**2)/2)
    assert np.allclose(box,[-half,-half,half,half])


def test_supplied_normal_quad_misses_valid_swept_ink():
    a=np.array([0.,0.,10.]); b=np.array([100.,0.,60.]);q=np.array([40.,33.])
    assert segment_contains(q[0],q[1],a,b)
    # At x=40, the supplied quad has |y|<=10+(60-10)*0.4=30.
    in_quad=0<=q[0]<=100 and abs(q[1])<=10+0.5*q[0]
    in_disks=np.linalg.norm(q-a[:2])<=a[2] or np.linalg.norm(q-b[:2])<=b[2]
    assert not in_quad and not in_disks
