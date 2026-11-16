import gzip

from page2fabric.ocr.abbyy import iter_pages, scale_lines

NS = "http://www.abbyy.com/FineReader_xml/FineReader10-schema-v1.xml"


def chars(word, x0, y0, x1, y1, conf="90", start="true"):
    step = (x1 - x0) / len(word)
    out = []
    for i, ch in enumerate(word):
        flag = f' wordStart="{start}"' if i == 0 else ""
        out.append(f'<charParams l="{int(x0 + i * step)}" t="{y0}" r="{int(x0 + (i + 1) * step)}" '
                   f'b="{y1}"{flag} charConfidence="{conf}">{ch}</charParams>')
    return "".join(out)


XML = f"""<?xml version="1.0" encoding="UTF-8"?>
<document xmlns="{NS}" version="1.0" producer="FineReader">
<page width="500" height="700" resolution="300">
 <block blockType="Text" l="40" t="40" r="460" b="200"><region><rect l="40" t="40" r="460" b="200"/></region>
  <text><par>
   <line baseline="60" l="50" t="40" r="400" b="60"><formatting lang="Dutch">{chars("Dese", 50, 40, 90, 60)}{chars("ghe¬", 100, 40, 140, 60, conf="50")}</formatting></line>
   <line baseline="100" l="50" t="80" r="400" b="100"><formatting lang="Dutch">{chars("meyne", 50, 80, 100, 100)}</formatting></line>
  </par></text></block>
 <block blockType="Picture" l="0" t="300" r="100" b="400"><text><par><line l="0" t="300" r="9" b="310"><formatting>{chars("zzz", 0, 300, 9, 310)}</formatting></line></par></text></block>
 <block blockType="Separator" l="250" t="40" r="252" b="600"/>
</page>
<page width="500" height="700"><block blockType="Text" l="0" t="0" r="1" b="1"><text><par>
 <line l="10" t="10" r="60" b="30"><formatting>{chars("a", 10, 10, 20, 30, conf="0.5")}<charParams l="20" t="10" r="25" b="30"> </charParams>{chars("b", 30, 10, 40, 30, start="1")}</formatting></line>
</par></text></block></page>
</document>"""


def test_parse_words_boxes_confidence_hyphen_and_block_types(tmp_path):
    f = tmp_path / "x_abbyy.gz"
    f.write_bytes(gzip.compress(XML.encode("utf-8")))
    pages = list(iter_pages(f))
    assert [p.index for p in pages] == [0, 1] and (pages[0].width, pages[0].height) == (500, 700)
    lines = pages[0].lines
    assert len(lines) == 2  # the Picture block is ignored
    assert [w.text for w in lines[0].words] == ["Dese", "ghe-"]  # U+00AC at the line end -> hyphen
    assert lines[0].words[0].bbox == (50, 40, 90, 60) and lines[0].words[0].conf == 90.0
    assert lines[0].words[1].conf == 50.0 and lines[1].words[0].text == "meyne"
    assert [w.text for w in pages[1].lines[0].words] == ["a", "b"]  # explicit space separates words
    assert pages[1].lines[0].words[0].conf == 50.0  # fractions (0.5) are read as percent


def test_plain_xml_and_scaling(tmp_path):
    f = tmp_path / "x.xml"
    f.write_text(XML, encoding="utf-8")
    page = next(iter_pages(f))
    scaled = scale_lines(page.lines, 2.0, 2.0)
    assert scaled[0].words[0].bbox == (100, 80, 180, 120)
    assert scale_lines(page.lines, 1.0, 1.0) is page.lines
