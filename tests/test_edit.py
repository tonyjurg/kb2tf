from page2fabric import edit
from page2fabric.schema import Page, Region
from helpers import mk_line


def line4():
    return mk_line("p", 1, ["aa", "bbbb", "cc", "dd"], 100)  # boxes x: 20-120, 140-240, 260-360, 380-480


def test_unchanged_text_is_a_noop():
    ln = line4()
    assert edit.apply_line_edit(ln, "aa bbbb cc dd") is False


def test_one_to_one_correction_keeps_box_and_original_ocr():
    ln = line4()
    ids = [w.id for w in ln.words]
    assert edit.apply_line_edit(ln, "aa BBBB cc dd")
    w = ln.words[1]
    assert (w.id, w.text, w.ocr, w.bbox, w.bbox_approx) == (ids[1], "BBBB", "bbbb", [140, 100, 240, 130], 0)


def test_merge_gets_union_box_and_flags_it():
    ln = line4()
    edit.apply_line_edit(ln, "aa bbbbcc dd")
    assert [w.text for w in ln.words] == ["aa", "bbbbcc", "dd"]
    m = ln.words[1]
    assert m.bbox == [140, 100, 360, 130] and m.bbox_approx == 1 and m.ocr == ""
    assert m.id not in {"p_l01_w01", "p_l01_w03", "p_l01_w04"}


def test_split_divides_the_box_proportionally():
    ln = line4()
    edit.apply_line_edit(ln, "aa bb bb cc dd")
    a, b = ln.words[1], ln.words[2]
    assert a.bbox[0] == 140 and b.bbox[2] == 240 and a.bbox[2] == b.bbox[0]
    assert a.bbox_approx == b.bbox_approx == 1
    assert len({w.id for w in ln.words}) == 5  # ids stay unique


def test_insert_and_delete():
    ln = line4()
    edit.apply_line_edit(ln, "aa NEW bbbb cc dd")
    new = ln.words[1]
    assert new.text == "NEW" and new.bbox_approx == 1 and 120 <= new.bbox[0] and new.bbox[2] >= new.bbox[0] + 4
    edit.apply_line_edit(ln, "aa bbbb dd")
    assert [w.text for w in ln.words] == ["aa", "bbbb", "dd"]


def test_line_bbox_follows_the_words():
    ln = line4()
    edit.apply_line_edit(ln, "aa bbbb")
    assert ln.bbox == [20, 100, 240, 130]


def _page():
    return Page(id="p", image="x", width=1, height=1, regions=[
        Region("p_r01", "body", [mk_line("p", 1, ["a", "b", "c"], 10), mk_line("p", 2, ["d"], 50),
                                 mk_line("p", 3, ["e"], 90)])])


def test_split_line():
    page = _page()
    new = edit.split_line(page, "p_l01", 1)
    assert new.id == "p_l04" and [w.text for w in new.words] == ["b", "c"]
    assert [ln.id for _, ln in page.iter_lines()] == ["p_l01", "p_l04", "p_l02", "p_l03"]
    assert page.regions[0].lines[0].ocr == "a" and new.ocr == "b c"
    assert edit.split_line(page, "p_l02", 1) is None  # single word: nothing to split
    assert edit.split_line(page, "p_l01", 5) is None


def test_delete_line_drops_empty_regions():
    page = _page()
    assert edit.delete_line(page, "p_l02") and not edit.delete_line(page, "nope")
    for lid in ("p_l01", "p_l03"):
        edit.delete_line(page, lid)
    assert page.regions == []


def test_regroup_splits_and_merges_regions():
    page = _page()
    edit.regroup(page, {"p_l02": "margin"})
    assert [(r.type, [ln.id for ln in r.lines]) for r in page.regions] == [
        ("body", ["p_l01"]), ("margin", ["p_l02"]), ("body", ["p_l03"])]
    edit.regroup(page, {"p_l02": "body"})
    assert [(r.type, len(r.lines)) for r in page.regions] == [("body", 3)]
