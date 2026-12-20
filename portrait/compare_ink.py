"""Compare requested paths with the calibrated offline planner. Never commands a robot."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hmi"))
import portrait as hmi


def render(job, groups, size=1440):
    """Rasterize round strokes at subpixel positions in the portrait box only."""
    x, y, side = job["portrait"]["box"]
    return render_canvas(groups[:len(job["portrait"]["strokes"])], (size, size), size / side, x, y)


def render_canvas(groups, shape, pixels_per_mm, x=0., y=0.):
    canvas = np.zeros(shape, np.uint8)
    for group in groups:
        for stroke in group:
            p = (np.asarray(stroke) - [x, y, 0]) * pixels_per_mm
            for a, b in zip(p, p[1:]):
                n = max(1, int(np.ceil(np.linalg.norm(a[:2] - b[:2]))))
                for i, j, r in np.rint(np.linspace(a, b, n + 1) * [16, 16, 8]).astype(int):
                    if r > 0:
                        cv2.circle(canvas, (i, j), r, 255, -1, shift=4)
    return canvas


def reference(image, job, size):
    """Whole original canvas, centered and inset by the same paper margin as the job."""
    side = job["portrait"]["box"][2]
    scale = size * (side - 2*hmi.INK_PAD) / side / max(image.shape[:2])
    g = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(g, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    target = np.zeros((size, size), bool)
    h, w = small.shape
    x, y = (size - w)//2, (size - h)//2
    target[y:y+h, x:x+w] = small < 128
    return target


def normalized(mask):
    """Remove translation and uniform scale differences for a second shape-only check."""
    x, y, w, h = cv2.boundingRect(mask.astype(np.uint8))
    out = np.zeros_like(mask, dtype=np.uint8)
    if w and h:
        k = len(out) / max(w, h)
        m = cv2.resize(mask[y:y+h, x:x+w].astype(np.uint8), None, fx=k, fy=k,
                       interpolation=cv2.INTER_NEAREST)
        y, x = (np.array(out.shape) - m.shape) // 2
        out[y:y+len(m), x:x+m.shape[1]] = m
    return out.astype(bool)


def compare(target, planned):
    """No registration: scale and placement errors count. Red missing, blue excess."""
    mask = planned > 0
    intersection = int((target & mask).sum())
    scores = {"iou": intersection / max(1, int((target | mask).sum())),
              "coverage": intersection / max(1, int(target.sum())),
              "precision": intersection / max(1, int(mask.sum()))}
    a, b = normalized(target), normalized(mask)
    scores["bbox_iou"] = int((a & b).sum()) / max(1, int((a | b).sum()))
    overlay = np.full((*mask.shape, 3), 255, np.uint8)
    overlay[target & mask] = 0
    overlay[target & ~mask] = (40, 40, 210)
    overlay[mask & ~target] = (215, 110, 0)
    return scores, overlay


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--scope", choices=hmi.SCOPES, default="face")
    args = parser.parse_args()
    data = args.image.read_bytes()
    job = hmi.convert(data, "", scope=args.scope)
    writer = hmi._robot_writer()
    groups = writer.portrait_preview(job)
    planned = render(job, groups)
    requested = render(job, [[st] for st in job["portrait"]["strokes"]])
    args.out.mkdir(parents=True, exist_ok=False)
    report = dict(sha256=hashlib.sha256(data).hexdigest(), scope=args.scope,
                  stats=job["stats"], options=hmi._draw_opts(), box_mm=job["portrait"]["box"][2],
                  line_depth_mm=writer.LINE_DEPTH, width_range_mm=hmi._pen_range(hmi._draw_opts()[0]))
    images = {"planned": 255 - planned, "requested": 255 - requested}
    if args.scope == "detail":
        base = hmi.convert(data, "", scope="face")
        images["face"] = 255 - render(base, writer.portrait_preview(base))
        report["face_stats"] = base["stats"]
        images["comparison"] = np.hstack([images["face"], images["planned"]])
    if args.scope == "lineart":
        image = hmi._decode(cv2, np, data)
        target = reference(image, job, len(planned))
        report["lineart"], images["overlay"] = compare(target, planned)
        try:
            base = hmi.convert(data, "", scope="picture")
            original = render(base, hmi._robot_writer().portrait_preview(base))
            report["picture"], images["picture_overlay"] = compare(target, original)
            images["picture"] = 255 - original
            images["comparison"] = np.hstack([255 - target.astype(np.uint8) * 255,
                                              images["picture"], images["planned"]])
        except hmi.PortraitError as exc:
            report["picture_error"] = str(exc)
    for name, mask in images.items():
        if not cv2.imwrite(str(args.out / (name + ".png")), mask):
            raise OSError(name)
    (args.out / "report.json").write_text(json.dumps(report, indent=2))
    print(report)


if __name__ == "__main__":
    try:
        main()
    finally:
        # Close MediaPipe workers before Python tears down their dispatcher.
        module = sys.modules.get("xdog_portrait")
        for key in ("_seg", "_lmk"):
            model = getattr(module, key, None)
            if model is not None:
                model.close()
                setattr(module, key, None)
