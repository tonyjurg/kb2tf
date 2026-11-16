"""Layout organisation of one OCR'd page of early print.

``organize`` takes the OCR lines of a page (in any order), and returns them in reading
order together with a region type per line:

  body       main text (columns are read left to right, top to bottom)
  head       running head
  foliation  printed page / folio number
  signature  signature mark (A2, Bb3 ...)
  catchword  catchword at the foot of the page
  margin     marginal notes and references, left or right of the text block
  scanmeta   credit lines and banners of the scanning project, text above/below the paper
  noise      specks and fragments of the neighbouring page outside the paper

These are first guesses from position and shape only; the review UI exists to correct them.
"""

from __future__ import annotations

import math
import re
from statistics import median
from typing import List, Optional, Sequence, Tuple

from .ocr.base import OcrLine, OcrWord

# Signature marks: A2, B3, Aij, Aiij, Bb2 ...
SIG_RE = re.compile(r"^[A-Z][a-z]?(?:\d{1,2}|[ivx]{1,4}|[ivx]{0,3}j)\.?$")
# A lone page/folio number: 12, [12], xiv
FOLIO_RE = re.compile(r"^[\[\(]?(?:\d{1,4}|[ivxlcdmIVXLCDM]{1,7})[\]\)]?\.?$")
# Credit lines of digitisation projects (Early European Books / ProQuest banner)
SCANMETA_RE = re.compile(r"early european books|proquest|images reproduced|courtesy of", re.I)
LONG_WORDS = 4  # a line with at least this many words counts as a text line


def estimate_tilt(lines: Sequence[OcrLine]) -> float:
    """Slope (dy/dx) of the text lines: photographed pages are rarely straight."""
    slopes = []
    for ln in lines:
        if len(ln.words) < LONG_WORDS:
            continue
        xs = [(w.bbox[0] + w.bbox[2]) / 2.0 for w in ln.words]
        ys = [(w.bbox[1] + w.bbox[3]) / 2.0 for w in ln.words]
        if max(xs) - min(xs) > 1e-6:
            n = len(xs)
            mx, my = sum(xs) / n, sum(ys) / n
            var = sum((x - mx) ** 2 for x in xs)
            if var > 0:
                slopes.append(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / var)
    return float(median(slopes)) if slopes else 0.0


def _straighten(line: OcrLine, slope: float) -> OcrLine:
    """Copy of ``line`` whose word boxes are rotated so that the baselines are horizontal.
    Each copied word remembers its original (``_src``)."""
    th = math.atan(slope)
    c, sn = math.cos(th), math.sin(th)
    words = []
    for w in line.words:
        x0, y0, x1, y1 = w.bbox
        pts = [(x * c + y * sn, y * c - x * sn) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        vw = OcrWord(w.text, (min(p[0] for p in pts), min(p[1] for p in pts),
                              max(p[0] for p in pts), max(p[1] for p in pts)), w.conf, w.approx)
        vw._src = w
        words.append(vw)
    return OcrLine(words)


def _restore(line: OcrLine) -> OcrLine:
    return OcrLine([getattr(w, "_src", w) for w in line.words])


def _text(line: OcrLine) -> str:
    return " ".join(w.text for w in line.words)


def _h(box) -> int:
    return max(1, box[3] - box[1])


def _pct(values: Sequence[float], q: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))]


def _split_signature_line(lines: List[OcrLine], mh: float) -> List[OcrLine]:
    """A signature mark and a catchword set on one baseline are read as one line: split it."""
    if not lines:
        return lines
    last = max(lines, key=lambda ln: ln.bbox[1])
    ws = last.words
    if len(ws) == 2 and SIG_RE.match(ws[0].text) and ws[1].bbox[0] - ws[0].bbox[2] > 3 * mh:
        rest = [ln for ln in lines if ln is not last]
        return rest + [OcrLine(ws[:1]), OcrLine(ws[1:])]
    return lines


def _fragments(line: OcrLine, x0: float, x1: float, tol: float, gap: float) -> List[OcrLine]:
    """Cut words that sit beyond the text block (marginal references that the OCR merged
    into a text line) off the line, at a wide gap."""
    ws = line.words
    cuts = []
    for i in range(1, len(ws)):
        wide = ws[i].bbox[0] - ws[i - 1].bbox[2] > gap
        if wide and (ws[i - 1].bbox[2] <= x0 + tol or ws[i].bbox[0] >= x1 - tol):
            cuts.append(i)
    if not cuts:
        return [line]
    out, start = [], 0
    for c in cuts + [len(ws)]:
        out.append(OcrLine(ws[start:c]))
        start = c
    return out


def _order_body(lines: List[OcrLine], bw: float) -> List[OcrLine]:
    """Columns left to right, each top to bottom. Lines spanning the whole text block break
    the column groups (headings, full-width text)."""
    def spans(ln):
        return ln.bbox[2] - ln.bbox[0] >= 0.75 * bw

    cols = [ln for ln in lines if not spans(ln)]
    # column starts come from full text lines; short fragments would blur the gaps
    full = [ln for ln in cols if len(ln.words) >= LONG_WORDS] or cols
    lefts = sorted(ln.bbox[0] for ln in full)
    bounds = [(a + b) / 2.0 for a, b in zip(lefts, lefts[1:]) if b - a > 0.25 * bw]

    def col(ln):
        return sum(1 for t in bounds if ln.bbox[0] > t)

    out, group = [], []

    def flush():
        out.extend(sorted(group, key=lambda ln: (col(ln), ln.bbox[1])))
        group.clear()

    for ln in sorted(lines, key=lambda ln: (ln.bbox[1], ln.bbox[0])):
        if spans(ln):
            flush()
            out.append(ln)
        else:
            group.append(ln)
    flush()
    return out


def organize(lines: Sequence[OcrLine], page_w: int, page_h: int,
             paper: Optional[Tuple[int, int, int, int]] = None) -> Tuple[List[OcrLine], List[str]]:
    lines = [ln for ln in lines if ln.words]
    if not lines:
        return [], []
    px0, py0, px1, py1 = paper if paper else (0, 0, page_w, page_h)

    scan, noise, rest = [], [], []
    for ln in lines:
        t, b = _text(ln).strip(), ln.bbox
        cx, cy = (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0
        if SCANMETA_RE.search(t) or cy < py0 or cy > py1:
            scan.append(ln)
        elif cx < px0 or cx > px1 or (len(t) <= 1 and not t.isalnum()):
            noise.append(ln)
        else:
            rest.append(ln)

    kind = {}  # id(line) -> type
    head, tail, body, margin = [], [], [], []
    if rest:
        slope = estimate_tilt(rest)
        if abs(slope) > 0.002:  # analyse in straightened coordinates, return the original lines
            rest = [_straighten(ln, slope) for ln in rest]
        longs = [ln for ln in rest if len(ln.words) >= LONG_WORDS] or rest
        x0 = _pct([ln.bbox[0] for ln in longs], 0.10)
        x1 = _pct([ln.bbox[2] for ln in longs], 0.90)
        bw = max(1.0, x1 - x0)
        mh = float(median(_h(ln.bbox) for ln in rest))
        tol = 0.012 * bw

        pieces = []
        for ln in rest:
            pieces.extend(_fragments(ln, x0, x1, tol, 1.2 * mh))
        pieces = _split_signature_line(pieces, mh)

        main = []
        for ln in pieces:
            b = ln.bbox
            (margin if (b[2] <= x0 + tol or b[0] >= x1 - tol) else main).append(ln)
        main.sort(key=lambda ln: (ln.bbox[1], ln.bbox[0]))

        long_main = [ln for ln in main if len(ln.words) >= LONG_WORDS]
        if long_main:
            body_top = min(ln.bbox[1] for ln in long_main)
            last_long = max(long_main, key=lambda ln: ln.bbox[1])
            # --- top of the page: folio number, running head ---------------------
            for i, ln in enumerate(main):
                if ln in long_main or ln.bbox[3] > body_top + 0.3 * mh:
                    break
                ws = [w.text for w in ln.words]
                nxt_top = main[i + 1].bbox[1] if i + 1 < len(main) else ln.bbox[3]
                if len(ws) == 1 and FOLIO_RE.match(ws[0]):
                    kind[id(ln)] = "foliation"
                elif len(main) >= 6 and len(ws) <= 6 and nxt_top - ln.bbox[3] > 0.8 * mh:
                    kind[id(ln)] = "head"
            # --- foot of the page: signature mark, catchword ----------------------
            below = [ln for ln in main if ln.bbox[1] > last_long.bbox[3]]
            if len(main) > 3:
                for ln in below[:2]:
                    ws = [w.text for w in ln.words]
                    gap = ln.bbox[1] - last_long.bbox[3]  # set apart from the text, not from the mark
                    if gap < 0.8 * mh or len(ws) > 2:
                        continue
                    cx = (ln.bbox[0] + ln.bbox[2]) / 2.0
                    if len(ws) == 1 and SIG_RE.match(ws[0]) and "signature" not in kind.values():
                        kind[id(ln)] = "signature"
                    elif (cx >= x0 + 0.4 * bw and ln.bbox[2] - ln.bbox[0] <= 0.35 * bw
                          and "catchword" not in kind.values()):
                        kind[id(ln)] = "catchword"
        for ln in main:
            t = kind.get(id(ln), "body")
            {"head": head, "foliation": head, "signature": tail, "catchword": tail}.get(t, body).append(ln)
        body = _order_body(body, bw)
        margin.sort(key=lambda ln: (ln.bbox[0] > (x0 + x1) / 2.0, ln.bbox[1]))

    # types are keyed by the identity of the (possibly straightened) lines: read them off first
    head_types = [kind[id(ln)] for ln in head]
    tail_types = [kind[id(ln)] for ln in tail]
    head, body, tail, margin = ([_restore(ln) for ln in grp] for grp in (head, body, tail, margin))
    ordered = head + body + tail + margin + scan + noise
    types = (head_types + ["body"] * len(body) + tail_types
             + ["margin"] * len(margin) + ["scanmeta"] * len(scan) + ["noise"] * len(noise))
    return ordered, types
