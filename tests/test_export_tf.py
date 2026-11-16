"""The TF walk logic, driven by a stand-in CV object (text-fabric itself is not needed)."""

from page2fabric.export_tf import FEATURE_DESCRIPTIONS, INT_FEATURES, build_walk
from page2fabric.normalize import NormRules
from helpers import FakeCV, check_like_tf


def run(project, **kw):
    walk = build_walk(project, **kw)
    cv = FakeCV()
    walk.director(cv)
    assert cv.active == [], "every node must be terminated"
    check_like_tf(walk, cv)
    return walk, cv


def slots_where(cv, **match):
    return [s for s in cv.slots if all(cv.feats.get(s, {}).get(k) == v for k, v in match.items())]


def render(cv, line_node, feature):
    return "".join(cv.feats[s].get(feature, "") + cv.feats[s].get("after", "")
                   for s in cv.nodes[line_node]["slots"])


def test_structure_and_default_slots(project):
    walk, cv = run(project)
    assert walk.slotType == "word"
    assert len(cv.of_type("document")) == 1 and len(cv.of_type("page")) == 2
    assert len(cv.of_type("region")) == 4  # head, body, margin | body
    assert len(cv.of_type("line")) == 6
    # head 2 + body 6 + margin 2 + page 2 body 2 = 12; the catchword is not a slot
    assert len(cv.slots) == 12 == walk.stats["words"]
    assert not slots_where(cv, text="gae")


def test_section_features_exist_for_every_section_node(project):
    _, cv = run(project)
    assert cv.feats[cv.of_type("document")[0]]["title"] == "Test book"
    assert [cv.feats[p]["pageno"] for p in cv.of_type("page")] == [1, 2]
    assert [cv.feats[p]["pageid"] for p in cv.of_type("page")] == ["p001", "p002"]
    assert [cv.feats[n]["lineno"] for n in cv.of_type("line")] == [1, 2, 3, 4, 5, 1]


def test_nesting_is_contiguous_and_complete(project):
    _, cv = run(project)
    doc = cv.of_type("document")[0]
    assert cv.nodes[doc]["slots"] == cv.slots
    for ntype in ("page", "region", "line"):
        covered = [s for n in cv.of_type(ntype) for s in cv.nodes[n]["slots"]]
        assert covered == cv.slots  # each slot sits in exactly one node of the type, in order
    for n in cv.of_type("line"):
        ss = cv.nodes[n]["slots"]
        assert ss == cv.slots[cv.slots.index(ss[0]): cv.slots.index(ss[0]) + len(ss)]


def test_split_words_are_joined_across_line_and_page_breaks(project):
    walk, cv = run(project)
    assert walk.stats["hyphenated"] == 2
    start, end = slots_where(cv, hyph="start"), slots_where(cv, hyph="end")
    assert [cv.feats[s]["norm"] for s in start] == ["ghe", "voort"]  # hyphen stripped from the first part
    assert [cv.feats[s]["text"] for s in start] == ["ghe⸗", "voort-"]  # diplomatic text keeps it
    assert [cv.feats[s]["joined"] for s in start + end] == ["ghemeyne", "voortgaen", "ghemeyne", "voortgaen"]
    assert all("after" not in cv.feats[s] for s in start)  # no space after the first part


def test_text_formats_reconstruct_running_text(project):
    _, cv = run(project)
    body_lines = cv.of_type("line")[1:4]
    assert "".join(render(cv, n, "text") for n in body_lines) == "Dese ghe⸗meyne gheē laetste voort-"
    assert "".join(render(cv, n, "norm") for n in body_lines) == "Dese ghemeyne gheen laetste voort"


def test_provenance_and_flags(project):
    _, cv = run(project)
    (abbr,) = slots_where(cv, abbr=1)
    assert cv.feats[abbr]["text"] == "gheē" and cv.feats[abbr]["ocr"] == "ghee"
    assert cv.feats[abbr]["norm"] == "gheen"
    assert slots_where(cv, corrected=1) == [abbr]  # only the one that differs from its OCR
    s = slots_where(cv, text="Dese")[0]
    f = cv.feats[s]
    assert f["img"] == "crops/p001/p001_l02_w01.png" and f["conf"] == 90 and f["script"] == "gothic"
    assert (f["x0"], f["y0"], f["x1"], f["y1"]) == (20, 100, 120, 130)
    assert "corrected" not in f and "abbr" not in f


def test_norm_override_and_rules(project):
    page = project.load_page("p001")
    word = page.regions[1].lines[1].words[1]
    word.norm_override = "gheem"
    project.save_page(page)
    _, cv = run(project)
    assert cv.feats[slots_where(cv, text="gheē")[0]]["norm"] == "gheem"
    _, cv = run(project, rules=NormRules(nasal="m"))
    assert cv.feats[slots_where(cv, text="gheē")[0]]["norm"] == "gheem"


def test_include_option_controls_which_regions_become_slots(project):
    _, cv = run(project, include=("body", "head", "margin", "catchword"))
    assert len(cv.slots) == 13 and slots_where(cv, text="gae")
    _, cv = run(project, include=("body",))
    assert len(cv.slots) == 8 and len(cv.of_type("region")) == 2


def test_empty_lines_and_blank_words_create_no_nodes(project):
    page = project.load_page("p002")
    page.regions[0].lines[0].words[1].text = "  "
    page.regions[0].lines[0].words.pop(0)
    project.save_page(page)
    _, cv = run(project)
    # p002's only line has no usable word left, so the line and the whole page vanish
    assert len(cv.of_type("page")) == 1 and len(cv.of_type("line")) == 5


def test_only_features_that_occur_are_declared(project):
    walk, cv = run(project)
    written = {k for feats in cv.feats.values() for k in feats}
    assert set(walk.featureMeta) == written and set(walk.featureMeta) <= set(FEATURE_DESCRIPTIONS)
    assert walk.intFeatures == INT_FEATURES & written
    assert walk.otext["sectionTypes"].split(",") == ["document", "page", "line"]
    assert walk.otext["sectionFeatures"].split(",") == ["doc", "pageno", "lineno"]


def test_plain_text_without_abbreviations_corrections_or_split_words(project):
    """The common first-pass case: nothing corrected, no abbreviation, no hyphenated word.
    Text-Fabric rejects metadata for features that then never occur."""
    for pid in project.pages:
        page = project.load_page(pid)
        for _, ln, w in page.iter_words():
            w.text = w.ocr = "x"
        project.save_page(page)
    walk, cv = run(project)
    written = {k for feats in cv.feats.values() for k in feats}
    assert not written & {"abbr", "corrected", "hyph", "joined", "approx", "reviewed", "folio"}
    assert not set(walk.featureMeta) & {"abbr", "corrected", "hyph", "joined", "approx"}
    assert walk.stats["words"] == 12  # counters are reset after the dry pass


def test_several_documents_one_dataset(tmp_path):
    from helpers import make_project

    a = make_project(tmp_path, "Book A", name="a", doc="doc-a")
    b = make_project(tmp_path, "Book B", name="b", doc="doc-b")
    a.meta = {"author": "Coornhert", "date": "1617", "source": "https://example.org/a"}
    a.save()
    page = a.load_page("p002")
    page.regions[0].lines[0].words[-1].text = "ende-"  # ends document A with a hyphen
    a.save_page(page)
    page = a.load_page("p001")
    page.regions[0].lines[0].words[0].img = "crops/p001/p001_l01_w01.png"
    a.save_page(page)
    walk = build_walk([a, b], rel_to=tmp_path)
    cv = FakeCV()
    walk.director(cv)
    assert cv.active == [] and walk.stats["documents"] == 2
    check_like_tf(walk, cv)
    docs = cv.of_type("document")
    assert [cv.feats[d]["doc"] for d in docs] == ["doc-a", "doc-b"]
    assert cv.feats[docs[0]]["author"] == "Coornhert" and "author" not in cv.feats[docs[1]]
    assert [cv.feats[p]["pageno"] for p in cv.of_type("page")] == [1, 2, 1, 2]  # numbering restarts
    # a split word is never joined across the document boundary
    (last_a,) = slots_where(cv, text="ende-")
    assert "hyph" not in cv.feats[last_a]
    # image paths are relative to rel_to, so they stay valid for the whole dataset
    img_a = cv.feats[slots_where(cv, text="Van")[0]]["img"]
    assert img_a == "a/crops/p001/p001_l01_w01.png"
    assert {cv.feats[p]["image"] for p in cv.of_type("page")} >= {"a/pages/p001.png", "b/pages/p002.png"}
    assert walk.generic["name"] == "page2fabric corpus"


def test_folio_feature_from_foliation_region(project):
    from page2fabric.schema import Region
    from helpers import mk_line

    page = project.load_page("p002")
    page.regions.insert(0, Region("p002_r00", "foliation", [mk_line("p002", 9, ["114"], 20)]))
    project.save_page(page)
    _, cv = run(project)
    pages = cv.of_type("page")
    assert cv.feats[pages[1]]["folio"] == "114" and "folio" not in cv.feats[pages[0]]
    assert not slots_where(cv, text="114")  # a folio number is not a slot by default


def test_nothing_to_export_is_a_clear_error(tmp_path):
    from page2fabric.export_tf import export_tf
    from page2fabric.schema import Project
    import pytest

    empty = Project.create(tmp_path / "e", doc="e")
    try:
        import tf  # noqa: F401
    except ImportError:
        pytest.skip("text-fabric not installed (the check runs after the import)")
    with pytest.raises(RuntimeError, match="nothing to export"):
        export_tf(empty, tmp_path / "out")


def test_checker_catches_the_declare_everything_bug(project):
    """Regression: declaring metadata for features that never occur makes Text-Fabric refuse to save."""
    import pytest

    for pid in project.pages:
        page = project.load_page(pid)
        for _, _, w in page.iter_words():
            w.text = w.ocr = "x"
        project.save_page(page)
    walk = build_walk(project)
    cv = FakeCV()
    walk.director(cv)
    check_like_tf(walk, cv)  # fine as built
    walk.featureMeta = {k: {"description": v} for k, v in FEATURE_DESCRIPTIONS.items()}  # the old behaviour
    with pytest.raises(AssertionError, match="never occurs"):
        check_like_tf(walk, cv)
