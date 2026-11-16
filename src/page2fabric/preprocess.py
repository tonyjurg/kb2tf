"""Image loading and light preprocessing (PIL + numpy only).

Both OCR engines binarise internally, so this module only straightens the page.
All coordinates in the dataset refer to the image *returned here* (the one saved
as ``pages/<id>.png``), never to the original scan.
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageOps


def load_image(path) -> Image.Image:
    im = Image.open(path)
    im = ImageOps.exif_transpose(im)
    if im.mode in ("I;16", "I;16B", "I;16L", "I", "F"):
        arr = np.asarray(im, dtype=np.float64)
        lo, hi = float(arr.min()), float(arr.max())
        arr = (arr - lo) / max(hi - lo, 1.0) * 255.0
        im = Image.fromarray(arr.astype(np.uint8), "L")
    elif im.mode in ("RGBA", "LA", "P", "PA"):
        rgba = im.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        im = Image.alpha_composite(bg, rgba).convert("RGB")
    elif im.mode not in ("L", "RGB"):
        im = im.convert("RGB")
    im.load()
    return im


def _otsu(a: np.ndarray) -> int:
    hist = np.bincount(a.ravel(), minlength=256).astype(np.float64)
    p = hist / max(hist.sum(), 1.0)
    omega = np.cumsum(p)
    mu = np.cumsum(p * np.arange(256))
    mu_t = mu[-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        sigma = (mu_t * omega - mu) ** 2 / (omega * (1.0 - omega))
    return int(np.argmax(np.nan_to_num(sigma)))


def estimate_skew(img: Image.Image, max_angle: float = 5.0, work_size: int = 1200) -> float:
    """Angle (degrees, PIL ``rotate`` convention) that makes text lines horizontal.

    Projection-profile search: the right angle maximises the sharpness of the
    row-sum profile of the ink. Returns 0.0 when no angle clearly beats 0.
    """
    g = img.convert("L")
    scale = work_size / float(max(g.size))
    if scale < 1.0:
        g = g.resize((max(1, int(g.width * scale)), max(1, int(g.height * scale))), Image.BILINEAR)
    a = np.asarray(g)
    my, mx = int(a.shape[0] * 0.03), int(a.shape[1] * 0.03)  # ignore scanner borders
    a = a[my : a.shape[0] - my, mx : a.shape[1] - mx]
    if a.size == 0:
        return 0.0
    ink = Image.fromarray(((a <= _otsu(a)) * 255).astype(np.uint8), "L")

    def score(angle: float) -> float:
        r = ink.rotate(angle, resample=Image.BILINEAR, fillcolor=0)
        prof = np.asarray(r, dtype=np.float32).sum(axis=1)
        return float(np.sum(np.diff(prof) ** 2))

    best = max(np.arange(-max_angle, max_angle + 1e-9, 0.5), key=score)
    best = max(np.arange(best - 0.5, best + 0.5 + 1e-9, 0.1), key=score)
    if score(best) <= score(0.0) * 1.02:
        return 0.0
    return round(float(best), 2)


def _paper_color(img: Image.Image):
    g = np.asarray(img.convert("L"))
    v = int(np.percentile(g, 90))
    return v if img.mode == "L" else (v, v, v)


def rotate(img: Image.Image, angle: float) -> Image.Image:
    if abs(angle) < 0.05:
        return img
    return img.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=_paper_color(img))


def preprocess(img: Image.Image, deskew: bool = True, autocontrast: bool = False,
               grayscale: bool = False, max_angle: float = 5.0):
    """Return (image, info). ``info`` records what was done, for provenance."""
    info = {"deskew": bool(deskew), "autocontrast": bool(autocontrast), "grayscale": bool(grayscale)}
    if grayscale and img.mode != "L":
        img = img.convert("L")
    if deskew:
        angle = estimate_skew(img, max_angle=max_angle)
        info["skew_deg"] = angle
        img = rotate(img, angle)
    if autocontrast:
        img = ImageOps.autocontrast(img, cutoff=1)
    return img, info


def _longest_run(flags, max_gap: int):
    """(start, end) of the longest run of True values, bridging gaps of up to ``max_gap``."""
    runs, start, last = [], None, None
    for i, f in enumerate(flags):
        if not f:
            continue
        if start is None:
            start = i
        elif i - last - 1 > max_gap:
            runs.append((start, last))
            start = i
        last = i
    if start is not None:
        runs.append((start, last))
    return max(runs, key=lambda r: r[1] - r[0]) if runs else None


def paper_bbox(img: Image.Image, work_width: int = 400, min_fraction: float = 0.3):
    """Bounding box (x0, y0, x1, y1) of the page area in a photographed book page.

    Library scans (e.g. Early European Books) show the book on a dark background inside a
    white canvas, with a strip of the neighbouring page behind a shallow shadow, and a dark
    banner with a credit line underneath. Lines whose centre lies outside the box returned
    here are not text of this page. Steps: drop the white canvas, drop the dark bands, then
    cut at the gutter shadow on the right when there is a clear one. Falls back to the whole
    image when nothing sensible is found.
    """
    g = img.convert("L")
    w, h = g.size
    scale = min(1.0, work_width / float(w))
    sw, sh = max(1, int(w * scale)), max(1, int(h * scale))
    a = np.asarray(g.resize((sw, sh), Image.BILINEAR)).astype(np.float32)
    full = (0, 0, w, h)

    cx = _longest_run(np.median(a, axis=0) < 245, 2)  # photo area, without the white canvas
    ry = _longest_run(np.median(a, axis=1) < 245, 2)
    if cx is None or ry is None:
        return full
    a = a[ry[0]: ry[1] + 1, cx[0]: cx[1] + 1]
    oy, ox = ry[0], cx[0]
    rows = _longest_run(np.median(a, axis=1) > 90, 2)  # drop dark background strip and banner
    if rows is None:
        return full
    band = a[rows[0]: rows[1] + 1]
    prof = band.mean(axis=0)
    cols = _longest_run(prof > 90, 1)  # drop dark background at the sides
    if cols is None:
        return full
    x0, x1 = cols
    # shadow between this page and the neighbouring one: the last local minimum in the right
    # quarter that is clearly darker than the paper on its left and the next page on its right
    span = x1 - x0
    sm = np.convolve(prof, np.ones(5) / 5.0, mode="same")
    lo, cut = x0 + int(0.75 * span), None
    for i in range(max(lo, x0 + 1), x1 - 2):
        if not (sm[i] <= sm[i - 1] and sm[i] <= sm[i + 1]):
            continue
        left = float(sm[max(x0, i - int(0.12 * span)): i].max())
        right = float(sm[i + 1: min(x1 + 1, i + int(0.08 * span))].max())
        if sm[i] < 0.94 * min(left, right):
            cut = i
    if cut is not None:
        x1 = cut
    box = (int((ox + x0) / scale), int((oy + rows[0]) / scale),
           min(w, int((ox + x1 + 1) / scale)), min(h, int((oy + rows[1] + 1) / scale)))
    if (box[2] - box[0]) * (box[3] - box[1]) < min_fraction * w * h:
        return full
    return box
