# kb2tf
[![Project Status: WIP – Initial development is in progress, but there has not yet been a stable, usable release suitable for the public.](https://www.repostatus.org/badges/latest/wip.svg)](https://www.repostatus.org/#wip)

Note: this is an experimental project (work in progress, so details may change any moment!).

[Documentation site](https://tonyjurg.github.io/kb2tf/) · [API reference](https://tonyjurg.github.io/kb2tf/api/) · [GitHub repository](https://github.com/tonyjurg/kb2tf)

The name combines **KB** for Koninklijke Bibliotheek, **2** for “to”, and **TF** for Text-Fabric:
this package converts KB XML-TEI editions into Text-Fabric datasets. The longer term idea is that it can be integrated in a larger pipe line to batch process larger amounts of documents that are digitized by the Koninklijke Bibliotheek. How this should be turned into a Text-Fabric dataset is not yet clear; this can either be one dataset per book or a dataset containing a larger set of books that are related and could be regarde a kind of logical library.

The code can convert XML-TEI editions of Koninklijke Bibliotheek books in Dutch (1500–1700) into richly
annotated [Text-Fabric](https://annotation.github.io/text-fabric/) datasets for corpus research
with Text-Fabric or [Context-Fabric](https://context-fabric.ai/).

The TEI edition is the source of truth. The converter preserves diplomatic tokens from running
text and other TEI body streams and adds document metadata, page spans, divisions, paragraphs,
headings, references, speakers, sentences, and subsentences as linked Text-Fabric nodes.

A still under development option is to  historical Dutch part-of-speech tags and lemmas to the same word slots. Some residu data of an earlier attemt to process already OCR-ed data is still in the repository. The long term idea is to cut out fragments of the manuscript to allow for verification the OCR results based upon an image of the source manuscript.

## Install

Once the module is mature, I might add it to Pypi, but for now, it should be installed like:

```bash
python -m venv .venv
python -m pip install -e '.[tf]'
```

This installs the `kb2tf` Python package and the `kb2tf` command-line tool. 

The converter itself uses Python's standard library. The `tf` extra installs Text-Fabric for loading and validating a dataset; the generated `.tf` files can also be read by Context-Fabric.

## Convert one TEI edition

```bash
kb2tf export-xml-tf path/to/book.xml --doc ned-kbn-all-00014312-001 --out tf/ned-kbn-all-00014312-001
```

Pass multiple files or a folder to batch-convert a KB collection. A separate Text-Fabric corpus is written for each book, named from the XML filename:

```bash
kb2tf export-xml-tf path/to/tei-books/ --out tf/books
```

For one input, the default output is `tf/xml`. Each `.tf` file includes a meaningful `@description`, document
provenance, and a single feature or edge layer. `otype.tf`, `oslots.tf`, and `otext.tf` provide the
Text-Fabric graph structure and text navigation. Word slots preserve the source token spelling in
`text`; `norm` is currently identical because the converter does not modernize historical spelling.

### Text-Fabric Factory backend (experimental)

The existing `export-xml-tf` command remains the direct-export implementation. An experimental, separate backend based on *Text-Fabric Factory* is available with the `tff` extra:

```bash
python -m pip install -e '.[tff]'
kb2tf export-tei-tff path/to/book.xml --out tf/tff/book --app
```

This path uses TFF's TEI conversion and can generate a Text-Fabric browser app. Its TEI tokenization
and structure may differ from the direct exporter. Optional parsing/enrichment is planned as a
separate stage after the TFF conversion; the current GaLAHaD options apply only to `export-xml-tf`.

To inspect the intermediate TEI token and structure data separately:

```bash
kb2tf structure-xml path/to/book.xml --doc ned-kbn-all-00014312-001 --out work/logical/book
```

## Historical Dutch POS and lemmas

The exporter is prepared to call the INT GaLAHaD historical-Dutch tagger directly. It creates tokenized TEI from the corrected diplomatic tokens, retaining their sentence context, then passes the temporary
TEI to GaLAHaD. The returned `pos`, `lemma`, and `resp` attributes become sparse word features.

The full `pos` string is preserved, with its category and parenthesized TDN feature bundle also
available as `pos_type` and `pos_features`. Punctuation POS/source tags are stored as
`punct_pos`/`punct_resp` on the associated word slot. Empty model annotations remain missing values.

Install the runner and historical model using [INT's tagger instructions](https://github.com/instituutnederlandsetaal/int-huggingface-tagger)
and [the GaLAHaD model repository](https://github.com/instituutnederlandsetaal/galahad-huggingface-models).
Then configure the runner command and its working directory in `~/.kb2tf.json`:

```json
{
  "historical_dutch_tagger": "python /path/to/int-huggingface-tagger/example-usage-TEI.py /path/to/int-huggingface-tagger/config/galahad/tagger-lemmatizer/ALL.tdn.config {input} {output}",
  "historical_dutch_tagger_cwd": "/path/to/int-huggingface-tagger"
}
```

Or pass it directly to the exporter:

```bash
kb2tf export-xml-tf book.xml --tagger-command 'python /path/to/int-huggingface-tagger/example-usage-TEI.py /path/to/ALL.tdn.config {input} {output}' --tagger-cwd /path/to/int-huggingface-tagger --out tf/book
```

### Requirements and installation

GaLAHaD is a separate upstream project; it is not installed by `pip install kb2tf` and is not bundled in this repository. Its runner is prerelease software. The upstream instructions
specify Python 3.10 or later, Git, Git LFS, and a separate virtual environment. Follow the [INT tagger README](https://github.com/instituutnederlandsetaal/int-huggingface-tagger) for the
current supported platform and dependencies. The example below uses PowerShell on Windows; on
Linux/macOS, use the activation and clone syntax in the upstream instructions.

1. Install Git and [Git LFS](https://git-lfs.com/), then make sure `git lfs install` has been run.
   LFS is required because the model repository stores large model and lexicon files.
2. Clone the INT runner and model repository side-by-side. The model repository must contain
   actual downloaded LFS files, not small LFS pointer text files.
3. Create and activate a Python 3.10+ virtual environment for the runner, then install the runner
   and its pinned requirements as described upstream. Keep this environment separate from the
   `kb2tf` environment.
4. Link or copy the model repository's `models` directory into the runner directory, as required
   by the upstream runner. Check that the paths named in
   `config/galahad/tagger-lemmatizer/ALL.tdn.config` exist relative to the runner. This config
   selects the POS model, ByT5 lemmatizer/tokenizer, and historical lexicon; all of those model
   assets are needed for full POS-plus-lemma output.

For example, using PowerShell (replace the target directory as appropriate):

```powershell
git lfs install
git clone https://github.com/instituutnederlandsetaal/int-huggingface-tagger.git D:\nlp\int-huggingface-tagger
git clone https://github.com/instituutnederlandsetaal/galahad-huggingface-models.git D:\nlp\galahad-huggingface-models
git -C D:\nlp\galahad-huggingface-models lfs pull
py -3.10 -m venv D:\nlp\int-huggingface-tagger\.venv
D:\nlp\int-huggingface-tagger\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e D:\nlp\int-huggingface-tagger
```

The upstream examples expect the models at `int-huggingface-tagger/models`. If that directory
does not exist after cloning, create a directory link to the model clone's `models` folder (run
PowerShell as a user allowed to create directory symlinks):

```powershell
New-Item -ItemType Junction -Path D:\nlp\int-huggingface-tagger\models -Target D:\nlp\galahad-huggingface-models\models
```

Before processing a whole book, run the upstream example on its sample TEI as a smoke check:

```powershell
Set-Location D:\nlp\int-huggingface-tagger
python .\example-usage-TEI.py .\config\galahad\tagger-lemmatizer\ALL.tdn.config .\example-data\example.tei $env:TEMP\galahad-example.tagged.tei
```

The tagged output should contain `pos`, `lemma`, and usually `resp` attributes on `<w>` elements.
This validates the runner and model paths independently from the converter.

Planned: idealy I would like to have the parser running on a different machine (Synology NAS) using a docker container. Once this is operational and functional, it may be described in its own repository.

### Configure and run the converter

The converter invokes the tokenized-TEI runner as a subprocess. It needs the tagger virtual
environment's Python executable, the tagger working directory, and an `ALL.tdn.config` whose
relative asset paths resolve from that working directory. Configure it in
`%USERPROFILE%\.kb2tf.json` (escape backslashes inside JSON string values):

```json
{
  "historical_dutch_tagger": "D:/nlp/int-huggingface-tagger/.venv/Scripts/python.exe D:/nlp/int-huggingface-tagger/example-usage-TEI.py D:/nlp/int-huggingface-tagger/config/galahad/tagger-lemmatizer/ALL.tdn.config {input} {output}",
  "historical_dutch_tagger_cwd": "D:/nlp/int-huggingface-tagger"
}
```

Alternatively, supply the same command using `--tagger-command` and `--tagger-cwd`. The command
must include the literal `{input}` and `{output}` placeholders. The runner must write annotated
TEI to `{output}` and preserve the source `<w xml:id>` values; the converter matches returned
annotations to corrected diplomatic tokens by these IDs. POS and lemma are then written as
`pos.tf`, `lemma.tf`, and related feature files when the model returns values.

```powershell
kb2tf export-xml-tf .\notebooks\coor001disp02_01.xml --doc coor001disp02_01 --out .\tf\xml
Get-ChildItem .\tf\xml\pos.tf, .\tf\xml\lemma.tf
```
The tagger uses the corrected diplomatic spelling as input; it does not modernize the source text.
GaLAHaD may return no lemma for some tokens. Its `resp` attribute identifies whether an annotation
came from a historical lexicon or a model fallback. The full TDN tag can encode grammatical
features such as tense, number, and position, but the documentation does not promise a distinct
gender feature for every token. No Latin/Dutch language label or gender value is independently
inferred by this converter. Automatic annotations should be reviewed, especially for ambiguous
forms and Latin passages.

### Docker service

GaLAHaD can run as a separate HTTP service on Windows Docker Desktop or a Synology NAS. 
This lets kb2tf use the tagger over your local network without installing the model stack locally. See the [GaLAHaD Docker service repository](https://github.com/tonyjurg/GaLAHaD-docker) (under development, not public yet) for setup, firewall, and client configuration instructions.

## Load the dataset

The dataset cab be loaded in text-fabric or contex-fabric.

This is for text-fabric:

```python
from tf.fabric import Fabric

api = Fabric(locations="tf/ned-kbn-all-00014312-001").loadAll()
F, L, T = api.F, api.L, api.T
words = F.otype.s("word")
print(T.text(words[:10]))
if hasattr(F, "pos") and hasattr(F, "lemma"):
    print(F.pos.v(words[0]), F.lemma.v(words[0]))
```

The generated TF directory is also the interchange format for Context-Fabric, which uses the 
Text-Fabric graph model and requires the standard `otype`, `oslots`, and `otext` features.

## Scope warning

This package focuses on KB XML-TEI editions. It does not download books, perform OCR, or process page images. 
TEI structures that are not recognized as named node types are preserved as features attached to word nodes  possible; book-specific TEI variants may need additional mappings or even changes in the code.

Licence: MIT.
