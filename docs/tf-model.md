# Text-Fabric model

The XML-TEI converter writes a word-slot corpus with a standoff annotation graph. Each feature
has its own `.tf` file and a useful `@description`; `otype.tf`, `oslots.tf`, and `otext.tf` define
node types, span membership, text formats, and section navigation. This standard Text-Fabric
layout is also the interchange format used by Context-Fabric.

## Core layers

| Node or feature | Meaning |
|---|---|
| `word` | Token from a TEI body text stream. `text_stream` distinguishes running text, headings, notes, title text, and paratext; `running_text` marks the main prose stream. `text` preserves its source spelling; `norm` is currently identical. |
| `document` | One TEI book, with title, author, edition, source identifiers, and editorial corrections when present. |
| `tei_page` | Word span between TEI page-break markers; `tei_page_no` is sequential and `page_label` preserves the printed label. |
| TEI divisions | Structural spans derived from `div` elements; `tei_type` and `tei_n` preserve source attributes. |
| `paragraph`, `heading` | TEI paragraph and heading spans. Heading wording is available in `heading_text`. |
| `reference` | Inline, marginal, or footnote source citation and its available category/author/place/marker metadata. |
| `speaker` | Explicit speaker label recognized in TEI markup. |
| `sentence`, `subsentence` | Sentence spans inferred from terminal punctuation and comma-delimited subsentences. |

`logical_parent`, `syntactic_parent`, and `heading_target` preserve relations between structural,
syntactic, and heading nodes. Tokens in headings, notes, title text, and paratext are word slots,
alongside running-text tokens; `text_stream` records which source stream each token came from.
Citation metadata can also be anchored to a nearby running-text token.

## Word features

| Feature | Meaning |
|---|---|
| `text` | Diplomatic token from a TEI body stream, including running text and non-running streams. |
| `norm` | Current value is the same as `text`; no modernization is applied. |
| `after` | Spacing used by Text-Fabric text rendering. |
| `xml_word_id`, `word_no` | Stable source token id and sequential word-slot number across all body streams. |
| `pos` | Optional full TDN POS tag from the INT historical-Dutch model, preserved verbatim. |
| `pos_type`, `pos_features` | Category and parenthesized feature bundle parsed from the full TDN tag; features may include tense, number, or position. |
| `lemma` | Optional lemma from the INT historical-Dutch model. |
| `resp` | GaLAHaD annotation source, such as a historical lexicon or model fallback. |
| `punct_pos`, `punct_resp` | POS and source attribution for punctuation attached to the same word slot. |
| `paragraph_id`, `logical_path`, `text_stream` | TEI context and source stream for the word. |
| `speaker_name` | Speaker label applying to this token, when explicitly marked. |
| `reference_*` | Citation metadata attached to inline or anchored notes. |

POS, lemma, and source features are sparse and only written when a configured GaLAHaD runner
returns annotations. The full TDN POS string retains the model's encoded morphological details;
`pos_features` exposes that feature bundle without guessing additional values. The runner receives
corrected diplomatic token forms and returns annotations matched by `xml:id`. See the repository
README's GaLAHaD installation section for Python, model, Git LFS, and configuration requirements.
