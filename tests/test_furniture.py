from page2fabric.furniture import estimate_tilt, organize
from page2fabric.ocr.base import OcrLine, OcrWord

W, H = 1000, 1400


def line(text, x0, y0, x1, y1, tilt=0.0):
    """A line of evenly spaced words; ``tilt`` shifts the boxes down with x (a skewed photo)."""
    words = text.split()
    step = (x1 - x0) / len(words)
    out = []
    for i, t in enumerate(words):
        a = x0 + i * step
        b = a + step * 0.8
        dy = int(tilt * ((a + b) / 2))
        out.append(OcrWord(t, (int(a), y0 + dy, int(b), y1 + dy)))
    return OcrLine(out)


def kinds(lines, **kw):
    ordered, types = organize(lines, W, H, **kw)
    return [(" ".join(w.text for w in ln.words), t) for ln, t in zip(ordered, types)]


def single_column(n=8):
    return [line("een twee drie vier vijf", 150, 300 + 60 * i, 850, 340 + 60 * i) for i in range(n)]


def test_head_signature_catchword_single_column():
    lines = [line("Van de Practijcke", 300, 100, 600, 140)] + single_column() + [
        line("A2", 150, 1250, 200, 1290), line("varen", 700, 1250, 820, 1290)]
    types = [t for _, t in kinds(lines)]
    assert types == ["head"] + ["body"] * 8 + ["signature", "catchword"]


def test_signature_and_catchword_on_one_baseline_are_split():
    lines = single_column() + [line("A2 varen", 150, 1250, 820, 1290)]
    lines[-1].words[1].bbox = (700, 1250, 820, 1290)  # large gap after the mark
    assert [t for _, t in kinds(lines)][-2:] == ["signature", "catchword"]


def test_lone_number_above_the_text_is_foliation_even_when_close():
    lines = [line("114", 150, 255, 200, 295)] + single_column()  # gap to the text is small
    assert kinds(lines)[0] == ("114", "foliation")


def test_marginal_note_outside_the_column_and_merged_reference():
    lines = single_column()
    lines.append(line("Nota bene", 20, 800, 110, 840))
    merged = line("een twee drie vier vijf Mat.23.17", 150, 900, 850, 940)
    merged.words[-1].bbox = (900, 900, 990, 940)  # reference far right of the text block
    lines.append(merged)
    res = kinds(lines)
    assert ("Nota bene", "margin") in res and ("Mat.23.17", "margin") in res
    assert ("een twee drie vier vijf", "body") in res


def test_title_page_is_not_mistaken_for_furniture():
    lines = [line("Het Eerste", 300, 100, 700, 160), line("Boeck", 400, 300, 600, 360),
             line("Anno 1583", 400, 900, 600, 960)]
    assert {t for _, t in kinds(lines)} == {"body"}


def test_two_columns_are_read_left_to_right_whatever_the_input_order():
    left = [line(f"L{i} a b c d", 100, 300 + 60 * i, 480, 340 + 60 * i) for i in range(6)]
    right = [line(f"R{i} a b c d", 520, 300 + 60 * i, 900, 340 + 60 * i) for i in range(6)]
    interleaved = [x for pair in zip(right, left) for x in pair]
    res = kinds(interleaved)
    assert [t.split()[0] for t, _ in res] == [f"L{i}" for i in range(6)] + [f"R{i}" for i in range(6)]


def test_scan_banner_and_page_edge_noise_and_tilted_page():
    tilt = 0.05
    cols = [line(f"{c}{i} a b c d", x0, 300 + 60 * i, x0 + 380, 340 + 60 * i, tilt)
            for i in range(6) for c, x0 in (("L", 100), ("R", 520))]
    lines = cols + [
        line("114", 100, 230, 150, 270, tilt),
        line("Early European Books, Copyright 2011 ProQuest LLC", 100, 1380, 700, 1400),
        line("x", 990, 500, 995, 520),
        line("Luc 21 15", 15, 600, 95, 640, tilt),
    ]
    paper = (0, 0, 960, 1360)
    res = kinds(lines, paper=paper)
    types = dict(res)
    assert res[0] == ("114", "foliation")
    assert types["Early European Books, Copyright 2011 ProQuest LLC"] == "scanmeta"
    assert types["x"] == "noise" and types["Luc 21 15"] == "margin"
    body = [t.split()[0] for t, k in res if k == "body"]
    assert body == [f"L{i}" for i in range(6)] + [f"R{i}" for i in range(6)]  # columns despite the tilt


def test_tilt_estimate_and_empty_page():
    lines = [line("een twee drie vier vijf", 100, 300 + 60 * i, 800, 340 + 60 * i, 0.05) for i in range(5)]
    assert abs(estimate_tilt(lines) - 0.05) < 0.01
    assert organize([], W, H) == ([], [])
