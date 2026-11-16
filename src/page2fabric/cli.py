"""Command line interface: ocr, review, status, check, export-tf, export-gt, kb."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from .normalize import NormRules
from .schema import PROJECT_FILE, Project, safe_id


def _project_for_ocr(args) -> Project:
    root = Path(args.project)
    if (root / PROJECT_FILE).exists():
        return Project.load(root)
    return Project.create(
        root, doc=args.doc or safe_id(root.name), title=args.title or "",
        lang=args.lang or "nld", script=args.script or "gothic",
    )


def cmd_ocr(args) -> int:
    from .ocr import get_backend
    from .pipeline import build_page

    project = _project_for_ocr(args)
    if args.engine == "kraken":
        if not args.model:
            print("--model is required for the kraken engine", file=sys.stderr)
            return 2
        backend = get_backend("kraken", model=args.model, seg_model=args.seg_model, device=args.device)
    else:
        backend = get_backend("tesseract", lang=args.tesseract_lang, psm=args.psm,
                              tessdata_dir=args.tessdata_dir)
    for image in args.images:
        pid = safe_id(Path(image).stem)
        if project.has_page(pid) and not args.overwrite:
            print(f"{pid}: exists, skipped (use --overwrite to redo it; this discards corrections)")
            continue
        page = build_page(project, image, backend, page_id=pid, deskew=not args.no_deskew,
                          autocontrast=args.autocontrast, grayscale=args.grayscale,
                          script=args.script, lang=args.lang)
        n_lines = sum(len(r.lines) for r in page.regions)
        n_words = sum(1 for _ in page.iter_words())
        skew = page.engine.get("preprocess", {}).get("skew_deg", 0)
        print(f"{pid}: {n_lines} lines, {n_words} words, deskew {skew} deg")
    return 0


def cmd_review(args) -> int:
    try:
        import streamlit  # noqa: F401
    except ImportError:
        print("streamlit is missing: pip install 'page2fabric[review]'", file=sys.stderr)
        return 2
    Project.load(args.project)  # fail early with a clear message
    app = Path(__file__).with_name("review_app.py")
    cmd = [sys.executable, "-m", "streamlit", "run", str(app)]
    if args.port:
        cmd += ["--server.port", str(args.port)]
    cmd += ["--", "--project", str(Path(args.project).resolve())]
    return subprocess.call(cmd)


def cmd_status(args) -> int:
    project = Project.load(args.project)
    print(f"{project.doc}: {len(project.pages)} pages")
    print(f"{'page':<24}{'lines':>6}{'reviewed':>9}{'words':>7}{'corrected':>10}{'conf':>6}")
    tot = [0, 0, 0, 0]
    for pid in project.pages:
        page = project.load_page(pid)
        lines = [ln for _, ln in page.iter_lines()]
        words = [w for _, _, w in page.iter_words()]
        reviewed = sum(1 for ln in lines if ln.reviewed)
        corrected = sum(1 for w in words if not w.ocr or w.text != w.ocr)
        confs = [w.conf for w in words if w.conf >= 0]
        mean = sum(confs) / len(confs) if confs else 0
        print(f"{pid:<24}{len(lines):>6}{reviewed:>9}{len(words):>7}{corrected:>10}{mean:>6.0f}")
        for i, v in enumerate((len(lines), reviewed, len(words), corrected)):
            tot[i] += v
    print(f"{'total':<24}{tot[0]:>6}{tot[1]:>9}{tot[2]:>7}{tot[3]:>10}")
    return 0


def cmd_check(args) -> int:
    from .validate import check_catchwords

    problems = check_catchwords(Project.load(args.project))
    for p in problems:
        print(p)
    print(f"{len(problems)} catchword mismatch(es)")
    return 1 if problems else 0


def cmd_export_tf(args) -> int:
    from .export_tf import export_tf

    projects = [Project.load(p) for p in args.project]
    if args.out:
        out = Path(args.out)
    elif len(projects) == 1:
        out = projects[0].root / "tf"
    else:
        print("--out is required when exporting several projects", file=sys.stderr)
        return 2
    rules = NormRules(nasal=args.nasal, ampersand=args.ampersand, uv=args.uv)
    ok, stats = export_tf(projects, out, include=tuple(args.include.split(",")), rules=rules,
                          strict=args.strict, force=args.force, rel_to=args.rel_to)
    print(f"{stats['documents']} documents, {stats['pages']} pages, {stats['lines']} lines, "
          f"{stats['words']} words, {stats['hyphenated']} split words joined -> {out}")
    if not ok:
        print("Text-Fabric reported problems; see its messages above (--force writes anyway).",
              file=sys.stderr)
    return 0 if ok else 1


def cmd_export_gt(args) -> int:
    from .gt import export_gt

    project = Project.load(args.project)
    out = Path(args.out) if args.out else project.root / "gt"
    n = export_gt(project, out, include=tuple(args.include.split(",")), only_reviewed=not args.all)
    print(f"{n} line image + .gt.txt pairs -> {out}")
    return 0


def _identifiers(args) -> list:
    from . import archive

    ids = list(getattr(args, "identifiers", []) or [])
    if getattr(args, "from_list", None):
        ids += [ln.strip() for ln in Path(args.from_list).read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.startswith("#")]
    if not ids:
        if getattr(args, "skip_download", False):
            raw = Path(args.workspace) / "raw"
            ids = sorted(d.name for d in raw.iterdir() if d.is_dir()) if raw.exists() else []
        else:
            print(f"searching archive.org for {args.query!r} ...")
            ids = archive.search_identifiers(args.query, args.limit, base=args.base_url)
    if args.limit:
        ids = ids[: args.limit]
    return ids


def cmd_kb_list(args) -> int:
    from . import archive

    ids = archive.search_identifiers(args.query, args.limit, base=args.base_url)
    text = "\n".join(ids)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(f"{len(ids)} identifiers -> {args.out}")
    else:
        print(text)
        print(f"# {len(ids)} identifiers", file=sys.stderr)
    return 0


def cmd_kb_fetch(args) -> int:
    from . import archive

    ids = _identifiers(args)
    failed = 0
    for k, ident in enumerate(ids, start=1):
        print(f"[{k}/{len(ids)}] {ident}")
        try:
            archive.fetch_item(ident, Path(args.workspace) / "raw" / ident, base=args.base_url,
                               log=lambda m: print("  " + m))
        except Exception as exc:
            failed += 1
            print(f"  FAILED: {exc}")
    return 1 if failed else 0


def cmd_kb_run(args) -> int:
    from . import kb
    from .export_tf import export_tf

    ids = _identifiers(args)
    if not ids:
        print("no items to process", file=sys.stderr)
        return 2
    opts = kb.ImportOptions(page_image=args.page_image, crop_format=args.crop_format, workers=args.workers,
                            fallback=args.fallback, fallback_lang=args.fallback_lang,
                            allow_mismatch=args.allow_mismatch, overwrite=args.overwrite,
                            limit_pages=args.limit_pages)
    status = kb.run_batch(args.workspace, ids, opts, base=args.base_url, download=not args.skip_download,
                          delete_raw=args.delete_raw, force=args.force)
    states = [status.get(i, {}).get("state") for i in ids]
    print(f"{states.count('done')} done, {states.count('partial')} partial, {states.count('failed')} failed")
    if args.no_tf:
        return 1 if any(s != "done" for s in states) else 0
    projects = kb.load_projects(args.workspace, status)
    if not projects:
        print("nothing to export", file=sys.stderr)
        return 1
    ws = Path(args.workspace)
    rules = NormRules(nasal=args.nasal, ampersand=args.ampersand, uv=args.uv)
    ok, stats = export_tf(projects, ws / "tf", include=tuple(args.include.split(",")), rules=rules,
                          force=args.force_tf, rel_to=ws / "items", name=args.name)
    print(f"Text-Fabric: {stats['documents']} documents, {stats['pages']} pages, {stats['lines']} lines, "
          f"{stats['words']} words, {stats['hyphenated']} split words joined -> {ws / 'tf'}")
    if not ok:
        print("Text-Fabric reported problems; see its messages above.", file=sys.stderr)
        return 1
    return 1 if any(s != "done" for s in states) else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="page2fabric", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)

    o = sub.add_parser("ocr", help="OCR page images into a project (creates it if needed)")
    o.add_argument("project")
    o.add_argument("images", nargs="+")
    o.add_argument("--doc", help="document id (default: project folder name)")
    o.add_argument("--title", help="document title")
    o.add_argument("--engine", choices=["tesseract", "kraken"], default="tesseract")
    o.add_argument("--lang", help="language of the text, stored on lines (ISO 639-3, default nld)")
    o.add_argument("--script", choices=["gothic", "roman", "italic"], help="typeface (default gothic)")
    o.add_argument("--tesseract-lang", default="nld", help="Tesseract model(s), e.g. nld+frk")
    o.add_argument("--psm", type=int, default=3, help="Tesseract page segmentation mode")
    o.add_argument("--tessdata-dir", help="folder with custom .traineddata files")
    o.add_argument("--model", help="Kraken recognition model")
    o.add_argument("--seg-model", help="Kraken segmentation model (default: Kraken's built-in)")
    o.add_argument("--device", default="cpu", help="Kraken device for older versions (cpu, cuda:0)")
    o.add_argument("--no-deskew", action="store_true")
    o.add_argument("--autocontrast", action="store_true")
    o.add_argument("--grayscale", action="store_true")
    o.add_argument("--overwrite", action="store_true", help="redo pages that already exist")
    o.set_defaults(func=cmd_ocr)

    r = sub.add_parser("review", help="open the correction UI in the browser")
    r.add_argument("project")
    r.add_argument("--port", type=int)
    r.set_defaults(func=cmd_review)

    s = sub.add_parser("status", help="review progress per page")
    s.add_argument("project")
    s.set_defaults(func=cmd_status)

    c = sub.add_parser("check", help="check catchwords against the next page")
    c.add_argument("project")
    c.set_defaults(func=cmd_check)

    t = sub.add_parser("export-tf", help="write the Text-Fabric dataset (one or more projects)")
    t.add_argument("project", nargs="+")
    t.add_argument("--out", help="output folder (default: <project>/tf; required for several projects)")
    t.add_argument("--rel-to", help="make image paths relative to this folder (default: each project folder)")
    t.add_argument("--include", default="body,head,margin",
                   help="region types that become slots (default: body,head,margin)")
    t.add_argument("--nasal", default="n", choices=["n", "m"], help="expansion of macron/tilde on a vowel")
    t.add_argument("--ampersand", default="en", help="expansion of & in Dutch lines")
    t.add_argument("--uv", action="store_true", help="normalise u/v spelling (heuristic)")
    t.add_argument("--strict", action="store_true",
                   help="treat Text-Fabric warnings as errors (exit code 1; the data is still written)")
    t.add_argument("--force", action="store_true", help="write even if Text-Fabric reports errors")
    t.set_defaults(func=cmd_export_tf)

    g = sub.add_parser("export-gt", help="line images + .gt.txt pairs for training")
    g.add_argument("project")
    g.add_argument("--out", help="output folder (default: <project>/gt)")
    g.add_argument("--include", default="body,head,margin")
    g.add_argument("--all", action="store_true", help="also export lines not marked reviewed")
    g.set_defaults(func=cmd_export_gt)

    # ---- Koninklijke Bibliotheek / archive.org batch -------------------------------
    k = sub.add_parser("kb", help="import KB items (ned-kbn-*) from archive.org in bulk")
    ksub = k.add_subparsers(dest="kb_command", required=True)

    def common(sp, workspace=True):
        if workspace:
            sp.add_argument("workspace", help="working folder: raw/, items/, tf/, status.json")
            sp.add_argument("identifiers", nargs="*", help="archive.org identifiers (default: search)")
            sp.add_argument("--from-list", help="text file with one identifier per line")
        sp.add_argument("--query", default="identifier:ned-kbn*",
                        help="archive.org search query used when no identifiers are given")
        sp.add_argument("--limit", type=int, help="process at most this many items")
        sp.add_argument("--base-url", default="https://archive.org", help=argparse.SUPPRESS)

    kl = ksub.add_parser("list", help="list the identifiers matching a query")
    common(kl, workspace=False)
    kl.add_argument("--out", help="write the identifiers to this file")
    kl.set_defaults(func=cmd_kb_list)

    kf = ksub.add_parser("fetch", help="download the raw files only")
    common(kf)
    kf.set_defaults(func=cmd_kb_fetch, skip_download=False)

    kr = ksub.add_parser("run", help="download, import and export a Text-Fabric dataset (resumable)")
    common(kr)
    kr.add_argument("--skip-download", action="store_true", help="use the files already in WORKSPACE/raw")
    kr.add_argument("--delete-raw", action="store_true", help="delete the big raw files of an item once imported")
    kr.add_argument("--force", action="store_true", help="redo items that are marked done")
    kr.add_argument("--overwrite", action="store_true", help="redo pages that exist (discards corrections)")
    kr.add_argument("--workers", type=int, default=1, help="processes for decoding pages (JP2 decoding is slow)")
    kr.add_argument("--page-image", choices=["jpg", "png"], default="jpg", help="format of stored page images")
    kr.add_argument("--crop-format", choices=["png", "jpg"], default="png", help="format of word images")
    kr.add_argument("--fallback", choices=["tesseract"], help="OCR the images when an item has no ABBYY file")
    kr.add_argument("--fallback-lang", default="nld", help="Tesseract model for --fallback")
    kr.add_argument("--allow-mismatch", action="store_true", help="tolerate different ABBYY and image page counts")
    kr.add_argument("--limit-pages", type=int, help="only the first N pages of every item (to try things out)")
    kr.add_argument("--no-tf", action="store_true", help="stop after the import")
    kr.add_argument("--name", help="name of the dataset (default: page2fabric corpus)")
    kr.add_argument("--include", default="body,head,margin")
    kr.add_argument("--nasal", default="n", choices=["n", "m"])
    kr.add_argument("--ampersand", default="en")
    kr.add_argument("--uv", action="store_true")
    kr.add_argument("--force-tf", action="store_true", help="write the dataset even if Text-Fabric reports errors")
    kr.set_defaults(func=cmd_kb_run)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (RuntimeError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
