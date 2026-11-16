"""Smoke-test the review UI against a fake Streamlit (checks our logic, not Streamlit itself)."""

import pytest

from page2fabric import review_app
from helpers import FakeStreamlit, Rerun


def run(project, st):
    return review_app.main(st, argv=["--project", str(project.root)])


def test_renders_without_saving_when_nothing_submitted(project):
    before = (project.root / "pages" / "p001.json").read_text()
    st = FakeStreamlit()
    run(project, st)
    assert (project.root / "pages" / "p001.json").read_text() == before


def test_missing_project_path_shows_a_hint_instead_of_crashing(tmp_path):
    run_args = review_app.main(FakeStreamlit(), argv=["--project", str(tmp_path / "nope")])
    assert run_args is None


def test_saving_edits(project):
    st = FakeStreamlit(submit=True, overrides={
        "0_p001_l01_t": "Van de Practijcke",           # head line gets a third word
        "0_p001_l01_v": True,                          # ... and is marked reviewed
        "0_p001_l03_t": "meyne gheen",                 # correct the abbreviation word
        "0_p001_l05_r": "body",                        # margin line becomes body
        "0_p001_l02_g": "lat", "0_p001_l02_s": "roman",
    })
    with pytest.raises(Rerun):
        run(project, st)
    assert st.session_state["rev"] == 1
    page = project.load_page("p001")
    lines = {ln.id: (r.type, ln) for r, ln in page.iter_lines()}
    head = lines["p001_l01"][1]
    assert head.text == "Van de Practijcke" and head.reviewed == 1
    new = head.words[2]
    assert new.ocr == "" and new.bbox_approx == 1 and new.img and (project.root / new.img).exists()
    fixed = lines["p001_l03"][1].words[1]
    assert (fixed.text, fixed.ocr) == ("gheen", "ghee")
    assert lines["p001_l05"][0] == "body"
    assert [r.type for r in page.regions] == ["head", "body", "catchword"]  # margin merged into body
    assert (lines["p001_l02"][1].lang, lines["p001_l02"][1].script) == ("lat", "roman")


def test_delete_and_split(project):
    st = FakeStreamlit(submit=True, overrides={"0_p001_l01_d": True, "0_p001_l03_p": 1,
                                               "0_p001_l03_r": "margin"})
    with pytest.raises(Rerun):
        run(project, st)
    page = project.load_page("p001")
    ids = [ln.id for _, ln in page.iter_lines()]
    assert "p001_l01" not in ids and "p001_l07" in ids  # head deleted, l03 split into l03 + new line
    assert not (project.root / "crops/p001/p001_l01_w01.png").exists()  # its crops are pruned
    assert {ln.id: r.type for r, ln in page.iter_lines()}["p001_l07"] == "margin"


def test_changed_word_loses_its_stale_norm_override(project):
    page = project.load_page("p001")
    page.regions[1].lines[1].words[1].norm_override = "gheem"
    project.save_page(page)
    st = FakeStreamlit(submit=True, overrides={"0_p001_l03_t": "meyne gheeen"})
    with pytest.raises(Rerun):
        run(project, st)
    assert project.load_page("p001").regions[1].lines[1].words[1].norm_override == ""


def test_mark_all_reviewed_button(project):
    st = FakeStreamlit(buttons={"Mark all lines on this page reviewed": True})
    with pytest.raises(Rerun):
        run(project, st)
    assert all(ln.reviewed for _, ln in project.load_page("p001").iter_lines())
