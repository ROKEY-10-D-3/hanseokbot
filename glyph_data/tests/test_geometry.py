"""Geometric invariants and independent scalar/area oracles; no robot access."""
import numpy as np
import pytest
from scipy.optimize import minimize_scalar
from fontTools.pens.recordingPen import RecordingPen
from hangeul_audit.geometry import (Grid,segment_contains,sweep_mask,make_grid,
                                   target_mask,glyph_bounds,compare,topology)


def test_capsule_area_converges_to_analytic_area():
    path=np.array([[0,0,20],[100,0,20]])
    exact=2000+100*np.pi
    errors=[]
    for step in [2,1,0.5]:
        grid=make_grid((0,0,100,0),[path],step)
        area=sweep_mask(path,grid).sum()*step**2
        errors.append(abs(area-exact))
        assert abs(area-exact)<(200+20*np.pi)*step
    assert errors[-1]<errors[0]


def test_variable_radius_against_independent_scalar_minimizer():
    rng=np.random.default_rng(624)
    for a,b in [(np.array([1,2,3]),np.array([30,-15,11])),
                (np.array([0,0,30]),np.array([4,2,2])),
                (np.array([0,0,3]),np.array([3,0,0]))]:
        for q in rng.uniform(-45,45,(150,2)):
            def f(t): return np.sum((q-(a[:2]+t*(b[:2]-a[:2])))**2)-(a[2]+t*(b[2]-a[2]))**2
            optimized=minimize_scalar(f,bounds=(0,1),method='bounded')
            expected=min(f(0),f(1),optimized.fun)<=0
            assert bool(segment_contains(q[0],q[1],a,b))==expected


def test_reversal_and_subdivision_preserve_whole_movement():
    grid=Grid(-30,-30,0.7,160,160)
    p=np.array([[0,0,10],[60,35,30]])
    split=np.vstack([p[0],0.3*p[0]+0.7*p[1],p[1]])
    assert np.array_equal(sweep_mask(p,grid),sweep_mask(p[::-1],grid))
    assert np.array_equal(sweep_mask(p,grid),sweep_mask(split,grid))


@pytest.mark.parametrize('p',[
    [[0,0,30],[0,0,10]], # identical centers
    [[0,0,30],[2,0,10]], # contained circle, no outer tangent
    [[0,0,30],[10,0,10]], # internal tangency
])
def test_included_disks_equal_larger_single_point(p):
    grid=Grid(-25,-25,1,50,50)
    assert np.array_equal(sweep_mask(p,grid),sweep_mask([p[0]],grid))


def test_zero_width_and_degenerate_inputs():
    a=np.array([0.,0.,0.]); b=np.array([10.,0.,0.])
    assert segment_contains(5.,0.,a,b)
    assert not segment_contains(5.,0.1,a,b)
    grid=Grid(-10,-10,1,30,30)
    assert not sweep_mask([[0,0,0]],grid).any()
    assert not sweep_mask([],grid).any()
    with pytest.raises(ValueError): sweep_mask([[0,0,-1]],grid)


class Glyph:
    def __init__(self,recording): self.recording=recording
    def draw(self,pen): self.recording.replay(pen)


def rect(p,x1,y1,x2,y2,reverse=False):
    pts=[(x1,y1),(x2,y1),(x2,y2),(x1,y2)]
    if reverse: pts.reverse()
    p.moveTo(pts[0])
    for q in pts[1:]: p.lineTo(q)
    p.closePath()


def test_nonzero_hole_and_composite_transform():
    p=RecordingPen(); rect(p,0,0,100,100); rect(p,30,30,70,70,True)
    q=RecordingPen(); q.addComponent('ring',(1,0,0,1,150,0))
    gs={'ring':Glyph(p),'composite':Glyph(q)}
    grid=Grid(-10,-110,1,280,120)
    ring=target_mask(gs,'ring',grid)
    comp=target_mask(gs,'composite',grid)
    assert ring.sum()==8400 and comp.sum()==8400
    assert topology(ring)==(1,1)
    assert np.array_equal(ring[:,0:120],comp[:,150:270])
    assert glyph_bounds(gs,'composite')==(150,-100,250,0)


def test_same_direction_inner_contour_is_not_a_hole():
    p=RecordingPen(); rect(p,0,0,100,100); rect(p,30,30,70,70)
    mask=target_mask({'g':Glyph(p)},'g',Grid(-10,-110,1,120,120))
    assert mask.sum()==10000 and topology(mask)==(1,0)


def test_quadratic_outline_area_and_y_flip():
    p=RecordingPen(); p.moveTo((0,0));p.qCurveTo((100,0),(100,100));p.lineTo((0,100));p.closePath()
    mask=target_mask({'g':Glyph(p)},'g',Grid(-10,-110,0.5,240,240))
    assert abs(mask.sum()*0.25-25000/3)<30
    # Quadratic curve must be above the baseline after TTF Y inversion.
    assert not mask[220:,:].any()


def test_outside_ink_is_measured_and_not_clipped():
    p=np.array([[150,0,20],[200,0,20]])
    grid=make_grid((0,-100,100,0),[p],1)
    pen=RecordingPen(); rect(pen,0,0,100,100)
    target=target_mask({'g':Glyph(pen)},'g',grid)
    swept=sweep_mask(p,grid); m=compare(target,swept,1)
    assert m['iou']==0 and m['missing_ratio']==1
    assert m['excess_area_fu2']>1000


def test_curved_cubic_component_is_rendered():
    p=RecordingPen();p.moveTo((0,0));p.curveTo((0,100),(100,100),(100,0));p.closePath()
    gs={'g':Glyph(p)}; bounds=glyph_bounds(gs,'g')
    assert bounds==(0,-75,100,0)
    mask=target_mask(gs,'g',make_grid(bounds,[],0.5))
    # Integral y dx for this cubic is exactly 6000 square units.
    assert abs(mask.sum()*0.25-6000)<25
