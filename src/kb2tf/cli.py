"""TEI XML to Text-Fabric, with optional historical Dutch POS and lemma tagging."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


def _safe_id(value):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", value).strip("_") or "document"


def cmd_structure_xml(args):
    from .logical import write_logical_data

    doc = _safe_id(args.doc) if args.doc else _safe_id(Path(args.xml).stem)
    out = Path(args.out) if args.out else Path("work") / "logical" / doc
    stats = write_logical_data(args.xml, out, doc_id=doc)
    print(f"{stats['tokens']} TEI tokens ({stats['running_text_tokens']} running text), "
          f"{stats['logical_nodes']} logical nodes, {stats['syntactic_nodes']} syntactic spans -> {out}")
    return 0


def cmd_export_xml_tf(args):
    from .export_xml_tf import export_xml_tf

    sources = []
    for source in args.xml:
        path = Path(source)
        sources.extend(sorted(path.rglob("*.xml")) if path.is_dir() else [path])
    if not sources:
        raise ValueError("no XML files found")
    if args.doc and len(sources) != 1:
        raise ValueError("--doc can only be used when converting one XML file")
    root_out = Path(args.out) if args.out else (Path("tf/xml") if len(sources) == 1 else Path("tf/books"))
    if len({source.stem for source in sources}) != len(sources):
        raise ValueError("input XML files must have unique filename stems for batch export")
    for source in sources:
        doc = _safe_id(args.doc) if args.doc else _safe_id(source.stem)
        out = root_out if len(sources) == 1 else root_out / doc
        stats = export_xml_tf(source, out, doc_id=doc, tagger_command=args.tagger_command,
                              tagger_cwd=args.tagger_cwd, tagger_url=args.tagger_url)
        print(f"{source}: {stats['words']} word slots, {stats['tei_pages']} TEI page spans, "
              f"{stats['logical_nodes']} logical nodes, {stats['syntactic_nodes']} syntactic nodes -> {out}")
        if stats["annotated_words"]:
            print(f"  {stats['annotated_words']} words annotated with POS/lemma; "
                  f"{stats['annotated_punctuation']} punctuation tags")
        else:
            print("  no POS/lemma tagger configured; export contains no pos.tf or lemma.tf")
    return 0


def cmd_export_tei_tff(args):
    from .tff_backend import export_tei_tff

    sources = []
    for source in args.xml:
        path = Path(source)
        sources.extend(sorted(path.rglob("*.xml")) if path.is_dir() else [path])
    if not sources:
        raise ValueError("no XML files found")
    if args.doc and len(sources) != 1:
        raise ValueError("--doc can only be used when converting one XML file")
    root_out = Path(args.out) if args.out else (Path("tf/tff") if len(sources) == 1 else Path("tf/tff-books"))
    if len({source.stem for source in sources}) != len(sources):
        raise ValueError("input XML files must have unique filename stems for batch export")
    for source in sources:
        doc = _safe_id(args.doc) if args.doc else _safe_id(source.stem)
        out = root_out if len(sources) == 1 else root_out / doc
        stats = export_tei_tff(source, out, doc_id=doc, make_app=args.app)
        print(f"{source}: TFF created {stats['tf_files']} TF files -> {out}")
        if stats.get("app_dir"):
            print(f"  Text-Fabric app -> {stats['app_dir']}")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(prog="kb2tf", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    structure = sub.add_parser("structure-xml", help="write TEI token, logical, and syntactic intermediates")
    structure.add_argument("xml", help="TEI XML transcription")
    structure.add_argument("--out", help="intermediate output folder")
    structure.add_argument("--doc", help="document id (defaults to the XML filename stem)")
    structure.set_defaults(func=cmd_structure_xml)

    export = sub.add_parser("export-xml-tf", help="export TEI XML directly to Text-Fabric")
    export.add_argument("xml", nargs="+", help="TEI XML file(s) or folders containing TEI XML files")
    export.add_argument("--out", help="output folder (default: tf/xml; batch mode writes one dataset per book under tf/books)")
    export.add_argument("--doc", help="document id (defaults to the XML filename stem)")
    export.add_argument("--tagger-command", help="GaLAHaD tokenized-TEI runner command; use {input} and {output} placeholders")
    export.add_argument("--tagger-cwd", help="working directory for the tagger (optional; may be configured in ~/.kb2tf.json)")
    export.add_argument("--tagger-url", help="GaLAHaD HTTP service base URL, e.g. http://localhost:8765 (also configurable in ~/.kb2tf.json)")
    export.set_defaults(func=cmd_export_xml_tf)

    tff_export = sub.add_parser("export-tei-tff", help="convert TEI to Text-Fabric with Text-Fabric Factory")
    tff_export.add_argument("xml", nargs="+", help="TEI XML file(s) or folders containing TEI XML files")
    tff_export.add_argument("--out", help="output folder (default: tf/tff; batch mode writes one dataset per book)")
    tff_export.add_argument("--doc", help="document id (defaults to the XML filename stem)")
    tff_export.add_argument("--app", action="store_true", help="also generate a Text-Fabric browser app and docs")
    tff_export.set_defaults(func=cmd_export_tei_tff)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (RuntimeError, FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
