---
title: Text-Fabric model
description: Nodes, features, and relations written by the kb2tf TEI converter.
permalink: /tf-model/
---

# Text-Fabric model

The XML-TEI converter writes a word-slot corpus with a standoff annotation graph. Each feature
has its own `.tf` file and a useful `@description`; `otype.tf`, `oslots.tf`, and `otext.tf` define
node types, span membership, text formats, and section navigation. This standard Text-Fabric
layout is also the interchange format used by Context-Fabric.

Every generated `.tf` file repeats corpus provenance in its header: repository and converter
identity/version, author and title, DBNL source URL and format, source filename, TEI identifier,
edition statement, source-copy shelfmark, XML DTD identifiers, language and encoding notes,
publication/revision dates, editorial responsibility, and the TEI correction notes. Each feature
also has its own `@description` and `@valueType`. Values such as `xmlEditorialNotes` and
`xmlEditionStatement` are copied from the supplied TEI header; they describe the transcription
and its editorial interventions rather than annotations inferred by kb2tf.

The TEI exporter also preserves source structures that are present in this edition: original TEI
tag names, IDs, and attributes on structural nodes; rendition-bearing `markup` spans for `<hi>`;
typed division and paragraph/head nodes; `<figure>` text; anchored `interpretation` nodes from
`<interp>`; and `media_pointer` nodes for `<xptr>`. Page nodes retain both `<pb n>` and `<pb ed>`.
`logical_parent` follows TEI nesting, `logical_next` follows sibling order, and
`annotation_anchor` connects text-free interpretation or media-pointer nodes to a nearby word.
These are source-encoded facts; interpretation of citation authors/categories remains
rule-based and should be treated as a discovery aid.

## Core layers

| Node or feature | Meaning |
|---|---|
| `word` | Token slot from any TEI body text stream. `text_stream` labels the stream; `running_text` is 1 for running prose and 0 otherwise. `text` preserves diplomatic spelling; `norm` currently matches it. |
| `document` | Book-level node spanning all exported TEI body text slots, with available header metadata. |
| `tei_page` | Contiguous slots grouped by the current TEI page label; this represents TEI pagination, not a scan-page node. |
| TEI divisions | Structural spans derived from `div` elements; `tei_type` and `tei_n` preserve source attributes. |
| `paragraph`, `heading` | TEI `<p>` spans and `<head>` nodes. A heading is linked to its following paragraph; its wording is in `heading_text`. |
| `reference` | Inline source citation nodes. Marginal and footnote citations are stored on nearby word slots with available category/author/place/marker metadata. |
| `speaker` | Explicit speaker label recognized in TEI markup. |
| `sentence`, `subsentence` | Running-text sentence spans inferred from terminal punctuation and comma-delimited subspans. |

`logical_parent`, `syntactic_parent`, and `heading_target` preserve relations between structural,
syntactic, and heading nodes. Tokens in headings, notes, title text, and paratext are word slots,
alongside running-text tokens; `text_stream` records which source stream each token came from.
Citation metadata can also be anchored to a nearby running-text token.

## Word features

| Feature | Meaning |
|---|---|
| `text` | Diplomatic token spelling from any TEI body stream, including running text, headings, notes, title-block text, and paratext. |
| `norm` | Current value is the same as `text`; no modernization is applied. |
| `after` | One space after each slot for display, except after the final slot. |
| `xml_word_id` | kb2tf-generated token ID (`w-` followed by its sequence number). |
| `word_no` | One-based slot number across all TEI body streams. |
| `pos` | Optional full TDN POS tag from the INT historical-Dutch model, preserved verbatim. |
| `pos_type`, `pos_features` | Category and parenthesized feature bundle parsed from the full TDN tag; features may include tense, number, or position. |
| `lemma` | Optional lemma from the INT historical-Dutch model. |
| `resp` | GaLAHaD annotation source, such as a historical lexicon or model fallback. |
| `punct_pos`, `punct_resp` | POS and source attribution for punctuation attached to the same word slot. |
| `paragraph_id`, `logical_path`, `text_stream` | TEI context and source stream for the word. |
| `speaker_name` | Speaker name recognized in emphasized TEI text. |
| `reference_*` | Citation text and metadata attached to inline references or anchored notes; author and category values are inferred from citation wording. |

POS, lemma, and source features are not yet stored and will only be written when a configured GaLAHaD runner
returns annotations. The full TDN POS string retains the model's encoded morphological details;
`pos_features` exposes that feature bundle without guessing additional values. The runner receives
corrected diplomatic token forms and returns annotations matched by `xml:id`. See the repository
README's GaLAHaD installation section for Python, model, Git LFS, and configuration requirements.

Every generated feature and edge header has an `@description`. The exporter keeps these
descriptions in sync with the actual feature values and node/edge behavior.
