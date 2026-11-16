"""Consistency checks that exploit the structure of early print."""

from __future__ import annotations

import re
from typing import List

from .normalize import normalize
from .schema import Project


def _key(text: str) -> str:
    return re.sub(r"[^a-z]", "", normalize(text).lower())


def check_catchwords(project: Project) -> List[str]:
    """A catchword repeats the first word (or syllable) of the next page.

    Pages must be in book order. A mismatch usually means an OCR error on one side
    (or a wrongly classified region), so it points you at pages worth reviewing.
    """
    pages = [project.load_page(pid) for pid in project.pages]
    problems = []
    for cur, nxt in zip(pages, pages[1:]):
        catch = [ln for r, ln in cur.iter_lines() if r.type == "catchword" and ln.words]
        first = next((ln.words[0] for r, ln in nxt.iter_lines() if r.type == "body" and ln.words), None)
        if not catch or first is None:
            continue
        c, f = _key(catch[-1].text), _key(first.text)
        if c and f and not (f.startswith(c) or c.startswith(f)):
            problems.append(
                f"{cur.id} -> {nxt.id}: catchword {catch[-1].text!r} but next page starts with {first.text!r}"
            )
    return problems
