from PIL import Image

from page2fabric.preprocess import estimate_skew, preprocess


def _page(skew=0.0):
    import make_sample_page

    return make_sample_page.render(skew=skew)


def test_estimates_known_skew():
    for angle in (2.0, -1.5):
        found = estimate_skew(_page(angle))
        assert abs(found - (-angle)) <= 0.3, (angle, found)


def test_straight_page_and_blank_page_are_left_alone():
    assert abs(estimate_skew(_page(0.0))) <= 0.3
    assert estimate_skew(Image.new("L", (800, 1000), 240)) == 0.0


def test_preprocess_straightens_and_records_provenance():
    img, info = preprocess(_page(2.0))
    assert info["deskew"] is True and abs(info["skew_deg"] + 2.0) <= 0.3
    assert abs(estimate_skew(img)) <= 0.3  # now straight
    _, info = preprocess(_page(2.0), deskew=False)
    assert "skew_deg" not in info
