"""Run the INT GaLAHaD historical Dutch tagger on tokenized TEI sentences."""
from __future__ import annotations

import json
import re
import shlex
import subprocess
import tempfile
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from .xml_security import MAX_XML_BYTES, parse_xml_bytes, parse_xml_file

_XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
_TEI_NS = "http://www.tei-c.org/ns/1.0"
_TRAILING_PUNCT = re.compile(r"([,;:!?\.]+)$")


def _tagger_settings(command=None, cwd=None, url=None):
    settings = {}
    try:
        settings = json.loads(Path.home().joinpath(".kb2tf.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    configured = command or settings.get("historical_dutch_tagger")
    configured_cwd = cwd or settings.get("historical_dutch_tagger_cwd")
    configured_url = url or settings.get("historical_dutch_tagger_url")
    return (shlex.split(configured) if configured else None,
            Path(configured_cwd).expanduser() if configured_cwd else None,
            configured_url.rstrip("/") if configured_url else None)


def _input_tei(sentences):
    root = ET.Element(f"{{{_TEI_NS}}}TEI")
    ET.SubElement(root, f"{{{_TEI_NS}}}teiHeader")
    body = ET.SubElement(ET.SubElement(root, f"{{{_TEI_NS}}}text"), f"{{{_TEI_NS}}}body")
    for sentence_no, sentence in enumerate(sentences, start=1):
        p = ET.SubElement(body, f"{{{_TEI_NS}}}p")
        s = ET.SubElement(p, f"{{{_TEI_NS}}}s", {_XML_ID: f"s{sentence_no}"})
        for token in sentence:
            form = token["text"]
            match = _TRAILING_PUNCT.search(form)
            word = form[:match.start()] if match else form
            punctuation = match.group(1) if match else ""
            w = ET.SubElement(s, f"{{{_TEI_NS}}}w", {_XML_ID: f"w{token['seq']}"})
            w.text = word or form
            if punctuation:
                pc = ET.SubElement(s, f"{{{_TEI_NS}}}pc", {_XML_ID: f"p{token['seq']}"})
                pc.text = punctuation
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _run_tagger(command, cwd, sentences, url=None):
    """Run GaLAHaD's tokenized-TEI entry point; return source token id -> annotation."""
    with tempfile.TemporaryDirectory(prefix="kb2tf-pos-") as tmp:
        source, target = Path(tmp) / "input.tei.xml", Path(tmp) / "output.tei.xml"
        source.write_bytes(_input_tei(sentences))
        if url:
            request = urllib.request.Request(
                f"{url}/tag", data=source.read_bytes(),
                headers={"Content-Type": "application/tei+xml"}, method="POST")
            try:
                with urllib.request.urlopen(request, timeout=1800) as response:
                    response_data = response.read(MAX_XML_BYTES + 1)
                annotated = parse_xml_bytes(response_data, "GaLAHaD service response")
            except (urllib.error.URLError, TimeoutError) as exc:
                raise RuntimeError(f"GaLAHaD service request failed: {exc}") from exc
        else:
            argv = [part.replace("{input}", str(source)).replace("{output}", str(target)) for part in command]
            try:
                result = subprocess.run(argv, cwd=cwd, capture_output=True, text=True,
                                        check=False, timeout=1800)
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError("historical Dutch tagger exceeded the 30-minute time limit") from exc
            if result.returncode:
                raise RuntimeError(f"historical Dutch tagger failed ({result.returncode}): {result.stderr.strip()}")
            if not target.is_file():
                raise RuntimeError("tagger command must write annotated TEI to its {output} path")
            annotated = parse_xml_file(target)
        values = {}
        seen_words = set()
        for node in annotated.iter():
            node_id = node.get(_XML_ID, "")
            kind = node.tag.rsplit("}", 1)[-1]
            word_match = re.fullmatch(r"w(\d+)", node_id) if kind == "w" else None
            pc_match = re.fullmatch(r"p(\d+)", node_id) if kind == "pc" else None
            if word_match:
                seq = int(word_match.group(1))
                seen_words.add(seq)
                pos = node.get("pos", "")
                annotation = values.setdefault(seq, {})
                if pos:
                    annotation["pos"] = pos  # preserve the complete TDN tag verbatim
                    detail = re.fullmatch(r"([^()]*)\((.*)\)", pos)
                    if detail:
                        annotation["pos_type"] = detail.group(1)
                        annotation["pos_features"] = detail.group(2)
                if node.get("lemma"):
                    annotation["lemma"] = node.get("lemma")
                if node.get("resp"):
                    annotation["resp"] = node.get("resp")
            elif pc_match:
                seq = int(pc_match.group(1))
                annotation = values.setdefault(seq, {})
                if node.get("pos"):
                    annotation["punct_pos"] = node.get("pos")
                if node.get("resp"):
                    annotation["punct_resp"] = node.get("resp")
        expected = {token["seq"] for sentence in sentences for token in sentence}
        if seen_words != expected:
            missing = sorted(expected - seen_words)
            raise RuntimeError(f"tagger output did not preserve all word token IDs ({len(missing)} missing)")
        return values


def annotate_logical_data(data, command=None, cwd=None, url=None):
    """Return TEI token annotations for every body text stream, if configured."""
    command, cwd, url = _tagger_settings(command, cwd, url)
    if command is None and url is None:
        return {}
    tokens = {token["seq"]: token for token in data["tokens"]}
    sentences = []
    covered = set()
    for sentence in data["syntactic_nodes"]:
        if sentence["type"] != "sentence":
            continue
        sentence_tokens = [tokens[seq] for seq in range(sentence["start_token"], sentence["end_token"] + 1)
                           if seq in tokens]
        if sentence_tokens:
            sentences.append(sentence_tokens)
            covered.update(token["seq"] for token in sentence_tokens)

    # Headings, notes, title text, and other non-running streams do not have
    # inferred syntactic sentence nodes. Group each TEI block into punctuation-
    # delimited sentences so GaLAHaD still sees useful local context.
    extras = []
    active_key = None
    active = []

    def flush():
        nonlocal active
        if active:
            extras.append(active)
            active = []

    for token in data["tokens"]:
        if token["seq"] in covered:
            flush()
            active_key = None
            continue
        path = token.get("logical_path", [])
        key = (token.get("text_stream", "paratext"), token.get("note_id"),
               token.get("paragraph_id"), path[-1] if path else "", token.get("page_label", ""))
        if active and key != active_key:
            flush()
        active_key = key
        active.append(token)
        if token["text"].rstrip().endswith((".", "?", "!")):
            flush()
            active_key = None
    flush()
    sentences.extend(extras)
    return _run_tagger(command, cwd, sentences, url=url) if sentences else {}
