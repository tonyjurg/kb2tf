---
title: Architecture
description: Parsing and export architecture for kb2tf.
permalink: /architecture/
---

# Architecture

kb2tf is a local Python converter. Its main input is a DBNL/KB TEI XML edition; its output is a Text-Fabric graph that can be loaded by Text-Fabric or Context-Fabric.

## Processing flow

1. **Parse TEI** — `logical.build_logical_data()` reads body text, tokenizes it in source order, and records logical and inferred syntactic spans for the legacy exporter. The experimental TFF backend delegates TEI walking and base TF generation to Text-Fabric Factory.
2. **Annotate optionally** — `pos.annotate_logical_data()` calls a configured GaLAHaD runner or HTTP service. With no tagger configured, export proceeds without POS and lemma features.
3. **Build the graph** — `export_xml_tf.export_xml_tf()` maps tokens to slots, creates document and span nodes, and preserves TEI relationships and source metadata.
4. **Write TF files** — node types and spans are written to `otype.tf` and `oslots.tf`; features and edges each receive their own file; `otext.tf` defines display formats and sections.

## Independent views

The converter is intended to keeps three kinds of organization distinguishable:

- **Physical/edition layout:** TEI page milestones (`pb`) and their labels. They describe the TEI edition and do not imply that a scan is available.
- **Logical layout:** divisions, paragraphs, headings, figures, citations, speakers, rendition spans, and semantic `interp` annotations.
- **Syntactic layout:** inferred sentences and comma-delimited subsentences over running text.

`logical_parent` follows source nesting; `logical_next` follows sibling order; `heading_target` connects a heading to the paragraph it introduces; and `annotation_anchor` connects text-free TEI annotations to a nearby word slot. Citation classification is heuristic and should be treated as a discovery aid.

## Modules

| Module | Responsibility |
|---|---|
| `kb2tf.cli` | Argument parser and the `structure-xml` / `export-xml-tf` commands. |
| `kb2tf.logical` | TEI traversal, tokenization, logical nodes, references, and inferred sentences/subsentences. |
| `kb2tf.pos` | Optional GaLAHaD runner/service integration and annotation parsing. |
| `kb2tf.export_xml_tf` | Text-Fabric node numbering, features, relations, and `.tf` serialization. |
| `kb2tf.tff_backend` | Experimental Text-Fabric Factory conversion using a temporary repository-shaped workspace; the existing exporter remains available as a separate backend. |

See the [API reference]({{ '/api/' | relative_url }}) for function signatures and generated module documentation.
