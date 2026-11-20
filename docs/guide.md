---
title: Getting started
description: Install kb2tf and export a TEI edition as a Text-Fabric corpus.
permalink: /guide/
---

# Getting started

kb2tf converts a TEI XML transcription into a Text-Fabric dataset. The TEI supplies the text and encoded structure; optional GaLAHaD configuration adds POS and lemma annotations.

## Install

Use Python 3.11 or later. Install the converter and Text-Fabric reader support:

```bash
python -m venv .venv
python -m pip install -e '.[tf]'
```

## Export one book

```bash
kb2tf export-xml-tf path/to/book.xml --out tf/book
```

The output folder contains Text-Fabric `.tf` feature files, including the word slots, structural nodes, references, and graph relations. The default output for one XML file is `tf/xml`.

## Export a collection

```bash
kb2tf export-xml-tf path/to/tei-books/ --out tf/books
```

The command finds XML files below the supplied folder and writes one corpus per source file. Source filename stems must be unique within the input collection.

## Inspect intermediate structures

```bash
kb2tf structure-xml path/to/book.xml --out work/logical/book
```

This writes token, logical-structure, and inferred-syntax JSON separately. It does not create or alter page images.

## Load a corpus

```python
from tf.fabric import Fabric

api = Fabric(locations="tf/book").loadAll()
F, L, T = api.F, api.L, api.T
words = F.otype.s("word")
print(T.text(words[:10]))
```

For the optional historical-Dutch tagger setup, see the [GaLAHaD Docker service repository](https://github.com/tonyjurg/GaLAHaD-docker). For feature and node details, see the [Text-Fabric model]({{ '/tf-model/' | relative_url }}).
