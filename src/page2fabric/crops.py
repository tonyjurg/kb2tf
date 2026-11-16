"""Cut word (and line) images out of the stored page image."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from .schema import Page, Project


def crop_box(img: Image.Image, bbox, pad: int = 3) -> Image.Image:
    x0, y0, x1, y1 = (int(v) for v in bbox)
    x0, y0 = max(0, x0 - pad), max(0, y0 - pad)
    x1, y1 = min(img.width, x1 + pad), min(img.height, y1 + pad)
    if x1 <= x0:
        x1 = min(img.width, x0 + 1)
        x0 = max(0, x1 - 1)
    if y1 <= y0:
        y1 = min(img.height, y0 + 1)
        y0 = max(0, y1 - 1)
    return img.crop((x0, y0, x1, y1))


def write_word_crops(project: Project, page: Page, image: Image.Image = None,
                     only_missing: bool = True, pad: int = 3, ext: str = "png") -> int:
    """Write ``crops/<page>/<word>.png`` for every word; sets ``Word.img``.

    With ``only_missing`` a word is skipped when it already has an image file;
    words created by editing (``img == ""``) are always cut.
    """
    if image is None:
        image = Image.open(project.root / page.image)
        image.load()
    written = 0
    for _, _, word in page.iter_words():
        rel = f"crops/{page.id}/{word.id}.{ext}"
        path = project.root / rel
        if only_missing and word.img and path.exists():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        crop = crop_box(image, word.bbox, pad)
        if ext.lower() in ("jpg", "jpeg"):
            crop = crop.convert("L" if crop.mode in ("L", "1") else "RGB")
            crop.save(path, quality=90)
        else:
            crop.save(path)
        word.img = rel
        written += 1
    return written


def prune_crops(project: Project, page: Page) -> int:
    """Delete crop files of this page that no word refers to any more."""
    folder = project.root / "crops" / page.id
    if not folder.exists():
        return 0
    keep = {Path(w.img).name for _, _, w in page.iter_words() if w.img}
    removed = 0
    for f in folder.glob("*.*"):
        if f.name not in keep:
            f.unlink()
            removed += 1
    return removed
