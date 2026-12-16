"""사진의 색 경계와 국소 명암을 추적해 단색 SVG와 종이 좌표의 획을 만든다."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import cv2
import numpy as np

import photoline
from vectorize import Stroke, simplify


def reserve_highlight(paths, center, radius):
    """하이라이트가 있는 구간에서는 SVG와 종이 경로 모두 펜을 든다."""
    sections = []
    for path in paths:
        if np.any(center+radius < path.min(0)) or np.any(center-radius > path.max(0)):
            sections.append(path)
            continue
        length = np.r_[0,np.cumsum(np.linalg.norm(np.diff(path,axis=0),axis=1))]
        u = np.linspace(0,length[-1],int(length[-1]*2)+2)
        dense = np.column_stack([np.interp(u,length,c) for c in path.T])
        keep = np.linalg.norm(dense-center,axis=1) > radius
        for i,j in np.flatnonzero(np.diff(np.r_[False,keep,False])).reshape(-1,2):
            if j-i>3:
                sections.append(simplify(dense[i:j],.1))
    return sections


def tone_paths(src, spacing):
    """밝은 바탕 안의 가늘고 짙은 무늬를 같은 위치의 펜 획으로 바꾼다."""
    def disk(size):
        return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size,size))

    gray = cv2.cvtColor(src,cv2.COLOR_BGR2GRAY).astype(np.float32)
    gray = cv2.GaussianBlur(gray,(0,0),1.2)
    base = cv2.morphologyEx(gray,cv2.MORPH_CLOSE,disk(43))
    interior = cv2.erode(base,disk(23)) > 100
    # 가까운 이웃과 넓은 바탕을 함께 비교해 완만한 그늘을 억제한다.
    diff = 1.6*(cv2.GaussianBlur(gray,(0,0),6)-gray) + .32*(base-gray)
    mask = cv2.morphologyEx((interior & (diff>30)).astype(np.uint8),cv2.MORPH_CLOSE,disk(5))
    _, labels, stats, centers = cv2.connectedComponentsWithStats(mask)
    # 주변에도 짙은 선이 있는 곳만 보정해 외곽의 고립된 그림자를 보호한다.
    groups = np.flatnonzero((stats[:,4] >= 350) & (stats[:,2] >= 1.25*stats[:,3])
                            & (stats[:,2] <= 155) & (stats[:,3] <= 65))
    replace = np.zeros_like(mask)
    ink = np.zeros_like(mask)
    paths = []
    glints = []
    for i,(x,y,w,h,area) in enumerate(stats[1:],1):
        if area < 90 or w < 1.35*h or w > 155 or h > 65:
            continue
        if not np.any((groups != i) & (np.linalg.norm(centers[groups]-centers[i],axis=1) < 105)):
            continue
        box = np.s_[y:y+h,x:x+w]
        sel = labels[box] == i
        strength = diff[box][sel]
        peak = np.percentile(strength,95)
        colors = src[box][sel].mean(0)
        red = colors[2]-colors[1]
        if red < 0 or peak < 45 or np.median(strength)<41:
            continue
        # 부드럽고 긴 명암은 중심선을 구하고 횡단면에 맞춰 결을 남긴다.
        if w>34 and peak<115:
            ys,xs = np.nonzero(sel)
            cols = np.unique(xs)
            mid = np.array([np.median(ys[xs==u]) for u in cols])
            depth = np.bincount(xs)[cols]
            p = photoline._smooth(np.column_stack([cols+x,mid+y]),4)
            if red>52 or area/w<6:
                paths.append(simplify(p,.3))
            else:
                slope = np.sign(depth[len(depth)//2:].mean()-depth[:len(depth)//2].mean())
                for j in np.arange(2,len(p)-1,max(2.,spacing*1.38)).astype(int):
                    radius = np.median(depth[max(0,j-4):j+5])*.32
                    radius *= min(1., .35+min(j,len(p)-j)/(.18*len(p)))
                    if radius < 1:
                        continue
                    dx = slope*min(radius*.55,spacing)
                    paths.append(np.array([p[j]+[-dx,radius],p[j]+[dx*.35,0],p[j]+[dx,-radius]]))
            replace[box][sel] = 1
            continue
        threshold = np.clip(peak*.47,38,68)
        dark = gray[box][sel].min()
        if dark < 55 and red < 55:
            # 검은 무늬 안에서 실제로 국소 밝기 피크가 검출된 경우에만
            # 반사광을 보존한다. 바깥 배경의 밝은 점은 제외한다.
            patch = cv2.cvtColor(src[box],cv2.COLOR_BGR2GRAY).astype(np.float32)
            surround = cv2.GaussianBlur(patch,(0,0),3)
            peak_map = np.where((surround<86) & (cv2.dilate(sel.astype(np.uint8),disk(7))>0), patch-surround, 0.)
            iy,ix = np.unravel_index(peak_map.argmax(),peak_map.shape)
            if peak_map[iy,ix]>45 and spacing < 5:
                glints.append(np.array([ix+x,iy+y]))
            ink[box][sel & (gray[box]<62)] = 1
            # 진한 무늬 아래의 가는 경계는 원래 사진선을 보존한다.
            core = (diff[box] > 60) & sel
            replace[box][core] = 2
            ink[box][sel & (diff[box]>threshold)] = 1
            continue
        if red>65:
            threshold *= .87
        ink[box][sel & (diff[box]>threshold)] = 1
        replace[box][sel] = 2 if red<65 else 1
    # 먹 속 반사광은 밝은 화소만 남긴다. 어두운 내부의 작은 구멍은 메운다.
    ink = cv2.morphologyEx(ink,cv2.MORPH_CLOSE,disk(3))
    _, holes, regions, _ = cv2.connectedComponentsWithStats(1-ink)
    small = regions[:,cv2.CC_STAT_AREA] < 75
    small[0] = False
    ink[small[holes] & (gray<85)] = 1
    ink = (cv2.GaussianBlur(ink.astype(np.float32),(0,0),1.4)>.46).astype(np.uint8)
    dist = cv2.distanceTransform(ink,cv2.DIST_L2,5)
    # 가는 무늬는 중심선, 넓은 먹은 내부 등거리 곡선으로 채운다.
    for p in photoline.paths(ink, 4):
        if len(p) >= 9:
            paths.append(simplify(photoline._smooth(p,2.1),.25))
    for radius in np.arange(max(1.,spacing*.65),dist.max(),max(1.,spacing*.9)):
        for contour in cv2.findContours((dist>=radius).astype(np.uint8),cv2.RETR_LIST,cv2.CHAIN_APPROX_NONE)[0]:
            if len(contour) >= 12:
                p = contour[:,0]
                q = photoline._smooth(np.vstack([p,p[0]]),1.3)
                paths.append(simplify(np.vstack([q,q[0]]),.24))
    solid = ink.copy()
    solid[small[holes]] = 1
    clearance = cv2.distanceTransform(solid,cv2.DIST_L2,5)
    for center in glints:
        radius = min(1.25*spacing, clearance[center[1],center[0]]-.4*spacing)
        if radius > .85*spacing:
            paths = reserve_highlight(paths,center,radius)
    return cv2.dilate((replace==1).astype(np.uint8),disk(25)) | cv2.dilate((replace==2).astype(np.uint8),disk(9)), paths


def build(im, width, pen, detail=2):
    if not all(np.isfinite(v) and v > 0 for v in (width, pen)):
        raise ValueError("폭과 선폭은 양의 유한값이어야 합니다")
    ratio = 896 / max(im.shape[:2])
    if min(im.shape[:2]) * ratio < 16:
        raise ValueError("사진이 너무 좁습니다")
    src = cv2.resize(im, None, fx=ratio, fy=ratio,
                     interpolation=cv2.INTER_AREA if ratio < 1 else cv2.INTER_CUBIC)
    lab = photoline.prepare(src, np.ones(src.shape[:2], bool))
    # Canny 방식의 비최대 억제와 이중 임계값을 Lab 색 경계에 적용한다.
    tx, ty = photoline.tangent(lab, 3)
    strength = photoline.steps(lab, tx, ty, 4.5)
    # 어두운 저대비 질감은 억제하고 강한 실루엣은 유지한다.
    light = cv2.GaussianBlur(lab[..., 0], (0,0), 12)
    strength *= np.clip(.42 + light/78, .58, 1.)
    low, high, minimum = {1: (6, 16, 21), 2: (4.3, 11.5, 15), 3: (4, 10, 10)}[detail]
    edges = photoline.ridge(strength, tx, ty, low, high, strength > 0)
    lines = []
    for p in photoline.paths(edges, 7):
        if len(p) < minimum:
            continue
        smooth = photoline._smooth(p, 2.5 if len(p) < 60 else 3.6)
        q = simplify(smooth, .32)
        if len(q) >= 2 and np.linalg.norm(np.diff(q, axis=0), axis=1).sum() >= minimum*.8:
            lines.append((q+.5)/ratio-.5)
    if not lines:
        raise ValueError("그릴 수 있는 윤곽이 없습니다")
    bounds = np.vstack(lines)
    span = np.ptp(bounds[:, 0])
    if span < 1e-6:
        raise ValueError("윤곽의 가로 폭이 없습니다")
    cover, ink = tone_paths(src,pen*span*ratio/width)
    kept = []
    for line in lines:
        p = np.rint((line+.5)*ratio-.5).astype(int)
        x,y = p.T
        visible = cover[y.clip(0,cover.shape[0]-1),x.clip(0,cover.shape[1]-1)] == 0
        if visible.all():
            kept.append(line)
            continue
        for a,b in np.flatnonzero(np.diff(np.r_[False,visible,False])).reshape(-1,2):
            q = line[a:b]
            if len(q)>1 and np.linalg.norm(np.diff(q,axis=0),axis=1).sum()*ratio >= minimum*1.35:
                kept.append(q)
    if not ink:
        kept = lines
    lines = kept + [(q+.5)/ratio-.5 for q in ink]
    final_span = np.ptp(np.vstack(lines)[:,0])
    if final_span < 1e-6:
        raise ValueError("윤곽의 가로 폭이 없습니다")
    scale = width/final_span
    return [Stroke(p, np.full(len(p), pen/scale), 'edge' if i<len(kept) else 'tone')
            for i,p in enumerate(lines)], scale


def export(out, strokes, scale, settings):
    points = np.vstack([s.pts for s in strokes])
    size = np.ptp(points, axis=0)*scale
    settings["size_mm"] = size.tolist()
    paper = np.array([210., 148.])
    offset = (paper-size)/2
    pen = settings['pen_mm']
    w, h = size + 2*pen
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{h}mm" '
           f'viewBox="0 0 {w} {h}" fill="none" stroke="black" stroke-width="{pen}" '
           'stroke-linecap="round" stroke-linejoin="round">']
    paths = []
    origin = points.min(0)
    for s in strokes:
        xy = (s.pts-origin)*scale
        paths.append(np.column_stack((xy+offset, s.width*scale)).tolist())
        d = 'M'+' L'.join(f'{x:.6f},{y:.6f}' for x,y in xy+pen)
        svg.append(f'<path d="{d}"/>')
    job = dict(paper=dict(w=210,h=148), name=dict(text='',cells=[]), total=len(paths),
               portrait=dict(strokes=paths, parts=[s.source for s in strokes], pen_up_between=True),
               fits_margin_25mm=bool(np.all(offset-pen/2 >= 25)),
               mm_per_px=scale, settings=settings)
    out.mkdir(parents=True, exist_ok=False)
    (out/'face.svg').write_text('\n'.join(svg+['</svg>']))
    (out/'job.json').write_text(json.dumps(job,ensure_ascii=False,allow_nan=False))
    print(out, len(paths), 'strokes', 'A5 margin OK' if job['fits_margin_25mm'] else 'A5 여백 초과')


def render(folder, strokes):
    import cairo, gi
    gi.require_version("Rsvg", "2.0")
    from gi.repository import Rsvg
    pts = np.vstack([s.pts for s in strokes])
    pad = max(s.width.max() for s in strokes)
    origin = pts.min(0) - pad
    size = np.ptp(pts, axis=0) + 2*pad
    svg = Rsvg.Handle.new_from_file(str(folder / 'face.svg'))
    zoom = 1800 / max(size)
    w, h = np.ceil(size*zoom).astype(int)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    ctx = cairo.Context(surface)
    ctx.set_source_rgb(1, 1, 1)
    ctx.paint()
    rect = Rsvg.Rectangle()
    rect.width, rect.height = size*zoom
    svg.render_document(ctx, rect)
    surface.write_to_png(str(folder / 'render.png'))
    return cv2.imread(str(folder / 'render.png')), origin, zoom


def panel(image, shape, origin=0, zoom=1, height=900):
    factor = height / max(shape[:2])
    size = np.rint(np.array(shape[1::-1])*factor).astype(int)
    matrix = np.column_stack([np.eye(2)*factor/zoom, np.broadcast_to(origin,(2,))*factor])
    return cv2.warpAffine(image, matrix, tuple(size), borderValue=(255,255,255))


def convert(path, out, width, pen, detail):
    im = cv2.imread(str(path))
    if im is None:
        raise ValueError(f"사진 읽기 실패 {path}")
    strokes, scale = build(im,width,pen,detail)
    settings = dict(argv=sys.argv, width_mm=width, pen_mm=pen, detail=detail,
                    photo_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    export(out,strokes,scale,settings)
    ink, origin, zoom = render(out,strokes)
    board = np.hstack([panel(im,im.shape), panel(ink,im.shape,origin,zoom)])
    if not cv2.imwrite(str(out/'compare.png'),board):
        raise OSError('비교 이미지 저장 실패')
    return board


def arguments(parser):
    parser.add_argument('--width-mm',type=float,default=68)
    parser.add_argument('--pen-mm',type=float,default=.25,help='선폭 가정값 (실측 아님)')
    parser.add_argument('--detail',type=int,choices=(1,2,3),default=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('photo',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    arguments(parser)
    args = parser.parse_args()
    try:
        convert(args.photo,args.out,args.width_mm,args.pen_mm,args.detail)
    except (ValueError,RuntimeError,OSError,cv2.error) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
