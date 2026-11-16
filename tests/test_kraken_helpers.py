"""Pure helpers of the Kraken backend (the model calls themselves need Kraken and are not tested)."""

import pytest

from page2fabric.ocr.kraken_backend import (char_boxes_from_cuts, record_to_line, words_from_prediction)

LINE = (100, 50, 400, 90)


def test_cut_formats():
    poly = [[(10, 5), (20, 5), (20, 30), (10, 30)], [(21, 6), (30, 6), (30, 31), (21, 31)]]
    assert char_boxes_from_cuts(poly, LINE) == [(10, 5, 20, 30), (21, 6, 30, 31)]
    assert char_boxes_from_cuts([(1, 2, 3, 4)], LINE) == [(1, 2, 3, 4)]
    assert char_boxes_from_cuts([(110, 120)], LINE) == [(110, 50, 120, 90)]
    assert char_boxes_from_cuts([], LINE) == []
    with pytest.raises(ValueError):
        char_boxes_from_cuts([(1, 2, 3)], LINE)
    with pytest.raises(ValueError):
        char_boxes_from_cuts([(110, 120)], None)  # x-range needs a line box


def test_words_split_on_whitespace_with_union_boxes_and_mean_confidence():
    boxes = [(0, 0, 10, 10), (10, 0, 20, 12), None, (30, 0, 40, 10), (40, 1, 50, 11)]
    words = words_from_prediction("ab cd", boxes, [1.0, 0.5, 0.0, 0.8, 0.8])
    assert [w.text for w in words] == ["ab", "cd"]
    assert words[0].bbox == (0, 0, 20, 12) and words[1].bbox == (30, 0, 50, 11)
    assert words[0].conf == pytest.approx(75.0) and words[1].conf == pytest.approx(80.0)


class Rec:
    def __init__(self, prediction, cuts, confidences=None, line=None):
        self.prediction, self.cuts, self.confidences, self.line = prediction, cuts, confidences or [], line


class LineObj:
    def __init__(self, boundary):
        self.boundary = boundary


def test_record_with_usable_cuts():
    cuts = [(100, 130), (130, 160), (160, 170), (170, 200)]  # one x-range per character of "ab c"
    ln = record_to_line(Rec("ab c", cuts, line={"boundary": [(100, 50), (400, 50), (400, 90), (100, 90)]}), (800, 600))
    assert [w.text for w in ln.words] == ["ab", "c"]
    assert ln.words[0].bbox == (100, 50, 160, 90) and ln.words[1].bbox == (170, 50, 200, 90)
    assert not any(w.approx for w in ln.words)


def test_record_without_usable_cuts_falls_back_to_proportional_boxes():
    rec = Rec("aa bb", cuts=[], line=LineObj([(100, 50), (400, 50), (400, 90), (100, 90)]))
    ln = record_to_line(rec, (800, 600))
    assert [w.text for w in ln.words] == ["aa", "bb"]
    assert all(w.approx for w in ln.words)
    assert ln.words[0].bbox[0] == 100 and ln.words[1].bbox[2] == 400
    with pytest.raises(ValueError):
        record_to_line(Rec("aa bb", cuts=[]), (800, 600))  # nothing to derive boxes from
