"""Show word images next to their transcription in a Jupyter notebook.

    from tf.fabric import Fabric
    from page2fabric.display import show_line, show_words

    api = Fabric(locations="myproject/tf").loadAll()
    F, L, T = api.F, api.L, api.T
    line = T.nodeFromSection(("ned-kbn-all-00014312-001", 1, 3))   # (doc, pageno, lineno)
    show_line(api, line, "workspace/items")         # root = the folder the img paths are relative to
"""

from __future__ import annotations

import base64
import html
from pathlib import Path


def _img_tag(path: Path, max_h: int) -> str:
    try:
        data = base64.b64encode(path.read_bytes()).decode("ascii")
    except OSError:
        return "<i>(image missing)</i>"
    return f'<img style="max-height:{max_h}px" src="data:image/png;base64,{data}">'


def words_html(F, nodes, root, max_h: int = 60) -> str:
    root = Path(root)
    cells = []
    for n in nodes:
        img = F.img.v(n) or ""
        text = F.text.v(n) or ""
        pic = _img_tag(root / img, max_h) if img else ""
        cells.append(
            '<div style="text-align:center;padding:4px;border:1px solid #ddd;margin:2px">'
            f'{pic}<br><span style="font-size:14px">{html.escape(text)}</span></div>'
        )
    return '<div style="display:flex;flex-wrap:wrap">' + "".join(cells) + "</div>"


def show_words(F, nodes, root, max_h: int = 60) -> None:
    from IPython.display import HTML, display

    display(HTML(words_html(F, nodes, root, max_h)))


def show_line(api, line, root, max_h: int = 60) -> None:
    show_words(api.F, api.L.d(line, otype="word"), root, max_h)
