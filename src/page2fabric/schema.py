"""Data model.

A *project* is a directory:

    project.json          doc id, title, default language/script, page order
    pages/<id>.png        the (deskewed) page image all coordinates refer to
    pages/<id>.json       the page record: regions > lines > words  (source of truth)
    crops/<id>/<wid>.png  one image per word
    tf/                   Text-Fabric export
    gt/                   line image + .gt.txt pairs for training

Page records keep the original OCR output (``ocr``) next to the working text
(``text``), so every correction is traceable.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Iterator, Tuple

SCHEMA_VERSION = 1
PROJECT_FILE = "project.json"
REGION_TYPES = ("body", "head", "margin", "catchword", "signature", "foliation", "scanmeta", "noise")
SCRIPTS = ("gothic", "roman", "italic")


def union_box(boxes):
    boxes = [b for b in boxes if b is not None]
    if not boxes:
        return [0, 0, 0, 0]
    return [
        int(min(b[0] for b in boxes)),
        int(min(b[1] for b in boxes)),
        int(max(b[2] for b in boxes)),
        int(max(b[3] for b in boxes)),
    ]


def safe_id(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "page"


def _pick(cls, data: dict) -> dict:
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in data.items() if k in names}


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


@dataclass
class Word:
    id: str
    text: str
    bbox: list  # [x0, y0, x1, y1] in page-image pixels
    conf: float = -1.0  # OCR confidence 0-100, -1 = unknown
    ocr: str = ""  # original OCR output, never edited ("" = created by a human edit)
    img: str = ""  # crop path relative to the project root
    norm_override: str = ""  # hand-set normalised form (wins over the rule-based one)
    bbox_approx: int = 0  # 1 = box was computed by splitting/merging, not measured
    pos: str = ""  # TDN part-of-speech tag from historical Dutch analyzer
    lemma: str = ""  # lemma from historical Dutch analyzer


@dataclass
class Line:
    id: str
    words: list = field(default_factory=list)
    bbox: list = field(default_factory=lambda: [0, 0, 0, 0])
    script: str = "gothic"
    lang: str = "nld"
    reviewed: int = 0
    ocr: str = ""  # original OCR text of the line, never edited

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)


@dataclass
class Region:
    id: str
    type: str = "body"
    lines: list = field(default_factory=list)


@dataclass
class Page:
    id: str
    image: str  # path relative to the project root
    width: int
    height: int
    source_image: str = ""
    engine: dict = field(default_factory=dict)
    regions: list = field(default_factory=list)
    schema: int = SCHEMA_VERSION

    def iter_lines(self) -> Iterator[Tuple[Region, Line]]:
        for region in self.regions:
            for line in region.lines:
                yield region, line

    def iter_words(self) -> Iterator[Tuple[Region, Line, Word]]:
        for region, line in self.iter_lines():
            for word in line.words:
                yield region, line, word

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Page":
        regions = []
        for r in d.get("regions", []):
            lines = []
            for ln in r.get("lines", []):
                rest = {k: v for k, v in ln.items() if k != "words"}
                words = [Word(**_pick(Word, w)) for w in ln.get("words", [])]
                lines.append(Line(words=words, **_pick(Line, rest)))
            regions.append(Region(id=r["id"], type=r.get("type", "body"), lines=lines))
        rest = {k: v for k, v in d.items() if k != "regions"}
        return cls(regions=regions, **_pick(Page, rest))


@dataclass
class Project:
    root: Path
    doc: str = "document"
    title: str = ""
    lang: str = "nld"
    script: str = "gothic"
    pages: list = field(default_factory=list)
    meta: dict = field(default_factory=dict)  # bibliographic data (title, author, date, ...)

    @classmethod
    def create(cls, root, **kw) -> "Project":
        root = Path(root)
        (root / "pages").mkdir(parents=True, exist_ok=True)
        (root / "crops").mkdir(exist_ok=True)
        proj = cls(root=root, **kw)
        proj.save()
        return proj

    @classmethod
    def load(cls, root) -> "Project":
        root = Path(root)
        pf = root / PROJECT_FILE
        if not pf.exists():
            raise FileNotFoundError(
                f"{pf} not found - create a project first with `page2fabric ocr {root} IMAGE...`"
            )
        data = json.loads(pf.read_text(encoding="utf-8"))
        data.pop("root", None)
        return cls(root=root, **_pick(cls, data))

    def save(self) -> None:
        data = {
            "doc": self.doc,
            "title": self.title,
            "lang": self.lang,
            "script": self.script,
            "pages": self.pages,
            "meta": self.meta,
        }
        _atomic_write(self.root / PROJECT_FILE, json.dumps(data, indent=1, ensure_ascii=False))

    def page_json(self, page_id: str) -> Path:
        return self.root / "pages" / f"{page_id}.json"

    def has_page(self, page_id: str) -> bool:
        return self.page_json(page_id).exists()

    def load_page(self, page_id: str) -> Page:
        return Page.from_dict(json.loads(self.page_json(page_id).read_text(encoding="utf-8")))

    def save_page(self, page: Page) -> None:
        _atomic_write(self.page_json(page.id), json.dumps(page.to_dict(), indent=1, ensure_ascii=False))
        if page.id not in self.pages:
            self.pages.append(page.id)
            self.save()
