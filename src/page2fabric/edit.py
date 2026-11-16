"""Editing operations on a page record (used by the review UI, testable without it)."""

from __future__ import annotations

import difflib
import re
from typing import Dict, Optional

from .normalize import has_abbreviation  # noqa: F401  (re-exported for the UI)
from .schema import Line, Page, Region, Word, union_box

_WID = re.compile(r"_w(\d+)$")
_LID = re.compile(r"_l(\d+)[a-z]*$")


def _word_id_factory(line: Line):
    nums = [int(m.group(1)) for w in line.words if (m := _WID.search(w.id))]
    counter = [max(nums, default=0)]

    def new() -> str:
        counter[0] += 1
        return f"{line.id}_w{counter[0]:02d}"

    return new


def split_box(box, tokens) -> list:
    """Divide ``box`` horizontally between tokens, proportional to their length."""
    x0, y0, x1, y1 = box
    total = sum(len(t) for t in tokens) or 1
    out, acc = [], 0
    for t in tokens:
        a = x0 + (x1 - x0) * acc / total
        acc += len(t)
        b = x0 + (x1 - x0) * acc / total
        out.append([int(round(a)), y0, max(int(round(b)), int(round(a)) + 1), y1])
    return out


def apply_line_edit(line: Line, new_text: str) -> bool:
    """Make ``line.words`` match ``new_text`` (whitespace-separated tokens).

    Words whose token is unchanged keep everything. A token replaced 1:1 keeps its
    box and original OCR. Merged, split or inserted tokens get a new id, a box
    computed from their neighbours (``bbox_approx = 1``) and an empty ``ocr``.
    Returns True when anything changed.
    """
    new_tokens = new_text.split()
    old = line.words
    old_tokens = [w.text for w in old]
    if new_tokens == old_tokens:
        return False
    new_id = _word_id_factory(line)
    result = []
    matcher = difflib.SequenceMatcher(a=old_tokens, b=new_tokens, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            result.extend(old[i1:i2])
        elif tag == "delete":
            continue
        elif tag == "replace" and (i2 - i1) == (j2 - j1):
            for w, tok in zip(old[i1:i2], new_tokens[j1:j2]):
                w.text = tok
                result.append(w)
        else:  # insert, or replace with a different count (merge / split)
            if i2 > i1:
                box = union_box([w.bbox for w in old[i1:i2]])
            else:
                prev = old[i1 - 1] if i1 > 0 else None
                nxt = old[i1] if i1 < len(old) else None
                gx0 = prev.bbox[2] if prev else line.bbox[0]
                gx1 = nxt.bbox[0] if nxt else line.bbox[2]
                if gx1 - gx0 < 4:
                    gx1 = gx0 + 4
                box = [gx0, line.bbox[1], gx1, line.bbox[3]]
            toks = new_tokens[j1:j2]
            for tok, b in zip(toks, split_box(box, toks)):
                result.append(Word(id=new_id(), text=tok, bbox=b, conf=-1.0, ocr="", bbox_approx=1))
    line.words = result
    if result:
        line.bbox = union_box([w.bbox for w in result])
    return True


def _next_line_id(page: Page) -> str:
    nums = [int(m.group(1)) for _, ln in page.iter_lines() if (m := _LID.search(ln.id))]
    return f"{page.id}_l{max(nums, default=0) + 1:02d}"


def split_line(page: Page, line_id: str, after: int) -> Optional[Line]:
    """Split a line after its ``after``-th word (1-based). The tail becomes a new line
    directly behind the original, in the same region. Returns the new line or None."""
    for region in page.regions:
        for idx, line in enumerate(region.lines):
            if line.id != line_id:
                continue
            if not 0 < after < len(line.words):
                return None
            head, tail = line.words[:after], line.words[after:]
            line.words = head
            line.bbox = union_box([w.bbox for w in head])
            new = Line(id=_next_line_id(page), words=tail, bbox=union_box([w.bbox for w in tail]),
                       script=line.script, lang=line.lang, reviewed=line.reviewed)
            for ln in (line, new):
                ln.ocr = " ".join(w.ocr for w in ln.words if w.ocr)
            region.lines.insert(idx + 1, new)
            return new
    return None


def delete_line(page: Page, line_id: str) -> bool:
    for region in page.regions:
        for ln in region.lines:
            if ln.id == line_id:
                region.lines.remove(ln)
                page.regions = [r for r in page.regions if r.lines]
                return True
    return False


def regroup(page: Page, new_types: Optional[Dict[str, str]] = None) -> None:
    """Apply ``{line_id: region_type}`` and rebuild regions (consecutive same type -> one region)."""
    new_types = new_types or {}
    flat = [(new_types.get(ln.id, r.type), ln) for r, ln in page.iter_lines()]
    regions = []
    for rtype, ln in flat:
        if regions and regions[-1].type == rtype:
            regions[-1].lines.append(ln)
        else:
            regions.append(Region(id=f"{page.id}_r{len(regions) + 1:02d}", type=rtype, lines=[ln]))
    page.regions = regions
