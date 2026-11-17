"""POS and lemma annotation using the INT GaLAHaD historical-Dutch model.

The model and runner are distributed separately by the Instituut voor de
Nederlandse Taal. Users install that runner/model themselves and configure
the command below; this package deliberately does not download code or model
weights at runtime.
"""
from __future__ import annotations

import json
import shlex
import subprocess
import tempfile
from pathlib import Path

from .schema import Project


def _load_command(command):
    if command:
        return shlex.split(command)
    try:
        config = json.loads(Path.home().joinpath(".page2fabric.json").read_text(encoding="utf-8"))
        command = config.get("historical_dutch_tagger")
    except (OSError, ValueError):
        command = None
    if not command:
        raise RuntimeError(
            "historical Dutch tagger is not configured. Install the INT GaLAHaD "
            "Hugging Face tagger and its historical model, then pass --command or "
            "set historical_dutch_tagger in ~/.page2fabric.json. See README.md."
        )
    return shlex.split(command)


def _analyze_sentence(command, words):
    """Run a TSV-in/TSV-out adapter: input is token\tform, output token\tpos\tlemma."""
    with tempfile.TemporaryDirectory(prefix="page2fabric-pos-") as tmp:
        input_path, output_path = Path(tmp) / "input.tsv", Path(tmp) / "output.tsv"
        input_path.write_text("".join(f"{i}\t{w}\n" for i, w in enumerate(words)), encoding="utf-8")
        argv = [part.replace("{input}", str(input_path)).replace("{output}", str(output_path))
                for part in command]
        result = subprocess.run(argv, check=False, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(f"tagger failed ({result.returncode}): {result.stderr.strip()}")
        if not output_path.is_file():
            raise RuntimeError("tagger command must write TSV output to its {output} argument")
        rows = [line.split("\t") for line in output_path.read_text(encoding="utf-8").splitlines() if line]
        if len(rows) != len(words) or any(len(row) < 3 for row in rows):
            raise RuntimeError("tagger TSV must contain one row per input token: token, POS, lemma")
        return [{"pos": row[1], "lemma": row[2]} for row in rows]


def analyze_project(project, command=None, include=("body", "head", "margin")):
    """Annotate the current corrected diplomatic ``Word.text`` with TDN POS and lemma."""
    project = project if isinstance(project, Project) else Project.load(project)
    command = _load_command(command)
    count = 0
    for page_id in project.pages:
        page = project.load_page(page_id)
        changed = False
        for region in page.regions:
            if region.type not in include:
                continue
            for line in region.lines:
                # Word.text is the reviewed diplomatic transcription. Do not use the
                # immutable OCR snapshot (Word.ocr) or normalized form here.
                words = [w for w in line.words if w.text.strip()]
                if not words or not line.lang.lower().startswith(("nl", "nld", "dut")):
                    continue
                annotations = _analyze_sentence(command, [w.text for w in words])
                for word, annotation in zip(words, annotations):
                    word.pos = annotation["pos"]
                    word.lemma = annotation["lemma"]
                    count += 1
                    changed = True
        if changed:
            project.save_page(page)
    return {"words": count, "pages": len(project.pages)}
