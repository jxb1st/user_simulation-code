"""Visibility of an effect mesh in a check frame, and the difference between two frames (coffee exemplar, 2026-10-19).
`blender/visibility_probe.py` renders a frame twice with flat emission materials (Cycles, 1 sample) — the subject pure green,
everything else grey; once as is, once with the body and the hand-held tools hidden — and `report` divides the green pixels of
the first by those of the second: 1.0 = nothing of the body in the way, 0.0 = fully covered. `frame_diff` is the mean absolute
RGB difference (0–1) between two frames inside a box; `changed_fraction` the share of the box's pixels that moved by more than
DIFF_THRESHOLD: neighbouring values of a sweep must change at least CHANGED_FRACTION of the subject's box.
PIL is imported lazily so Blender's bundled Python (no PIL) can import `is_subject`."""
import numpy as np

DIFF_THRESHOLD = 8 / 255          # a pixel that moved by at least this much counts as changed
CHANGED_FRACTION = 0.10           # … and two end frames differ when at least this fraction of the subject's box changed
GREEN = (200, 80)                 # G above, R and B below
BAR = 0.50                        # visible ÷ unoccluded subject pixels, at least
MIN_PX = 1000                     # unoccluded subject pixels in a 960 × 540 frame, at least (a sliver past a pillar proves nothing)


def passes(row, bar=BAR, min_px=MIN_PX):
    """(ok, reason) for a probe row {ratio, unoccluded_px[, reason]}: the subject must be in view, ≥ min_px pixels of it
    unoccluded by anything, and ≥ bar of those visible past the body and the held tools."""
    if row.get("reason"):
        return False, row["reason"]
    if row["unoccluded_px"] < min_px:
        return False, f"subject too small ({row['unoccluded_px']} px < {min_px})"
    if row["ratio"] < bar:
        return False, f"occluded ({row['ratio']:.2f} < {bar:.2f})"
    return True, None


def is_subject(name, patterns):
    """Does object `name` belong to a probe subject? A pattern is a substring of the name (`steam_wand.`, `fx_glass_fill`); an
    effect mesh (last name component `fx_…`) matches only when the pattern itself names an effect — `steam_wand.` must not paint
    the wand's normally hidden `fx_steam_cone`, which the probe would force-show and count."""
    leaf = name.split(".")[-1]
    return any(p in name and (p.startswith("fx_") or not leaf.startswith("fx_")) for p in patterns)


def green_mask(png_path):
    """Pixels painted in the subject's pure green (flat emission shading)."""
    from PIL import Image
    a = np.asarray(Image.open(png_path).convert("RGB"), dtype=np.int16)
    return (a[..., 1] > GREEN[0]) & (a[..., 0] < GREEN[1]) & (a[..., 2] < GREEN[1])


def ratio(mask_with, mask_without):
    """{visible_px, unoccluded_px, ratio, bbox [x0, y0, x1, y1] of the unoccluded subject, reason}; 0 with a reason when the subject is not in view."""
    vis, un = int(mask_with.sum()), int(mask_without.sum())
    if un == 0:
        return {"visible_px": vis, "unoccluded_px": 0, "ratio": 0.0, "bbox": None, "reason": "subject not in view"}
    ys, xs = np.nonzero(mask_without)
    return {"visible_px": vis, "unoccluded_px": un, "ratio": vis / un, "bbox": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())], "reason": None}


def report(with_png, without_png):
    r = ratio(green_mask(with_png), green_mask(without_png))
    r.update({"with": str(with_png), "without": str(without_png)})
    return r


def frame_diff(a_png, b_png, bbox):
    """Mean absolute RGB difference in [0, 1] inside bbox [x0, y0, x1, y1] (inclusive), or over the whole frame when bbox is None."""
    from PIL import Image
    a = np.asarray(Image.open(a_png).convert("RGB"), dtype=np.float64)
    b = np.asarray(Image.open(b_png).convert("RGB"), dtype=np.float64)
    if a.shape != b.shape:
        raise ValueError(f"frame size differs: {a.shape} vs {b.shape}")
    if bbox is not None:
        x0, y0, x1, y1 = (int(v) for v in bbox)
        a, b = a[y0:y1 + 1, x0:x1 + 1], b[y0:y1 + 1, x0:x1 + 1]
    return float(np.abs(a - b).mean() / 255.0)


def changed_fraction(a_png, b_png, bbox, per_pixel=DIFF_THRESHOLD):
    """Fraction of the pixels inside bbox (whole frame when None) whose mean absolute RGB difference exceeds per_pixel. Two levels
    of the same liquid differ only in the band between them, so the mean over the box dilutes a plain change; this does not."""
    from PIL import Image
    a = np.asarray(Image.open(a_png).convert("RGB"), dtype=np.float64)
    b = np.asarray(Image.open(b_png).convert("RGB"), dtype=np.float64)
    if a.shape != b.shape:
        raise ValueError(f"frame size differs: {a.shape} vs {b.shape}")
    if bbox is not None:
        x0, y0, x1, y1 = (int(v) for v in bbox)
        a, b = a[y0:y1 + 1, x0:x1 + 1], b[y0:y1 + 1, x0:x1 + 1]
    return float((np.abs(a - b).mean(axis=2) / 255.0 > per_pixel).mean())


def union_bbox(boxes):
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]
