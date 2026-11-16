"""Minimal archive.org client (standard library only): search, item metadata, resumable download.

``base`` is configurable so that tests (and mirrors) can point it elsewhere.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable, Dict, List, Optional

BASE = "https://archive.org"
USER_AGENT = "page2fabric/0.2 (research tool)"
DEFAULT_QUERY = "identifier:ned-kbn*"
_RETRY_CODES = {429, 500, 502, 503, 504}


class ArchiveError(RuntimeError):
    pass


def _request(url: str, headers: Optional[dict] = None):
    return urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})


def _get_json(url: str, retries: int = 4, timeout: int = 60) -> dict:
    last = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(_request(url), timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code not in _RETRY_CODES:
                raise ArchiveError(f"{url}: HTTP {exc.code}") from exc
            last = exc
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException) as exc:
            last = exc
        time.sleep(min(2 ** attempt, 30))
    raise ArchiveError(f"{url}: {last}")


def search_identifiers(query: str = DEFAULT_QUERY, limit: Optional[int] = None, rows: int = 500,
                       base: str = BASE) -> List[str]:
    """Identifiers matching an archive.org advanced-search query, sorted by identifier."""
    found: List[str] = []
    page = 1
    while True:
        params = urllib.parse.urlencode(
            [("q", query), ("fl[]", "identifier"), ("sort[]", "identifier asc"),
             ("rows", rows), ("page", page), ("output", "json")])
        data = _get_json(f"{base}/advancedsearch.php?{params}")
        resp = data.get("response", {})
        docs = resp.get("docs", [])
        found.extend(d["identifier"] for d in docs if "identifier" in d)
        if limit and len(found) >= limit:
            return found[:limit]
        if not docs or len(found) >= int(resp.get("numFound", 0)):
            return found
        page += 1


def item_metadata(identifier: str, base: str = BASE) -> dict:
    data = _get_json(f"{base}/metadata/{urllib.parse.quote(identifier)}")
    if not data or "files" not in data:
        raise ArchiveError(f"{identifier}: no metadata (item missing or dark?)")
    return data


def _md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest, size: Optional[int] = None, md5: Optional[str] = None,
             retries: int = 5, timeout: int = 120) -> Path:
    """Download ``url`` to ``dest`` with resume (``.part`` file) and size / md5 verification."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and (size is None or dest.stat().st_size == size):
        return dest
    part = dest.with_name(dest.name + ".part")
    last = None
    for attempt in range(retries + 1):
        try:
            start = part.stat().st_size if part.exists() else 0
            if size is not None and start > size:
                part.unlink()
                start = 0
            if size is None or start < size:
                headers = {"Range": f"bytes={start}-"} if start else {}
                with urllib.request.urlopen(_request(url, headers), timeout=timeout) as r:
                    if start and r.status != 206:  # server ignored the range: start over
                        start = 0
                    with open(part, "ab" if start else "wb") as fh:
                        shutil.copyfileobj(r, fh, 1 << 20)
            if size is not None and part.stat().st_size != size:
                raise ConnectionError(f"incomplete: {part.stat().st_size} of {size} bytes")
            if md5 and _md5(part) != md5:
                part.unlink()
                raise ArchiveError(f"{dest.name}: md5 mismatch, download discarded")
            os.replace(part, dest)
            return dest
        except urllib.error.HTTPError as exc:
            if exc.code == 416 and part.exists():  # range beyond the file: restart cleanly
                part.unlink()
            elif exc.code not in _RETRY_CODES:
                raise ArchiveError(f"{url}: HTTP {exc.code}") from exc
            last = exc
        except ArchiveError as exc:
            last = exc
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException) as exc:
            last = exc
        time.sleep(min(2 ** attempt, 30))
    raise ArchiveError(f"{url}: {last}")


def pick_files(metadata: dict, identifier: str) -> Dict[str, dict]:
    """The files we need from an item: ``abbyy`` (``*_abbyy.gz``) and ``jp2`` (``*_jp2.zip``)."""
    out = {}
    for f in metadata.get("files", []):
        name = f.get("name", "")
        if name.endswith("_abbyy.gz"):
            out["abbyy"] = f
        elif name.endswith("_jp2.zip"):
            out["jp2"] = f
    return out


def fetch_item(identifier: str, raw_dir, base: str = BASE, want=("abbyy", "jp2"),
               log: Callable[[str], None] = lambda m: None) -> Dict[str, Optional[Path]]:
    """Download metadata and the wanted raw files of one item into ``raw_dir``.

    Returns ``{"metadata": Path, "abbyy": Path|None, "jp2": Path|None}``. A file that the item
    does not have comes back as None; the caller decides whether that is fatal.
    """
    raw_dir = Path(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    meta_path = raw_dir / "metadata.json"
    if meta_path.exists():
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    else:
        metadata = item_metadata(identifier, base)
        meta_path.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
    files = pick_files(metadata, identifier)
    result: Dict[str, Optional[Path]] = {"metadata": meta_path, "abbyy": None, "jp2": None}
    for key in want:
        f = files.get(key)
        if f is None:
            log(f"{identifier}: no {key} file in this item")
            continue
        size = int(f["size"]) if str(f.get("size", "")).isdigit() else None
        url = f"{base}/download/{urllib.parse.quote(identifier)}/{urllib.parse.quote(f['name'])}"
        log(f"{identifier}: {f['name']} ({(size or 0) / 1e6:.1f} MB)")
        result[key] = download(url, raw_dir / f["name"], size=size, md5=f.get("md5"))
    return result
