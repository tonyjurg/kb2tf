# Text-Fabric model

Slot type: **word**. Node types, outermost first: `document` > `page` > `region` > `line` > `word`.
One `document` per book; a whole library is one dataset.

Sections (for `T.sectionFromNode`, `T.nodeFromSection`): `(doc, pageno, lineno)`. `doc` is unique
(the archive.org identifier for imported items), `pageno` and `lineno` restart per document / page.

Text formats: `text-orig-full` = `{text}{after}` (diplomatic), `text-norm-full` = `{norm}{after}` (normalised).

| Feature | On | Type | Meaning |
|---|---|---|---|
| `doc`, `title`, `author`, `date`, `publisher`, `source` | document | str | id and catalogue data (from archive.org metadata for imported items) |
| `pageno`, `pageid`, `folio`, `image`, `width`, `height` | page | int/str | sequence number, page id (scan number for imported items), **printed page number** (may be empty), page image path, pixel size |
| `regiontype` | region | str | body, head, margin (foliation, catchword, signature only with `--include`; scanmeta and noise are never exported by default) |
| `lineno`, `script`, `lang`, `reviewed`, `ocr`, `x0 y0 x1 y1` | line | mixed | position on the page, typeface, language, review flag, original OCR text, box |
| `text` | word | str | diplomatic transcription |
| `after` | word | str | what follows (space; empty after a line-end hyphen) |
| `norm` | word | str | normalised form (hand override wins) |
| `joined` | word | str | full normalised word, on both parts of a split word |
| `hyph` | word | str | `start` / `end` of a word split over a line or page break (within one document) |
| `ocr` | word | str | original OCR output, never edited |
| `corrected` | word | int | 1 if text differs from OCR or was typed by hand |
| `abbr` | word | int | 1 if the word contains an abbreviation mark |
| `conf` | word | int | OCR confidence 0-100 |
| `script`, `lang` | word | str | copied from the line |
| `x0 y0 x1 y1` | word | int | box in pixels of the page image (the original scan for imported items) |
| `img` | word | str | crop path relative to the project folder (or to `--rel-to`; `work/items` for `kb run`) |
| `approx` | word | int | 1 if the box was computed by splitting/merging, not measured |

Features with no value are simply not written (TF treats missing as absent).
Images stay on disk; `page2fabric.display.show_line` renders them next to the text in a notebook.

Region types in the page records: body, head, foliation, margin, catchword, signature, scanmeta (credit
banner of the scanning project, text outside the paper), noise (specks and fragments of the neighbouring page).
