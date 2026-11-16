"""A tiny stand-in for archive.org on localhost: search, metadata and downloads (with Range).

Items are made of synthetic pages: an ABBYY XML in half the pixel size of the JP2 images
(to exercise scaling), with a page number, eight text lines and a hyphenated word at the
end of the first page's third line (``ghe-`` / ``meyne``) and of the last page (``voort-``).
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from PIL import Image, ImageDraw

W, H = 1000, 1400  # image size; the ABBYY file uses half of it


def jp2_supported() -> bool:
    try:
        buf = io.BytesIO()
        Image.new("L", (16, 16), 255).save(buf, format="JPEG2000")
        Image.open(io.BytesIO(buf.getvalue())).load()
        return True
    except Exception:
        return False


def page_spec(page_no: int, n_pages: int):
    """[(text, box)] lines of one page in image pixels, in no particular order."""
    lines = [("12" if page_no == 0 else str(12 + page_no), (480, 200, 540, 240))]
    for i in range(8):
        words = ["Dese", "saecke", "is", "van", "belang"]
        if page_no == 0 and i == 2:
            words[-1] = "ghe-"
        if page_no == 0 and i == 3:
            words[0] = "meyne"
        if page_no == n_pages - 1 and i == 7:
            words[-1] = "voort-"
        y = 300 + 60 * i
        lines.append((" ".join(words), [(100 + 150 * j, y, 100 + 150 * j + 100, y + 40) for j in range(5)]))
    lines.append(("Early European Books, Copyright 2011 ProQuest LLC",
                  [(100, 1370, 400, 1395)]))  # banner below the paper
    return lines


def abbyy_xml(n_pages: int) -> bytes:
    def chars(word, box, start=True):
        x0, y0, x1, y1 = [v // 2 for v in box]
        step = (x1 - x0) / len(word)
        out = []
        for i, ch in enumerate(word):
            ch = "¬" if ch == "-" and i == len(word) - 1 else ch
            flag = ' wordStart="true"' if i == 0 else ""
            out.append(f'<charParams l="{int(x0 + i * step)}" t="{y0}" r="{int(x0 + (i + 1) * step)}" '
                       f'b="{y1}"{flag} charConfidence="88">{ch}</charParams>')
        return "".join(out)

    pages = []
    for p in range(n_pages):
        lines = []
        for text, boxes in page_spec(p, n_pages):
            words = text.split()
            if isinstance(boxes, tuple):
                boxes = [boxes]
            if len(boxes) == 1 and len(words) > 1:  # banner: spread the words over one box
                x0, y0, x1, y1 = boxes[0]
                step = (x1 - x0) // len(words)
                boxes = [(x0 + k * step, y0, x0 + (k + 1) * step - 4, y1) for k in range(len(words))]
            body = "".join(chars(w, b) for w, b in zip(words, boxes))
            lines.append(f'<line l="0" t="0" r="1" b="1"><formatting lang="Dutch">{body}</formatting></line>')
        pages.append(f'<page width="{W // 2}" height="{H // 2}"><block blockType="Text"><text><par>'
                     + "".join(lines) + "</par></text></block></page>")
    xml = ('<?xml version="1.0" encoding="UTF-8"?><document xmlns="http://www.abbyy.com/FineReader_xml/'
           'FineReader10-schema-v1.xml">' + "".join(pages) + "</document>")
    return gzip.compress(xml.encode("utf-8"))


def jp2_zip(identifier: str, n_pages: int) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in range(n_pages):
            img = Image.new("L", (W, H), 235)
            d = ImageDraw.Draw(img)
            for _, boxes in page_spec(p, n_pages):
                for b in ([boxes] if isinstance(boxes, tuple) else boxes):
                    d.rectangle(b, fill=30)
            out = io.BytesIO()
            img.save(out, format="JPEG2000")
            z.writestr(f"{identifier}_jp2/{identifier}_{p:04d}.jp2", out.getvalue())
    return buf.getvalue()


class MockArchive:
    def __init__(self, items: dict):
        """items: identifier -> {"pages": n, "abbyy": bool}"""
        self.items, self.files, self.requests = items, {}, []
        for ident, spec in items.items():
            files = {f"{ident}_jp2.zip": jp2_zip(ident, spec["pages"])}
            if spec.get("abbyy", True):
                files[f"{ident}_abbyy.gz"] = abbyy_xml(spec["pages"])
            self.files[ident] = files
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, body: bytes, status=200, ctype="application/octet-stream", extra=None):
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                url = urlparse(self.path)
                parts = [p for p in url.path.split("/") if p]
                outer.requests.append((url.path, self.headers.get("Range")))
                if url.path == "/advancedsearch.php":
                    q = parse_qs(url.query)
                    ids = sorted(outer.items)
                    rows, page = int(q["rows"][0]), int(q["page"][0])
                    docs = [{"identifier": i} for i in ids[(page - 1) * rows: page * rows]]
                    body = json.dumps({"response": {"numFound": len(ids), "start": 0, "docs": docs}})
                    return self._send(body.encode(), ctype="application/json")
                if len(parts) == 2 and parts[0] == "metadata" and parts[1] in outer.items:
                    ident = parts[1]
                    files = [{"name": n, "size": str(len(b)), "md5": hashlib.md5(b).hexdigest()}
                             for n, b in outer.files[ident].items()]
                    md = {"metadata": {"identifier": ident, "title": f"Title of {ident}", "creator": "Coornhert, D.V.",
                                       "date": "1617", "publisher": "Tournay", "language": "dut"},
                          "files": files}
                    return self._send(json.dumps(md).encode(), ctype="application/json")
                if len(parts) == 3 and parts[0] == "download" and parts[2] in outer.files.get(parts[1], {}):
                    data = outer.files[parts[1]][parts[2]]
                    rng = self.headers.get("Range")
                    if rng and rng.startswith("bytes="):
                        start = int(rng[6:].split("-")[0])
                        return self._send(data[start:], status=206,
                                          extra={"Content-Range": f"bytes {start}-{len(data) - 1}/{len(data)}"})
                    return self._send(data)
                self._send(b"not found", status=404)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
