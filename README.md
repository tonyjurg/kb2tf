# page2fabric

Page images → OCR → one image per word → human review → [Text-Fabric](https://annotation.github.io/text-fabric/) dataset.
Built for early modern Dutch print (1500–1700), but nothing in the data model is Dutch-specific.

```
                        ┌─ archive.org  ned-kbn-*  (ABBYY OCR + JP2 page images) ── page2fabric kb run
 page scans ────────────┤
                        └─ your own scans ── deskew ── OCR (Tesseract / Kraken) ── page2fabric ocr
                                    │
              word boxes → layout (columns, margin notes, page number, catchword, scan banner)
                                    │
                         word crops (one image per word) + page records (JSON, source of truth)
                                    │
                review UI (Streamlit): fix text, merge/split words, relabel lines
                                    │
        ┌───────────────────────────┴──────────────────────┐
  Text-Fabric dataset (one document node per book)    line image + .gt.txt pairs (fine-tuning)
```

## What is tested, and what is not

| Part | Status |
|---|---|
| Preprocessing, word crops, page model, editing logic, normalisation | unit-tested |
| Layout organiser (columns, margin notes and references, page number, signature, catchword, scan banner, noise, page tilt) | unit-tested on synthetic lines; **tuned on one real page** (scan 0124 of `ned-kbn-all-00014312-001`, using Tesseract output). Expect to adjust on other books. |
| Paper-area detection (`paper_bbox`) | worked on that one page; **not tried on other scans** |
| Tesseract backend, `ocr` / `status` / `check` / `export-gt` | tested end to end on a synthetic page (Tesseract 5.3, `nld`) |
| ABBYY reader, archive.org client (search, resumable md5-checked download), importer, batch runner, multi-book export walk | tested end to end against a **mock archive.org on localhost** with synthetic ABBYY and JP2 files, incl. resume, reruns, two workers, a book without ABBYY |
| **The real archive.org and real KB files** | **not run** (no network when this was built). Unverified: the exact ABBYY schema details of those files, the layout inside `*_jp2.zip`, and the search wildcard `identifier:ned-kbn*`. |
| **Text-Fabric export against the real `text-fabric` package** | **not run** (cannot be installed where this was built). It calls the real `tf.convert.walker.CV`, written against its documentation. The walk is tested against a checker that applies the documented validation rules of `CV.walk` (metadata only for features that occur, integer features, section features on every section node, text-format features). `tests/test_kb.py::test_real_text_fabric_dataset` runs the real thing as soon as text-fabric is installed (CI does this). |
| **Kraken backend** | not run (helpers tested, model calls not) |
| **Streamlit review UI** | logic tested against a fake Streamlit; never rendered in a browser |

Run `pytest` first on your machine. It will show whether Text-Fabric and your Pillow (JPEG 2000) behave.

## Install

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[tesseract,review,tf,notebook,dev]"      # add ,kraken for Kraken
pytest
```

Tesseract itself is a separate install (`brew install tesseract`, `apt install tesseract-ocr tesseract-ocr-nld`).
Pillow needs OpenJPEG for the library scans (the standard wheels include it).

## Bulk import of the Koninklijke Bibliotheek collection

```bash
# see what is there (archive.org search; identifier:ned-kbn* by default)
page2fabric kb list --limit 20

# download, import and build the Text-Fabric dataset: resumable, one folder for everything
page2fabric kb run work --limit 5 --workers 4 --delete-raw
page2fabric kb run work                       # everything matching ned-kbn*  (a lot of disk and time!)
page2fabric kb run work ned-kbn-all-00014312-001      # chosen items
page2fabric kb run work --from-list ids.txt           # a list, one identifier per line
page2fabric kb run work --skip-download               # use files already in work/raw/<id>/
```

What it does per item:

1. downloads `metadata.json`, `<id>_abbyy.gz` (OCR with word boxes) and `<id>_jp2.zip` (page images)
   into `work/raw/<id>/`, resumable, size and md5 checked against the item's metadata;
2. pairs ABBYY pages and images in page order (a different count is an error, `--allow-mismatch` to override);
3. decodes each page straight from the zip, scales the ABBYY boxes to the image, and organises the lines:
   columns in reading order, running head, **printed page number (`folio`)**, signature, catchword, marginal notes
   and references (also when merged into a text line), the scan-credit banner (`scanmeta`) and fragments of the
   neighbouring page (`noise`); page tilt is estimated from the lines and corrected for the analysis only;
4. cuts one image per word, writes the page record, and a grayscale JPEG of the page (`--page-image png` for PNG);
5. after all items: one Text-Fabric dataset in `work/tf/`, **one `document` node per book**.

Resumable: `work/status.json` records every item; a rerun only does what is left. A failing item (no ABBYY file,
page count mismatch, download error) is recorded and the batch carries on. Items without ABBYY can be OCRed with
Tesseract instead: `--fallback tesseract`.

Practical notes:

- An item is roughly 125 MB of JP2 plus 5 MB of ABBYY. `--delete-raw` removes them once imported (the page
  images and crops stay). JP2 decoding is the slow part; `--workers N` runs pages in parallel.
- Be kind to archive.org: start with `--limit`, do not run many instances at once.
- Page ids are the scan numbers (`p0124`); the printed page number is the `folio` feature on the page node.
  `pageno` is the sequence in the document.
- Coordinates (`x0 y0 x1 y1`) are in the pixel space of the **original scan**; nothing is deskewed.
- The ABBYY text of blackletter is probably poor. It is a first pass: correct it in the review UI
  (`page2fabric review work/items/<id>`), or re-recognise with a Kraken model and import that.

Using the dataset:

```python
from tf.fabric import Fabric
api = Fabric(locations="work/tf").loadAll()
F, L, T = api.F, api.L, api.T
print(F.otype.all, T.text(range(1, 12)))

from page2fabric.display import show_line          # word images next to their transcription
show_line(api, F.otype.s("line")[0], "work/items")  # img paths are relative to work/items
```

## Single book or own scans

```bash
page2fabric ocr projects/demo scans/*.png --doc demo --title "Demo book"      # Tesseract
page2fabric ocr projects/demo scans/*.png --engine kraken --model MODEL        # Kraken
page2fabric review projects/demo
page2fabric status projects/demo
page2fabric check projects/demo                  # catchword vs first word of the next page
page2fabric export-tf projects/demo              # -> projects/demo/tf/
page2fabric export-tf projects/a projects/b --out corpus/tf --rel-to projects   # several books
page2fabric export-gt projects/demo              # line image + .gt.txt pairs of reviewed lines
```

### Historical Dutch POS and lemma tagging

The optional `analyze-pos` command stores word-level `pos` and `lemma` annotations in
the page records based on each word's current corrected diplomatic `text`; it never analyzes the
immutable OCR snapshot or normalized `norm`. Rerun it after editing transcriptions. The next
`export-tf` writes them as Text-Fabric word features. It is intended
for Dutch texts from 1500–1700 and uses the INT GaLAHaD historical-Dutch tagger (TDN POS tags,
GiGaNT-style lemmas). Model output is automatic and should be reviewed.

Install the runner and model following [INT's tagger instructions](https://github.com/instituutnederlandsetaal/int-huggingface-tagger)
and [the GaLAHaD model repository](https://github.com/instituutnederlandsetaal/galahad-huggingface-models).
The tagger accepts one token per line and returns TSV (`token`, `pos`, `lemma`). Configure an
adapter command with `{input}` and `{output}` placeholders in
`~/.page2fabric.json`, or pass it directly:

```json
{"historical_dutch_tagger": "python my_galahad_adapter.py {input} {output}"}
```

```bash
page2fabric analyze-pos projects/demo
page2fabric export-tf projects/demo --force
```

The adapter is explicit because GaLAHaD's models require a separate runner, model download, and
tokenized input; page2fabric does not silently download model weights. The INT historical Dutch
models and TDN tagset are described in the [GaLAHaD documentation](https://ivdnt.org/english/documenting-the-dutch-language/historical-dutch/).

For a book that also has a TEI XML transcription, keep the image/OCR project and TEI work files
separate, then combine their linked word slots at Text-Fabric export:

```bash
page2fabric structure-xml notebooks/coor001disp02_01.xml --doc ned-kbn-all-00014312-001
page2fabric align-xml work/items/ned-kbn-all-00014312-001 work/logical/ned-kbn-all-00014312-001/ned-kbn-all-00014312-001.tokens.json --out work/alignment/ned-kbn-all-00014312-001.json
page2fabric export-tf work/items/ned-kbn-all-00014312-001 --out tf/kb --rel-to work/items \
  --logical-dir work/logical/ned-kbn-all-00014312-001 --alignment work/alignment/ned-kbn-all-00014312-001.json --force
```

The physical page/line/word hierarchy, TEI logical hierarchy and sentence/subsentence layer remain
separate views over shared word slots. The `wid` and `img` word features retain the link to the
physical word record and crop. The alignment file records which TEI tokens could be linked to which
physical word ids for running text; the report separates this stream from excluded cover text,
headings, and notes. Inspect its coverage before exporting logical nodes. For an existing physical TF
export, `align-tf` can build the same alignment from `text.tf` and `img.tf`; `merge-tf` adds the
logical and syntactic layers without rerunning image processing. The merger stops below 50% alignment
coverage unless `--allow-low-coverage` is explicitly supplied.

To create a standalone Text-Fabric dataset from the TEI alone, without scan or OCR data:

```bash
page2fabric export-xml-tf notebooks/coor001disp02_01.xml --doc ned-kbn-all-00014312-001 --out tf/xml
```

This export uses running paragraph text as word slots. Headings stay on heading nodes, and margin
or footnote citations become reference features on the nearest running-text word. The TEI title
block is stored as document metadata. Each TF file records the repository URL, converter name and
version, source format, and source filename.

Try it without a scan: `python examples/make_sample_page.py sample.png --skew 1.5`.
For blackletter add Tesseract's `frk` and `lat` data and use `--tesseract-lang nld+frk`; for Kraken use a
recognition model trained on early modern print (see the Kraken model repository and HTR-United) and plan on
fine-tuning with 50–100 corrected pages.

## The review UI

Per line: the line image and an editable transcription. Spaces typed or removed merge and split words (their
boxes are recomputed and flagged `approx`). Set region type, script (gothic/roman/italic) and language per line,
split a line after word *N*, delete noise, tick *Reviewed*. Words with abbreviation marks get an optional hand-set
normalised form. Original OCR is never overwritten; it lives in the `ocr` feature. Re-running an import never
overwrites corrected pages (`--overwrite` does).

## Conventions you should decide on

- **`text` is diplomatic** (ſ, ligatures, macrons kept). **`norm`** is generated by `normalize.py`; it expands a
  macron/tilde with `n` by default (`--nasal m`), which is wrong for some words, so every such word is flagged
  `abbr=1` and can be overridden by hand.
- **Words split over a line or page break** stay *two slots* (`hyph=start`/`end`; the first part's `text` keeps its
  hyphen, `norm` loses it; both carry the full word in `joined`). Joining runs across pages **within one book**,
  never across books. ABBYY's soft hyphen (U+00AC) is read as `-`.
- **Page furniture** is excluded from the slots by default (`--include body,head,margin`): foliation, catchword,
  signature, scanmeta and noise stay in the page records and can be added with `--include`.
- The u/v/i/j normalisation (`--uv`) is a heuristic and off by default.

## Layout of the repo

```
src/page2fabric/   schema, preprocess, ocr/ (tesseract, kraken, abbyy), furniture (layout), pipeline, edit,
                   normalize, crops, export_tf, gt, validate, display, review_app, archive, kb, cli
tests/             pytest suite; archive_mock.py is a fake archive.org on localhost
docs/tf-model.md   node types and features of the dataset
examples/          synthetic page generator
```

A project folder holds `pages/*.json` (source of truth), page images, `crops/`, and exports. Keep workspaces out
of the repo (`projects/` is in `.gitignore`; add your workspace folder) or in a separate data repo.

## Limits

Layout assumes text blocks with roughly vertical columns; illustrations, tables, music and decorated initials are
not handled specially. Small-type passages stay `body` (no size feature yet). Tesseract's `nld` model is trained on
modern type and does poorly on blackletter.

Licence: MIT.
