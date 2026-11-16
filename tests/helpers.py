"""Shared test helpers: a hand-built project, a stand-in for Text-Fabric's CV, a fake Streamlit."""

from __future__ import annotations

import pytest
from PIL import Image

from page2fabric.crops import write_word_crops
from page2fabric.schema import Line, Page, Project, Region, Word


def _tesseract_nld_available() -> bool:
    try:
        import pytesseract

        return "nld" in pytesseract.get_languages()
    except Exception:
        return False


needs_tesseract = pytest.mark.skipif(not _tesseract_nld_available(),
                                     reason="tesseract with nld traineddata not available")


def mk_line(pid, n, texts, y, ocrs=None, **kw):
    words = []
    for i, t in enumerate(texts, start=1):
        words.append(Word(id=f"{pid}_l{n:02d}_w{i:02d}", text=t, conf=90.0,
                          ocr=(ocrs[i - 1] if ocrs else t),
                          bbox=[20 + (i - 1) * 120, y, 120 + (i - 1) * 120, y + 30]))
    return Line(id=f"{pid}_l{n:02d}", words=words, bbox=[20, y, 20 + 120 * len(texts), y + 30],
                ocr=" ".join(w.ocr for w in words), **kw)


def make_project(tmp_path, title="Test book", name="proj", doc="test") -> Project:
    """Two pages. Hyphenated words end line l02 (ghe-|meyne) and page 1 (voort-|gaen)."""
    project = Project.create(tmp_path / name, doc=doc, title=title)
    p1 = Page(id="p001", image="pages/p001.png", width=800, height=500, regions=[
        Region("p001_r01", "head", [mk_line("p001", 1, ["Van", "de"], 20)]),
        Region("p001_r02", "body", [
            mk_line("p001", 2, ["Dese", "ghe⸗"], 100),
            mk_line("p001", 3, ["meyne", "gheē"], 150, ocrs=["meyne", "ghee"]),
            mk_line("p001", 4, ["laetste", "voort-"], 200),
        ]),
        Region("p001_r03", "margin", [mk_line("p001", 5, ["Nota", "bene"], 250)]),
        Region("p001_r04", "catchword", [mk_line("p001", 6, ["gae"], 450)]),
    ])
    p2 = Page(id="p002", image="pages/p002.png", width=800, height=500, regions=[
        Region("p002_r01", "body", [mk_line("p002", 1, ["gaen", "ende"], 100)]),
    ])
    for page in (p1, p2):
        img = Image.new("L", (800, 500), 240)
        img.save(project.root / page.image)
        write_word_crops(project, page, image=img)
        project.save_page(page)
    return project


class FakeCV:
    """Emulates the parts of tf.convert.walker.CV that the director uses."""

    def __init__(self):
        self.nodes, self.slots, self.active, self.feats = {}, [], [], {}
        self._n = 0

    def node(self, ntype):
        self._n += 1
        nid = ("n", self._n)
        self.nodes[nid] = {"type": ntype, "slots": []}
        self.active.append(nid)
        return nid

    def slot(self):
        sid = ("s", len(self.slots) + 1)
        self.slots.append(sid)
        for a in self.active:
            self.nodes[a]["slots"].append(sid)
        return sid

    def terminate(self, n):
        self.active.remove(n)

    def feature(self, n, **kw):
        for k, v in kw.items():
            assert v is not None and v != "", f"empty value passed for {k}"
        self.feats.setdefault(n, {}).update(kw)

    def of_type(self, ntype):
        return [n for n, d in self.nodes.items() if d["type"] == ntype]


class Rerun(Exception):
    pass


class FakeContainer:
    def __init__(self, st):
        self._st = st

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def text_input(self, label, value="", key=None, **kw):
        return self._st.overrides.get(key, value)

    def selectbox(self, label, options, index=0, key=None, **kw):
        options = list(options)
        return self._st.overrides.get(key, options[index] if options else None)

    def number_input(self, label, min_value=None, max_value=None, value=0, key=None, **kw):
        return self._st.overrides.get(key, value)

    def checkbox(self, label, value=False, key=None, **kw):
        return self._st.overrides.get(key, value)

    def button(self, label, **kw):
        return self._st.buttons.get(label, False)

    def form_submit_button(self, label, **kw):
        return self._st.submit

    def columns(self, spec):
        n = spec if isinstance(spec, int) else len(spec)
        return [FakeContainer(self._st) for _ in range(n)]

    def expander(self, *a, **k):
        return FakeContainer(self._st)

    def form(self, *a, **k):
        return FakeContainer(self._st)

    def __getattr__(self, name):  # info, warning, image, caption, code, write, progress, ...
        return lambda *a, **k: None


class FakeStreamlit(FakeContainer):
    def __init__(self, **kw):
        super().__init__(self)
        self.sidebar = FakeContainer(self)
        self.session_state = {}
        self.overrides = dict(kw.get("overrides", {}))
        self.buttons = dict(kw.get("buttons", {}))
        self.submit = kw.get("submit", False)

    def rerun(self):
        raise Rerun()


def check_like_tf(walk, cv):
    """The validation rules of tf.convert.walker.CV.walk as documented, applied to a FakeCV run.

    * every feature that occurs has metadata, and no metadata exists for a feature that never occurs
    * integer features occur and only hold integers
    * every section type is a node type, every section node has its section feature
    * every feature used in a text format occurs; fmt:text-orig-full exists; generic is not empty
    * reserved features are not declared; every slot lies inside a section
    """
    import re

    written = {k for feats in cv.feats.values() for k, v in feats.items() if v is not None}
    meta = set(walk.featureMeta)
    assert written <= meta, f"feature without metadata: {sorted(written - meta)}"
    assert meta <= written, f"metadata for a feature that never occurs: {sorted(meta - written)}"
    assert not meta & {"otype", "oslots", "otext"} and walk.generic
    assert walk.intFeatures <= written, f"int feature that never occurs: {sorted(walk.intFeatures - written)}"
    for feats in cv.feats.values():
        for f in walk.intFeatures & set(feats):
            assert isinstance(feats[f], int), f"{f} is not an integer: {feats[f]!r}"
    types = walk.otext["sectionTypes"].split(",")
    feats = walk.otext["sectionFeatures"].split(",")
    assert len(types) == len(feats)
    for t, f in zip(types, feats):
        nodes = cv.of_type(t)
        assert nodes, f"section type {t} has no nodes"
        for n in nodes:
            assert f in cv.feats.get(n, {}), f"section node {n} ({t}) lacks {f}"
    assert "fmt:text-orig-full" in walk.otext
    for key, template in walk.otext.items():
        if key.startswith("fmt:"):
            for field in re.findall(r"\{(\w+)\}", template):
                assert field in written, f"{key} uses {field}, which never occurs"
    top = cv.of_type(types[0])
    covered = {s for n in top for s in cv.nodes[n]["slots"]}
    assert covered == set(cv.slots), "slots outside sections"
