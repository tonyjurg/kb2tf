# Text-Fabric model

There are two dataset views. The scan-based export uses physical page/line/word nodes and image
features. The standalone XML export uses only TEI running-text word slots and TEI-derived structure;
it has no scan or OCR nodes. Both use **word** as the slot type.

For the XML-only export, the node types include `document`, `tei_page`, TEI divisions, paragraphs,
headings, inline references, speakers, sentences, and subsentences. A heading has its text on the
heading node and is anchored to the paragraph it introduces. The title block is document metadata.
Margin and footnote text is not tokenized into word slots; its citation text, category, author, and
location are features on the nearest running-text word. The `logical_parent`, `syntactic_parent`, and
`heading_target` edges keep the views navigable.

Sections (for `T.sectionFromNode`, `T.nodeFromSection`): `(doc, pageno, lineno)` in the scan-based
view; `(doc, logical_id)` in the XML-only view. `doc` is unique per book.

Text formats: `text-orig-full` = `{text}{after}` (diplomatic), `text-norm-full` = `{norm}{after}` (normalised).

| Feature | On | Type | Meaning |
|---|---|---|---|
| `doc`, `title`, `author`, `date`, `publisher`, `source` | document | str | id and catalogue data (from archive.org metadata for imported items) |
| `pageno`, `pageid`, `folio`, `image`, `width`, `height` | page | int/str | sequence number, page id (scan number for imported items), **printed page number** (may be empty), page image path, pixel size |
| `regiontype` | region | str | body, head, margin (foliation, catchword, signature only with `--include`; scanmeta and noise are never exported by default) |
| `lineno`, `script`, `lang`, `reviewed`, `ocr`, `x0 y0 x1 y1` | line | mixed | position on the page, typeface, language, review flag, original OCR text, box |
| `wid` | word | str | stable word id from the physical page record; links logical/syntactic nodes back to this word and its crop |
| `pos` | word | str | TDN part-of-speech tag from the optional historical-Dutch analyzer |
| `lemma` | word | str | lemma from the optional historical-Dutch analyzer |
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

XML-only features include `xml_word_id`, `word_no`, `text_stream`, `paragraph_id`, `logical_path`,
`tei_page_no`, and `page_label`. Logical nodes carry `logical_id`, `logical_type`, and `logical_text`;
heading nodes carry `heading_text`. Reference features (`reference_text`, `reference_category`,
`reference_author`, `reference_place`, and `reference_marker`) occur on inline reference words/nodes
and on the anchor words for margin/footnote citations. Speaker nodes and their words carry
`speaker_name`. Scan-only features such as `img`, `x0`-`y1`, `wid`, and `ocr` do not occur in `tf/xml`.

For the XML-only view, `export-xml-tf` writes running paragraph text as word slots and exports all
available TEI divisions, paragraphs, headings, inline references, and speakers. Margin/footnote
citations—including biblical, church-father, reformer, and other-source references—are word features
on their contextual anchor. Sentence and comma-delimited subsentence nodes cover running text. The
separate scan-based workflow uses `structure-xml`, `align-xml`, and `export-tf` to link XML tokens to
physical word slots where source alignment is sufficiently reliable.

Every feature, edge, node-type, slot, and configuration file in the XML-only dataset carries common
provenance metadata: repository URL, converter name and version, source format, and source filename.
Alignment uses distinctive phrase anchors and local sequence matching. For early-modern Dutch,
it keeps the source spellings intact and treats OCR `f` for long-s as a separate matching hint;
it does not modernize historical `u/v`, `i/j`, or `y/ij` forms.

Logical node features include `logical_id`, `logical_type`, `logical_text`, `reference_text`,
`reference_category`, `reference_author`, and `speaker_name`; the `logical_parent` edge preserves
TEI parent/child links. Syntactic nodes carry `syntactic_id`, `syntactic_type`, and `syntactic_no`;
`syntactic_parent` links each subsentence to its sentence. Sentence boundaries follow terminal
periods/question/exclamation marks, and subsentences end at commas.

Features with no value are simply not written (TF treats missing as absent).
Images stay on disk for the scan-based view; `page2fabric.display.show_line` renders them next to the
text in a notebook. The XML-only view contains no image paths.

Region types in the page records: body, head, foliation, margin, catchword, signature, scanmeta (credit
banner of the scanning project, text outside the paper), noise (specks and fragments of the neighbouring page).
