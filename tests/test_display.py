import base64

from PIL import Image

from page2fabric.display import words_html


class _F:
    def __init__(self, **tables):
        for name, table in tables.items():
            setattr(self, name, type("Feat", (), {"v": staticmethod(table.get)}))


def test_words_html_embeds_images_and_escapes_text(tmp_path):
    Image.new("L", (8, 8), 0).save(tmp_path / "w.png")
    F = _F(img={1: "w.png", 2: "missing.png", 3: None}, text={1: "a<b", 2: "x", 3: "plain"})
    out = words_html(F, [1, 2, 3], tmp_path)
    assert "a&lt;b" in out and "data:image/png;base64," in out
    assert "(image missing)" in out and "plain" in out
    b64 = out.split("base64,")[1].split('"')[0]
    assert base64.b64decode(b64)[:4] == b"\x89PNG"
