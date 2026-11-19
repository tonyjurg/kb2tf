---
title: API Reference
description: Command-line and Python API reference for kb2tf.
permalink: /api/
---

# API reference

This reference documents the converter’s public entry points. The detailed module reference is generated from the Python source during the GitHub Pages build: [Browse generated API docs]({{ '/api/reference/' | relative_url }}).

## Command-line interface

### `kb2tf export-xml-tf XML... [--out DIR] [--doc ID]`

Convert one or more TEI XML files, or recursively discover XML files in input directories. A single input writes to `tf/xml` by default. Multiple inputs write separate corpora below `tf/books`. `--doc` sets a document ID and is allowed only for one source file.

Optional GaLAHaD settings:

- `--tagger-command`: command template with literal `{input}` and `{output}` placeholders.
- `--tagger-cwd`: working directory for the local runner.
- `--tagger-url`: base URL for the GaLAHaD service, which accepts `POST /tag`.

Tagger settings may instead be stored in `~/.kb2tf.json`. The tagger is optional.

### `kb2tf structure-xml XML [--out DIR] [--doc ID]`

Write intermediate token, logical-structure, and syntactic-span JSON files. By default they go to `work/logical/<document-id>`.

## Python API

### `kb2tf.export_xml_tf.export_xml_tf(xml_path, out_dir, doc_id="", tagger_command=None, tagger_cwd=None, tagger_url=None)`

Export a TEI file directly to Text-Fabric. Returns a statistics dictionary with document ID, word and node counts, node-type counts, annotation counts, and output directory. Raises `ValueError` if the body has no text tokens and `RuntimeError` when an enabled tagger fails.

### `kb2tf.logical.build_logical_data(xml_path, doc_id="document")`

Parse TEI body text into a dictionary containing `tokens`, `logical_nodes`, and `syntactic_nodes`. Nodes and tokens retain source order and span positions. This function writes no files.

### `kb2tf.logical.write_logical_data(xml_path, out_dir, doc_id="document")`

Write the token, logical, and syntactic portions of `build_logical_data()` as three UTF-8 JSON files. Returns counts and output paths.

### `kb2tf.pos.annotate_logical_data(data, command=None, cwd=None, url=None)`

Return token annotations produced by a configured GaLAHaD runner or service. If neither a command nor URL is configured, returns an empty mapping. Runner output must preserve the generated word IDs.

### `kb2tf.cli.build_parser()` and `kb2tf.cli.main(argv=None)`

Build the `argparse` command parser or run it with an optional argument list. `main()` returns an exit status and reports expected configuration or input errors to stderr.

## Version

The generated module reference reads its release number from the installed package and is rebuilt from the checked-in source with Sphinx autodoc.
