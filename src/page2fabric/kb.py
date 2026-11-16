"""Batch import of Koninklijke Bibliotheek items (``ned-kbn-*``) from archive.org.

Workspace layout::

    WORKSPACE/raw/<id>/        metadata.json, <id>_abbyy.gz, <id>_jp2.zip   (downloads, resumable)
    WORKSPACE/items/<id>/      one page2fabric project per book (pages, crops, page records)
    WORKSPACE/status.json      per-item state, so that a rerun only does what is left
    WORKSPACE/tf/              the Text-Fabric dataset with all books (one document node each)

Per page the importer reads the ABBYY word boxes, decodes the page image straight from the
JP2 zip (the zip is never unpacked), classifies the lines (columns, margin notes, page number,
catchword, scan credit banner), cuts one image per word and stores the page record.
Coordinates stay in the pixel space of the original scan; nothing is deskewed.
"""

from __future__ import annotations

import io
import json
import re
import shutil
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional

from PIL import Image

from . import archive
from .ocr.abbyy import iter_pages, scale_lines
from .pipeline import assemble_page
from .schema import PROJECT_FILE, Page, Project

_NUM = re.compile(r"(\d+)")


def natural_key(text: str):
    return [int(t) if t.isdigit() else t.lower() for t in _NUM.split(text)]


def list_jp2(zip_path) -> List[str]:
    """JP2 members of the zip in page order (natural sort on the file name)."""
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".jp2") and not n.endswith("/")]
    return sorted(names, key=natural_key)


def _s(value) -> str:
    if isinstance(value, (list, tuple)):
        return "; ".join(str(v) for v in value)
    return "" if value is None else str(value)


def meta_from_ia(identifier: str, metadata: dict) -> dict:
    m = metadata.get("metadata", {}) if metadata else {}
    return {
        "title": _s(m.get("title")),
        "author": _s(m.get("creator")),
        "date": _s(m.get("date")),
        "publisher": _s(m.get("publisher")),
        "language": _s(m.get("language")),
        "source": f"https://archive.org/details/{identifier}",
    }


def lang_code(raw: str) -> str:
    r = (raw or "").lower()
    if r.startswith(("lat", "la")):
        return "lat"
    if r.startswith(("fre", "fra", "fr")):
        return "fra"
    if r.startswith(("ger", "deu", "de")):
        return "deu"
    return "nld"


@dataclass
class ImportOptions:
    page_image: str = "jpg"  # format of the stored page image: jpg (small) or png
    crop_format: str = "png"
    workers: int = 1
    fallback: Optional[str] = None  # "tesseract": OCR the images when an item has no ABBYY file
    fallback_lang: str = "nld"
    allow_mismatch: bool = False  # tolerate a different number of ABBYY pages and images
    overwrite: bool = False
    limit_pages: Optional[int] = None  # only the first N pages (for trying things out)


_TESS = {}


def _process_page(job: dict) -> dict:
    """Worker: decode one page image, take OCR lines, write image + crops, return the page record.
    Must not touch project.json, so that several workers can run side by side."""
    with zipfile.ZipFile(job["zip"]) as z:
        data = z.read(job["name"])
    img = Image.open(io.BytesIO(data))
    img.load()
    img = img.convert("L")
    project = Project(root=Path(job["root"]))
    abbyy = job["abbyy"]
    if abbyy is not None:
        sx = img.width / abbyy.width if abbyy.width else 1.0
        sy = img.height / abbyy.height if abbyy.height else 1.0
        lines = scale_lines(abbyy.lines, sx, sy)
        engine = {"name": "abbyy", "origin": job["abbyy_name"], "page_index": abbyy.index,
                  "scale": [round(sx, 5), round(sy, 5)],
                  "preprocess": {"deskew": False, "autocontrast": False, "grayscale": True}}
    else:
        from .ocr import get_backend

        key = job["fallback_lang"]
        if key not in _TESS:
            _TESS[key] = get_backend("tesseract", lang=key)
        backend = _TESS[key]
        lines = [ln for ln in backend.recognize(img) if ln.words]
        engine = {**backend.info(), "preprocess": {"deskew": False, "autocontrast": False, "grayscale": True}}
    page = assemble_page(project, job["pid"], img, lines, engine=engine, source_image=job["name"],
                         script=job["script"], lang=job["lang"], page_image_ext=job["page_image"],
                         crop_ext=job["crop_format"], save=False)
    return page.to_dict()


def import_item(identifier: str, workspace, opts: ImportOptions = ImportOptions(),
                log: Callable[[str], None] = print) -> dict:
    """Import one downloaded item into ``WORKSPACE/items/<id>``. Returns statistics."""
    t0 = time.time()
    ws = Path(workspace)
    raw, root = ws / "raw" / identifier, ws / "items" / identifier
    zip_path, abbyy_path = raw / f"{identifier}_jp2.zip", raw / f"{identifier}_abbyy.gz"
    if not zip_path.exists():
        raise FileNotFoundError(f"{zip_path} not found (download it first, or put it there)")
    names = list_jp2(zip_path)
    if not names:
        raise ValueError(f"{zip_path.name} contains no .jp2 files")
    if abbyy_path.exists():
        pages = list(iter_pages(abbyy_path))
    elif opts.fallback:
        pages = [None] * len(names)
    else:
        raise FileNotFoundError(f"{abbyy_path} not found (use --fallback tesseract to OCR the images instead)")
    if len(pages) != len(names):
        msg = f"{identifier}: {len(pages)} ABBYY pages but {len(names)} images"
        if not opts.allow_mismatch:
            raise ValueError(msg + " (--allow-mismatch pairs them in order up to the shorter one)")
        log("  warning: " + msg)
    n = min(len(pages), len(names))
    if opts.limit_pages:
        n = min(n, opts.limit_pages)

    mj = raw / "metadata.json"
    meta = meta_from_ia(identifier, json.loads(mj.read_text(encoding="utf-8"))) if mj.exists() else {}
    if (root / PROJECT_FILE).exists():
        project = Project.load(root)
        if meta:
            project.meta, project.title = meta, meta.get("title") or project.title
            project.save()
    else:
        project = Project.create(root, doc=identifier, title=meta.get("title", ""),
                                 lang=lang_code(meta.get("language")), script="gothic", meta=meta)

    jobs, skipped, used = [], 0, set()
    for i in range(n):
        m = re.search(r"(\d+)\.jp2$", names[i], re.I)
        pid = f"p{m.group(1)}" if m else f"p{i:04d}"
        if pid in used:
            pid = f"p{i:04d}_{i}"
        used.add(pid)
        if project.has_page(pid) and not opts.overwrite:
            skipped += 1
            continue
        jobs.append({"zip": str(zip_path), "name": names[i], "root": str(root), "pid": pid,
                     "abbyy": pages[i], "abbyy_name": abbyy_path.name, "page_image": opts.page_image,
                     "crop_format": opts.crop_format, "fallback_lang": opts.fallback_lang,
                     "script": project.script, "lang": project.lang})

    failed, words, done = [], 0, 0

    def accept(job, result=None, error=None):
        nonlocal words, done
        if error is not None:
            failed.append((job["pid"], str(error)))
            log(f"  {job['pid']}: FAILED {error}")
            return
        page = Page.from_dict(result)
        project.save_page(page)
        words += sum(1 for _ in page.iter_words())
        done += 1
        if done % 25 == 0:
            log(f"  {done}/{len(jobs)} pages")

    if opts.workers > 1 and len(jobs) > 1:
        with ProcessPoolExecutor(max_workers=opts.workers) as pool:
            futures = {pool.submit(_process_page, j): j for j in jobs}
            for fut in as_completed(futures):
                try:
                    accept(futures[fut], result=fut.result())
                except Exception as exc:  # one bad page must not stop the book
                    accept(futures[fut], error=exc)
    else:
        for j in jobs:
            try:
                accept(j, result=_process_page(j))
            except Exception as exc:
                accept(j, error=exc)

    project.pages = sorted(set(project.pages), key=natural_key)
    project.save()
    return {"identifier": identifier, "images": len(names), "imported": done, "skipped": skipped,
            "failed": failed, "words": words, "seconds": round(time.time() - t0, 1)}


def _load_status(ws: Path) -> dict:
    f = ws / "status.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def _save_status(ws: Path, status: dict) -> None:
    tmp = ws / "status.json.tmp"
    tmp.write_text(json.dumps(status, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(ws / "status.json")


def run_batch(workspace, identifiers: Iterable[str], opts: ImportOptions = ImportOptions(), *,
              base: str = archive.BASE, download: bool = True, delete_raw: bool = False,
              force: bool = False, log: Callable[[str], None] = print) -> Dict[str, dict]:
    """Fetch (unless ``download`` is False) and import every identifier; resumable.

    An item that fails is recorded in status.json and the batch carries on.
    """
    ws = Path(workspace)
    ws.mkdir(parents=True, exist_ok=True)
    status = _load_status(ws)
    ids = list(identifiers)
    for k, ident in enumerate(ids, start=1):
        if status.get(ident, {}).get("state") == "done" and not force:
            log(f"[{k}/{len(ids)}] {ident}: done already")
            continue
        log(f"[{k}/{len(ids)}] {ident}")
        try:
            raw = ws / "raw" / ident
            if download:
                archive.fetch_item(ident, raw, base=base, log=lambda m: log("  " + m))
            stats = import_item(ident, ws, opts, log=log)
            state = "done" if not stats["failed"] else "partial"
            status[ident] = {"state": state, **{k2: v for k2, v in stats.items() if k2 != "identifier"}}
            log(f"  {stats['imported']} pages imported, {stats['skipped']} skipped, "
                f"{len(stats['failed'])} failed, {stats['words']} words, {stats['seconds']} s")
            if delete_raw and state == "done":
                for f in raw.glob(f"{ident}_*"):
                    f.unlink()
        except Exception as exc:
            status[ident] = {"state": "failed", "error": str(exc)}
            log(f"  FAILED: {exc}")
        _save_status(ws, status)
    return status


def load_projects(workspace, status: Optional[dict] = None) -> List[Project]:
    """The projects of all items that were imported (state done or partial), sorted by id."""
    ws = Path(workspace)
    status = status if status is not None else _load_status(ws)
    out = []
    for ident in sorted(status):
        if status[ident].get("state") in ("done", "partial") and (ws / "items" / ident / PROJECT_FILE).exists():
            project = Project.load(ws / "items" / ident)
            if project.pages:
                out.append(project)
    return out
