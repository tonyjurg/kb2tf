"""Text-Fabric Factory based TEI conversion backend.

This backend deliberately lives beside :mod:`export_xml_tf`; it does not replace
the established exporter. TFF expects a repository-shaped directory tree, so
single-file inputs are staged in a temporary workspace before conversion.
"""
from __future__ import annotations

import importlib.util
import os
import re
import shutil
import tempfile
from pathlib import Path

from .xml_security import parse_xml_file


def _tff_import():
    """Import TFF lazily and explain how to install the optional dependency."""
    if importlib.util.find_spec("tff") is None:
        raise RuntimeError(
            "Text-Fabric Factory is required for this command; install it with `pip install -e '.[tff]'`"
        )
    try:
        from tff.convert.tei import TEI
    except ImportError as exc:
        raise RuntimeError(f"could not import Text-Fabric Factory: {exc}") from exc
    return TEI


def _normalize_tei(source: Path, target: Path, doc_id: str) -> None:
    """Validate source safely and produce a minimal namespaced TEI 1 document.

    The KB sample uses unnamespaced TEI.2 plus an external DBNL DTD. TFF's
    TEI walker expects regular TEI markup and parses with lxml, so remove the
    external declaration and normalize the root only after a bounded,
    entity-safe parse by kb2tf.
    """
    root = parse_xml_file(source)
    tei_ns = "http://www.tei-c.org/ns/1.0"
    root_tag = root.tag.rsplit("}", 1)[-1]
    if root_tag not in {"TEI", "TEI.2"}:
        raise ValueError(f"unsupported TEI root element <{root_tag}> in {source}")
    root.tag = f"{{{tei_ns}}}TEI"
    for element in root.iter():
        if not isinstance(element.tag, str):
            continue
        if not element.tag.startswith("{"):
            element.tag = f"{{{tei_ns}}}{element.tag}"
    try:
        from defusedxml import ElementTree as SafeET

        payload = SafeET.tostring(root, encoding="utf-8", xml_declaration=True)
    except Exception as exc:
        raise RuntimeError(f"could not normalize TEI source {source}: {exc}") from exc
    target.write_bytes(payload)


def export_tei_tff(xml_path, out_dir, doc_id: str = "", make_app: bool = False) -> dict:
    """Convert one TEI XML file with TFF, optionally generating the browser app."""
    TEI = _tff_import()
    source = Path(xml_path).resolve()
    out = Path(out_dir).resolve()
    doc_id = doc_id or re.sub(r"[^A-Za-z0-9_-]+", "_", source.stem).strip("_") or "document"
    safe_doc = re.sub(r"[^A-Za-z0-9_-]+", "_", doc_id).strip("_") or "document"

    with tempfile.TemporaryDirectory(prefix="kb2tf-tff-") as temporary:
        workspace = Path(temporary) / "github" / "tonyj" / "kb2tf"
        tei_dir = workspace / "tei" / "source" / "input"
        tei_dir.mkdir(parents=True)
        normalized = tei_dir / f"{safe_doc}.xml"
        _normalize_tei(source, normalized, safe_doc)

        # TFF derives the conversion paths from repository-relative conventions.
        # Section model II represents a one-document corpus with chapter/chunk
        # navigation and avoids introducing a folder/file hierarchy.
        from .export_xml_tf import _header_features
        from datetime import datetime, timezone

        metadata = _header_features(parse_xml_file(source), safe_doc, source,
                                    datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"))
        source_config = workspace / "app" / "config_custom.yaml"
        source_config.parent.mkdir(parents=True, exist_ok=True)
        title = str(metadata.get("title", safe_doc)).replace("'", "''")
        source_config.write_text(
            "apiVersion: 3\n"
            "provenanceSpec:\n"
            f"  corpus: '{title}'\n"
            f"  version: '{safe_doc}'\n"
            "typeDisplay:\n"
            "  word:\n"
            "    features: lemma\n"
            "    featuresBare: lemma\n",
            encoding="utf-8",
        )
        previous_cwd = Path.cwd()
        try:
            os.chdir(workspace)
            T = TEI(teiDir="tei", tei="source", tf="1.0.0", verbose=-1)
            tasks = {"check": True, "convert": True, "load": True, "app": make_app}
            ok = T.task(**tasks, validate=False)
        finally:
            os.chdir(previous_cwd)
        if not ok:
            raise RuntimeError("Text-Fabric Factory conversion did not complete successfully")

        # TFF writes its default repository tree. Copy the concrete TF version
        # to the caller's requested destination, preserving generated file names.
        generated_tf = workspace / "tf"
        if not generated_tf.is_dir():
            raise RuntimeError("Text-Fabric Factory completed without creating a tf directory")
        version_dirs = sorted(path for path in generated_tf.iterdir() if path.is_dir())
        source_tf = version_dirs[-1] if version_dirs else generated_tf
        out.mkdir(parents=True, exist_ok=True)
        tf_files = list(source_tf.glob("*.tf"))
        if not tf_files:
            raise RuntimeError("Text-Fabric Factory produced no .tf feature files")
        for feature in tf_files:
            shutil.copy2(feature, out / feature.name)

        app_dir = None
        if make_app:
            for generated_app in (workspace / "app", workspace / "docs"):
                if generated_app.is_dir():
                    destination = out / generated_app.name
                    shutil.copytree(generated_app, destination, dirs_exist_ok=True)
                    if generated_app.name == "app":
                        app_dir = destination
        return {"doc": safe_doc, "tf_files": len(tf_files),
                "app_dir": str(app_dir) if app_dir else "", "out": str(out)}
