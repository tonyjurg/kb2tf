"""Export one or more projects as a Text-Fabric dataset, using TF's own CV walker.

Node types (outermost first): document > page > region > line > word (slot). Every project
(book) becomes one ``document`` node, so a whole library is one dataset. See docs/tf-model.md
for the features. ``build_walk`` is pure Python (no text-fabric needed) so the walk logic
can be tested with a stand-in CV object; ``export_tf`` plugs it into the real
``tf.convert.walker.CV``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Set, Union

from . import __version__
from .normalize import NormRules, ends_with_hyphen, has_abbreviation, strip_hyphen, word_norm
from .schema import Line, Project, Region, Word

DEFAULT_INCLUDE = ("body", "head", "margin")

FEATURE_DESCRIPTIONS = {
    "doc": "document id (the archive.org identifier for imported library items); unique per document",
    "title": "document title",
    "author": "author(s) from the catalogue record",
    "date": "date from the catalogue record",
    "publisher": "publisher / printer from the catalogue record",
    "source": "where the document comes from (URL)",
    "pageno": "sequence number of the page in the document",
    "pageid": "page id (file stem of the page image)",
    "folio": "printed page or folio number as read from the page (may be empty)",
    "image": "page image, relative to the project folder",
    "width": "page image width in pixels",
    "height": "page image height in pixels",
    "regiontype": "region type: body, head, margin, foliation, catchword or signature",
    "lineno": "sequence number of the line on its page",
    "wid": "stable word id from the physical page record; used to link logical and syntactic layers back to the image crop",
    "pos": "TDN part-of-speech tag predicted by the historical Dutch tagger",
    "lemma": "lemma predicted by the historical Dutch tagger",
    "text": "diplomatic transcription of the word, exactly as printed (long s, ligatures, abbreviation marks kept)",
    "after": "what follows the word in running text (a space, nothing after a line-end hyphen)",
    "norm": "normalised form: long s, ligatures and abbreviation marks resolved (see normalize.py); hand overrides win",
    "joined": "the full normalised word on both parts of a word split over a line or page break",
    "hyph": "start / end: the word is the first / second part of a word split over a line or page break",
    "ocr": "original OCR output (word) or original OCR text of the line, never edited",
    "corrected": "1 if the transcription differs from the OCR output or was typed by a human",
    "abbr": "1 if the word contains an abbreviation mark (macron, tilde, &, etc.)",
    "conf": "OCR confidence 0-100",
    "script": "typeface of the line: gothic, roman or italic",
    "lang": "language of the line (ISO 639-3)",
    "reviewed": "1 if a human has reviewed the line",
    "x0": "left edge of the bounding box in page-image pixels",
    "y0": "top edge of the bounding box in page-image pixels",
    "x1": "right edge of the bounding box in page-image pixels",
    "y1": "bottom edge of the bounding box in page-image pixels",
    "img": "word image, relative to the project folder (or to --rel-to)",
    "approx": "1 if the bounding box was computed by splitting or merging words, not measured",
}
INT_FEATURES = {"pageno", "width", "height", "lineno", "corrected", "abbr", "conf", "reviewed",
                "x0", "y0", "x1", "y1", "approx"}


@dataclass
class _Rec:
    word: Word
    line: Line
    region: Region
    norm: str
    img: str
    hyph: str = ""
    joined: str = ""
    last_in_line: bool = False


@dataclass
class Walk:
    director: Callable
    slotType: str
    otext: dict
    generic: dict
    intFeatures: Set[str]
    featureMeta: dict
    stats: Dict[str, int] = field(default_factory=dict)


class _Recorder:
    """Stands in for the CV object in a dry pass over the director, to learn which features
    actually occur: Text-Fabric rejects metadata for a feature that never gets a value."""

    def __init__(self):
        self.used: Set[str] = set()
        self._n = 0

    def node(self, ntype, slots=None):
        self._n += 1
        return (ntype, self._n)

    def slot(self, key=None):
        self._n += 1
        return ("word", self._n)

    def terminate(self, node):
        pass

    def feature(self, node, **features):
        self.used.update(k for k, v in features.items() if v is not None)


def _clean(d: dict) -> dict:
    return {k: v for k, v in d.items() if v is not None and v != ""}


def _link_hyphens(seq: List[_Rec]) -> int:
    """Join words split over a line (or page) break: first part gets hyph=start."""
    n = 0
    for i, rec in enumerate(seq[:-1]):
        if rec.hyph or not rec.last_in_line or not ends_with_hyphen(rec.word.text):
            continue
        nxt = seq[i + 1]
        if nxt.hyph:
            continue
        rec.hyph, nxt.hyph = "start", "end"
        rec.norm = strip_hyphen(rec.norm)
        rec.joined = nxt.joined = rec.norm + nxt.norm
        n += 1
    return n


def _img_path(project: Project, img: str, rel_to) -> str:
    if not img or rel_to is None:
        return img
    return Path(os.path.relpath(project.root / img, rel_to)).as_posix()


def build_plan(projects: Sequence[Project], include: Sequence[str] = DEFAULT_INCLUDE,
               rules: NormRules = NormRules(), rel_to=None):
    """[(project, [(page, folio, [(region, [(line, [_Rec])])])])], number of joined split words.
    Split words are only joined within one document."""
    plan, n_hyph = [], 0
    for project in projects:
        pages, body_seq = [], []
        for pid in project.pages:
            page = project.load_page(pid)
            folio = next((ln.text for r, ln in page.iter_lines() if r.type == "foliation" and ln.words), "")
            regs = []
            for region in page.regions:
                if region.type not in include:
                    continue
                lines = []
                for line in region.lines:
                    recs = [_Rec(w, line, region, word_norm(w, rules, line.lang),
                                 _img_path(project, w.img, rel_to))
                            for w in line.words if w.text.strip()]
                    if not recs:
                        continue
                    recs[-1].last_in_line = True
                    lines.append((line, recs))
                    if region.type == "body":
                        body_seq.extend(recs)
                if lines:
                    regs.append((region, lines))
            if regs:
                pages.append((page, folio, regs))
        n_hyph += _link_hyphens(body_seq)
        if pages:
            plan.append((project, pages))
    return plan, n_hyph


def _word_features(rec: _Rec) -> dict:
    w, line = rec.word, rec.line
    return {
        "wid": w.id,
        "pos": w.pos or None,
        "lemma": w.lemma or None,
        "text": w.text,
        "after": "" if rec.hyph == "start" else " ",
        "norm": rec.norm,
        "joined": rec.joined,
        "hyph": rec.hyph,
        "ocr": w.ocr,
        "corrected": 1 if (not w.ocr or w.text != w.ocr) else None,
        "abbr": 1 if has_abbreviation(w.text) else None,
        "conf": int(round(w.conf)) if w.conf >= 0 else None,
        "script": line.script,
        "lang": line.lang,
        "x0": w.bbox[0], "y0": w.bbox[1], "x1": w.bbox[2], "y1": w.bbox[3],
        "img": rec.img,
        "approx": 1 if w.bbox_approx else None,
    }


def build_walk(projects: Union[Project, Sequence[Project]], include: Sequence[str] = DEFAULT_INCLUDE,
               rules: NormRules = NormRules(), rel_to=None, name: Optional[str] = None) -> Walk:
    if isinstance(projects, Project):
        projects = [projects]
    projects = list(projects)
    plan, n_hyph = build_plan(projects, include, rules, rel_to)
    stats = {"documents": len(plan), "pages": 0, "lines": 0, "words": 0, "hyphenated": n_hyph}

    def director(cv):
        for project, pages in plan:
            meta = project.meta or {}
            doc = cv.node("document")
            cv.feature(doc, **_clean({
                "doc": project.doc, "title": project.title or project.doc,
                "author": meta.get("author"), "date": meta.get("date"),
                "publisher": meta.get("publisher"), "source": meta.get("source")}))
            for pno, (page, folio, regs) in enumerate(pages, start=1):
                stats["pages"] += 1
                pn = cv.node("page")
                cv.feature(pn, **_clean({"pageno": pno, "pageid": page.id, "folio": folio,
                                         "image": _img_path(project, page.image, rel_to),
                                         "width": page.width, "height": page.height}))
                lineno = 0
                for region, lines in regs:
                    rn = cv.node("region")
                    cv.feature(rn, regiontype=region.type)
                    for line, recs in lines:
                        lineno += 1
                        stats["lines"] += 1
                        ln = cv.node("line")
                        cv.feature(ln, **_clean({
                            "lineno": lineno, "script": line.script, "lang": line.lang,
                            "reviewed": 1 if line.reviewed else None, "ocr": line.ocr,
                            "x0": line.bbox[0], "y0": line.bbox[1], "x1": line.bbox[2], "y1": line.bbox[3],
                        }))
                        for rec in recs:
                            slot = cv.slot()
                            stats["words"] += 1
                            cv.feature(slot, **_clean(_word_features(rec)))
                        cv.terminate(ln)
                    cv.terminate(rn)
                cv.terminate(pn)
            cv.terminate(doc)

    # TF requires metadata for exactly the features that occur: run the director once on a
    # recorder, keep only those, and reset the counters for the real run.
    recorder = _Recorder()
    director(recorder)
    undeclared = recorder.used - set(FEATURE_DESCRIPTIONS)
    if undeclared:
        raise RuntimeError(f"internal error: features without description: {sorted(undeclared)}")
    for key in ("pages", "lines", "words"):
        stats[key] = 0

    title = name or (projects[0].title or projects[0].doc if len(projects) == 1 else "page2fabric corpus")
    return Walk(
        director=director,
        slotType="word",
        otext={
            "fmt:text-orig-full": "{text}{after}",
            "fmt:text-norm-full": "{norm}{after}",
            "sectionTypes": "document,page,line",
            "sectionFeatures": "doc,pageno,lineno",
        },
        generic={"name": title, "version": "0.1", "writtenBy": f"page2fabric {__version__}",
                 "description": "Word-level diplomatic transcription and page structure for early modern Dutch print"},
        intFeatures=set(INT_FEATURES) & recorder.used,
        featureMeta={k: {"description": v} for k, v in FEATURE_DESCRIPTIONS.items() if k in recorder.used},
        stats=stats,
    )


def export_tf(projects: Union[Project, Sequence[Project]], out_dir, include: Sequence[str] = DEFAULT_INCLUDE,
              rules: NormRules = NormRules(), strict: bool = False, force: bool = False,
              rel_to=None, name: Optional[str] = None, logical_dir=None, alignment_file=None):
    """Write the Text-Fabric dataset to ``out_dir``. Returns (ok, stats).

    ``rel_to``: make the ``img`` / ``image`` paths relative to this folder (for a dataset made
    of several projects: the folder that holds them).
    """
    try:
        from tf.convert.walker import CV
        from tf.fabric import Fabric
    except ImportError as exc:
        raise RuntimeError("text-fabric is missing: pip install 'page2fabric[tf]'") from exc
    if (logical_dir is None) != (alignment_file is None):
        raise ValueError("logical_dir and alignment_file must be supplied together")
    projects = [projects] if isinstance(projects, Project) else list(projects)
    if logical_dir is not None and len(projects) != 1:
        raise ValueError("TEI logical layers currently require one matching project per export")
    if alignment_file is not None:
        import json

        alignment = json.loads(Path(alignment_file).read_text(encoding="utf-8"))
        if alignment.get("doc") != projects[0].doc:
            raise ValueError(f"alignment is for {alignment.get('doc')}, not {projects[0].doc}")
        coverage = alignment.get("stats", {}).get("coverage", 0.0)
        if coverage < 0.5:
            raise ValueError(f"TEI alignment coverage is only {coverage:.1%}; need at least 50% "
                             "before exporting, to avoid incomplete or misleading spans. "
                             "The existing TF output was not changed.")
    walk = build_walk(projects, include, rules, rel_to, name)
    if walk.stats["documents"] == 0:
        raise RuntimeError("nothing to export: no page has any text in the included regions "
                           f"({', '.join(include)})")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cv = CV(Fabric(locations=str(out_dir)))
    ok = cv.walk(
        walk.director, walk.slotType, otext=walk.otext, generic=walk.generic,
        intFeatures=walk.intFeatures, featureMeta=walk.featureMeta, warn=strict, force=force,
    )
    if ok and logical_dir is not None:
        from .tf_layers import merge_tf_layers

        walk.stats["layers"] = merge_tf_layers(out_dir, projects[0], logical_dir,
                                                alignment_file, include=include)
    return bool(ok), walk.stats
