"""Exact segment membership, evaluated on an explicitly bounded pixel grid."""
from dataclasses import dataclass
import math
import numpy as np
import cairo
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.cairoPen import CairoPen
from scipy import ndimage as ndi


@dataclass(frozen=True)
class Grid:
    x0: float
    y0: float
    step: float
    width: int
    height: int

    @property
    def extent(self):
        return [self.x0, self.x0+self.width*self.step,
                self.y0+self.height*self.step, self.y0]


def segment_contains(x, y, a, b):
    """Union of c(t)+disk(r(t)), 0<=t<=1; a,b=(x,y,r).

    min_t [|q-tv|²-(r0+t*dr)²] <= 0. A concave/linear quadratic
    takes its minimum at an endpoint; a convex one may have an interior min.
    Includes containment, coincident centers and zero radii without tangents.
    """
    vx, vy, dr = b[0]-a[0], b[1]-a[1], b[2]-a[2]
    qx, qy = x-a[0], y-a[1]
    aa = vx*vx+vy*vy-dr*dr
    bb = -2*(qx*vx+qy*vy+a[2]*dr)
    cc = qx*qx+qy*qy-a[2]*a[2]
    val = np.minimum(cc, aa+bb+cc)
    if aa > 0:
        t = np.clip(-bb/(2*aa), 0, 1)
        val = np.minimum(val, (aa*t+bb)*t+cc)
    return val <= 1e-9


def glyph_bounds(glyphset, name):
    pen = BoundsPen(glyphset)
    glyphset[name].draw(pen)
    if pen.bounds is None:
        raise ValueError('Empty outline')
    x1,y1,x2,y2 = pen.bounds
    return x1,-y2,x2,-y1


def make_grid(bounds, paths, step, margin=20):
    if not math.isfinite(step) or step <= 0:
        raise ValueError('step must be finite and positive')
    x1,y1,x2,y2 = bounds
    for p in paths:
        if not len(p):
            continue
        r = p[:,2]/2
        x1=min(x1,float(np.min(p[:,0]-r))); x2=max(x2,float(np.max(p[:,0]+r)))
        y1=min(y1,float(np.min(p[:,1]-r))); y2=max(y2,float(np.max(p[:,1]+r)))
    pad=max(margin,4*step)
    left=math.floor((x1-pad)/step)*step; top=math.floor((y1-pad)/step)*step
    return Grid(left,top,step,math.ceil((x2+pad-left)/step),math.ceil((y2+pad-top)/step))


def target_mask(glyphset, name, grid, tolerance_px=0.05):
    """Native Béziers via BasePen (quadratic conversion + composite expansion).

    Cairo winding fill; no outline clipping, no font hinting. Binary center
    sampling, antialiasing disabled. Cairo flattening tolerance is in pixels.
    """
    surface = cairo.ImageSurface(cairo.FORMAT_A8,grid.width,grid.height)
    ctx=cairo.Context(surface)
    ctx.set_antialias(cairo.ANTIALIAS_NONE)
    ctx.set_fill_rule(cairo.FILL_RULE_WINDING)
    ctx.set_tolerance(tolerance_px)
    ctx.scale(1/grid.step,-1/grid.step)
    ctx.translate(-grid.x0,grid.y0)
    glyphset[name].draw(CairoPen(glyphset,ctx))
    ctx.set_source_rgba(1,1,1,1); ctx.fill(); surface.flush()
    data=np.frombuffer(surface.get_data(),dtype=np.uint8).reshape(grid.height,surface.get_stride())
    return data[:,:grid.width].copy() >= 128


def sweep_mask(path, grid):
    out=np.zeros((grid.height,grid.width),dtype=bool)
    if not len(path):
        return out
    p=np.array(path,dtype=float,copy=True); p[:,2]/=2
    if not np.isfinite(p).all() or (p[:,2]<0).any():
        raise ValueError('Path must have finite XY and nonnegative width')
    pairs=zip(p,p[1:]) if len(p)>1 else [(p[0],p[0])]
    for a,b in pairs:
        lo=np.minimum(a[:2]-a[2],b[:2]-b[2]); hi=np.maximum(a[:2]+a[2],b[:2]+b[2])
        ix0=max(0,int(math.floor((lo[0]-grid.x0)/grid.step)))
        iy0=max(0,int(math.floor((lo[1]-grid.y0)/grid.step)))
        ix1=min(grid.width,int(math.ceil((hi[0]-grid.x0)/grid.step))+1)
        iy1=min(grid.height,int(math.ceil((hi[1]-grid.y0)/grid.step))+1)
        x=grid.x0+(np.arange(ix0,ix1)+0.5)*grid.step
        y=grid.y0+(np.arange(iy0,iy1)+0.5)*grid.step
        out[iy0:iy1,ix0:ix1] |= segment_contains(x[None,:],y[:,None],a,b)
    return out


def topology(mask):
    components=int(ndi.label(mask,structure=np.ones((3,3)))[1])
    holes=ndi.binary_fill_holes(mask) & ~mask
    return components,int(ndi.label(holes)[1])


def compare(target, swept, step):
    ta=int(target.sum()); extra=int((swept & ~target).sum()); missing=int((target & ~swept).sum())
    union=int((target | swept).sum()); intersection=int((target & swept).sum())
    edge_t=target & ~ndi.binary_erosion(target)
    edge_s=swept & ~ndi.binary_erosion(swept)
    if not edge_t.any() or not edge_s.any():
        raise ValueError('Empty target or sweep boundary')
    dist_t=ndi.distance_transform_edt(~edge_t)*step
    dist_s=ndi.distance_transform_edt(~edge_s)*step
    distances=np.concatenate([dist_t[edge_s],dist_s[edge_t]])
    tc,th=topology(target); sc,sh=topology(swept)
    return {'target_area_fu2':ta*step**2,'sweep_area_fu2':int(swept.sum())*step**2,
            'excess_area_fu2':extra*step**2,'missing_area_fu2':missing*step**2,
            'excess_ratio':extra/ta,'missing_ratio':missing/ta,
            'iou':intersection/union,
            'boundary_mean_fu':float(distances.mean()),'boundary_p95_fu':float(np.percentile(distances,95)),
            'boundary_max_fu':float(distances.max()),
            'target_components_8':tc,'target_holes_4':th,
            'sweep_components_8':sc,'sweep_holes_4':sh}


def path_metrics(paths):
    lengths=[]; angles=[]; slopes=[]; jumps=[]
    for p in paths:
        v=np.diff(p[:,:2],axis=0); ds=np.linalg.norm(v,axis=1)
        dw=np.abs(np.diff(p[:,2])); lengths.extend(ds.tolist()); jumps.extend(dw.tolist())
        slopes.extend((dw[ds>1e-12]/ds[ds>1e-12]).tolist())
        if len(v)>1:
            valid=(ds[:-1]>1e-12)&(ds[1:]>1e-12)
            cos=(v[:-1]*v[1:]).sum(axis=1)[valid]/(ds[:-1]*ds[1:])[valid]
            angles.extend(np.degrees(np.arccos(np.clip(cos,-1,1))).tolist())
    return {'path_length_fu':float(sum(lengths)),
            'max_segment_length_fu':max(lengths,default=0),
            'max_turn_deg':max(angles,default=0),
            'turn_ge90_count':sum(a>=90 for a in angles),
            'max_abs_width_slope':max(slopes,default=0),
            'width_slope_gt075_count':sum(s>0.75 for s in slopes),
            'max_width_jump_fu':max(jumps,default=0)}
