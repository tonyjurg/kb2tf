"""Image + OCR lines -> page record (shared by the OCR pipeline and the ABBYY importer)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Sequence

from PIL import Image

from .crops import write_word_crops
from .furniture import organize
from .preprocess import load_image, paper_bbox, preprocess
from .schema import Line, Page, Project, Region, Word, safe_id, union_box


def group_regions(page_id: str, typed_lines) -> list:
    """[(type, Line), ...] -> regions, merging consecutive lines of the same type."""
    regions = []
    for rtype, line in typed_lines:
        if regions and regions[-1].type == rtype:
            regions[-1].lines.append(line)
        else:
            regions.append(Region(id=f"{page_id}_r{len(regions) + 1:02d}", type=rtype, lines=[line]))
    return regions


def save_page_image(img: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() in (".jpg", ".jpeg"):
        img.convert("L" if img.mode in ("L", "1") else "RGB").save(path, quality=90)
    else:
        img.save(path)


def assemble_page(project: Project, pid: str, img: Image.Image, ocr_lines: Sequence, *, engine: dict,
                  source_image: str = "", script: str = None, lang: str = None,
                  page_image_ext: str = "png", crop_ext: str = "png",
                  paper: Optional[tuple] = None, detect_paper: bool = True, save: bool = True) -> Page:
    """Write the page image, classify the lines, cut the word crops, store the page record.

    ``save=False`` leaves the page record to the caller (used by worker processes, which
    must not touch ``project.json``).
    """
    script = script or project.script
    lang = lang or project.lang
    rel_img = f"pages/{pid}.{page_image_ext}"
    save_page_image(img, project.root / rel_img)
    if paper is None and detect_paper:
        paper = paper_bbox(img)
    ordered, types = organize(list(ocr_lines), img.width, img.height, paper)

    typed = []
    for n, (ol, rtype) in enumerate(zip(ordered, types), start=1):
        lid = f"{pid}_l{n:02d}"
        words = [
            Word(id=f"{lid}_w{j:02d}", text=w.text, bbox=[int(v) for v in w.bbox],
                 conf=round(w.conf, 1), ocr=w.text, bbox_approx=int(w.approx))
            for j, w in enumerate(ol.words, start=1)
        ]
        typed.append((rtype, Line(
            id=lid, words=words, bbox=union_box([w.bbox for w in words]),
            script=script, lang=lang, reviewed=0, ocr=" ".join(w.text for w in words))))

    engine = dict(engine)
    engine["paper"] = list(paper) if paper else None
    engine["date"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    page = Page(id=pid, image=rel_img, width=img.width, height=img.height,
                source_image=source_image, engine=engine, regions=group_regions(pid, typed))
    write_word_crops(project, page, image=img, only_missing=False, ext=crop_ext)
    if save:
        project.save_page(page)
    return page


def build_page(project: Project, image_path, backend, *, page_id: str = None,
               deskew: bool = True, autocontrast: bool = False, grayscale: bool = False,
               script: str = None, lang: str = None) -> Page:
    """Preprocess an image, run an OCR backend on it, and store the page."""
    image_path = Path(image_path)
    pid = page_id or safe_id(image_path.stem)
    img, pre = preprocess(load_image(image_path), deskew=deskew,
                          autocontrast=autocontrast, grayscale=grayscale)
    ocr_lines = [ln for ln in backend.recognize(img) if ln.words]
    return assemble_page(project, pid, img, ocr_lines, engine={**backend.info(), "preprocess": pre},
                         source_image=image_path.name, script=script, lang=lang)
