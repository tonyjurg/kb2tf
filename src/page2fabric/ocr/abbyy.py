"""Reader for ABBYY FineReader XML as stored on archive.org (``<identifier>_abbyy.gz``).

Streams the file page by page (the files are large). Per page it returns the text lines
with word boxes, in the coordinates of the ABBYY page (``width`` x ``height``); the importer
scales them to the actual page image.

Format notes (FineReader 6-11 schema, namespace ignored):

  <page width= height=>
    <block blockType="Text|Table|Picture|Separator|...">
      <text><par><line l= t= r= b=>
        <formatting lang=>
          <charParams l= t= r= b= wordStart= charConfidence=>x</charParams> ...

* words are runs of ``charParams`` starting at one with ``wordStart`` true (or after a space);
* ABBYY marks a hyphen at a line end with U+00AC (not sign); it is read as ``-``;
* only Text and Table blocks are read.
"""

from __future__ import annotations

import gzip
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, List, Optional

from .base import OcrLine, OcrWord

TEXT_BLOCKS = {"text", "table"}
SOFT_HYPHEN = "¬"


@dataclass
class AbbyyPage:
    index: int  # 0-based position in the file
    width: int
    height: int
    lines: List[OcrLine] = field(default_factory=list)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _truthy(value) -> bool:
    return str(value).strip().lower() in ("1", "true", "yes")


def _num(el, name) -> Optional[int]:
    try:
        return int(float(el.get(name)))
    except (TypeError, ValueError):
        return None


def _open(path):
    path = Path(path)
    return gzip.open(path, "rb") if path.suffix == ".gz" else open(path, "rb")


def _line_words(line_el) -> List[OcrWord]:
    chars = []
    for c in line_el.iter():
        if _local(c.tag) != "charParams":
            continue
        box = [_num(c, k) for k in ("l", "t", "r", "b")]
        chars.append((c.text or "", box, _truthy(c.get("wordStart")), c.get("charConfidence")))
    if not chars:
        return []
    use_flags = any(start for _, _, start, _ in chars)

    groups, cur = [], []
    for text, box, start, conf in chars:
        if not text.strip():  # an explicit space ends the word
            if cur:
                groups.append(cur)
                cur = []
            continue
        if use_flags and start and cur:
            groups.append(cur)
            cur = []
        cur.append((text, box, conf))
    if cur:
        groups.append(cur)

    words = []
    for g in groups:
        boxes = [b for _, b, _ in g if None not in b]
        if not boxes:
            continue
        text = "".join(t for t, _, _ in g)
        confs = []
        for _, _, cf in g:
            try:
                confs.append(float(cf))
            except (TypeError, ValueError):
                pass
        conf = sum(confs) / len(confs) if confs else -1.0
        if confs and max(confs) <= 1.0:  # fractions -> percent
            conf *= 100.0
        words.append(OcrWord(text, (min(b[0] for b in boxes), min(b[1] for b in boxes),
                                    max(b[2] for b in boxes), max(b[3] for b in boxes)), conf))
    if words and words[-1].text.endswith(SOFT_HYPHEN):
        words[-1].text = words[-1].text[:-1] + "-"
    return words


def _convert_page(page_el, index: int) -> AbbyyPage:
    page = AbbyyPage(index, _num(page_el, "width") or 0, _num(page_el, "height") or 0)
    for block in page_el.iter():
        if _local(block.tag) != "block":
            continue
        if (block.get("blockType") or "Text").lower() not in TEXT_BLOCKS:
            continue
        for line in block.iter():
            if _local(line.tag) == "line":
                words = _line_words(line)
                if words:
                    page.lines.append(OcrLine(words))
    return page


def iter_pages(path) -> Iterator[AbbyyPage]:
    """Yield the pages of an ABBYY XML file (``.xml`` or ``.gz``) one at a time."""
    index = -1
    with _open(path) as fh:
        for _, el in ET.iterparse(fh, events=("end",)):
            if _local(el.tag) == "page":
                index += 1
                yield _convert_page(el, index)
                el.clear()


def scale_lines(lines: List[OcrLine], sx: float, sy: float) -> List[OcrLine]:
    """Scale word boxes from ABBYY page coordinates to image pixels."""
    if abs(sx - 1.0) < 1e-9 and abs(sy - 1.0) < 1e-9:
        return lines
    return [OcrLine([OcrWord(w.text, (int(round(w.bbox[0] * sx)), int(round(w.bbox[1] * sy)),
                                      int(round(w.bbox[2] * sx)), int(round(w.bbox[3] * sy))),
                             w.conf, w.approx) for w in ln.words]) for ln in lines]
