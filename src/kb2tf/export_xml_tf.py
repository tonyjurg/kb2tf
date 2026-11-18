"""Create a Text-Fabric dataset from a TEI XML edition."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple

from . import __version__
from .logical import _tag, build_logical_data
from .pos import annotate_logical_data


_DESCRIPTIONS = {
    "doc": "document identifier supplied by the user or derived from the XML filename",
    "title": "main title from the TEI header",
    "author": "author from the TEI header",
    "tei_edition": "edition statement from the TEI header",
    "tei_source_id": "source identifier from the TEI header, or document ID if absent",
    "tei_format": "format identifier from the TEI header, when present",
    "editorial_corrections": "text of corr elements in the TEI header",
    "editorial_correction_count": "count of corr elements in the TEI header",
    "titleblock_text": "text of the TEI cf title-block element",
    "xml_word_id": "kb2tf-generated token ID (w- followed by its sequence number)",
    "word_no": "one-based word-slot index across all TEI body text streams",
    "text": "diplomatic token text from any TEI body text stream",
    "pos": "TDN part-of-speech tag assigned by the INT GaLAHaD historical Dutch model",
    "pos_type": "TDN POS category parsed from the full GaLAHaD tag",
    "pos_features": "parenthesized feature bundle retained from the detailed TDN POS tag",
    "lemma": "historical Dutch lemma assigned by the INT GaLAHaD model",
    "resp": "GaLAHaD source of the annotation, such as a lexicon or model",
    "punct_pos": "GaLAHaD POS tag for trailing punctuation attached to this token",
    "punct_resp": "GaLAHaD source for trailing punctuation attached to this token",
    "after": "space appended after each token for display; empty after the last token",
    "norm": "same as diplomatic token text; no spelling normalization is applied",
    "text_stream": "TEI body stream label: running_text, heading, note, titleblock, or paratext",
    "running_text": "1 if this token is in running text; otherwise 0",
    "paragraph_id": "identifier of the TEI paragraph containing this word slot",
    "logical_path": "slash-separated IDs of logical TEI ancestors containing this word slot",
    "speaker_name": "speaker name recognized in emphasized TEI text",
    "reference_id": "kb2tf-generated ID of the associated reference node",
    "reference_text": "reference or citation wording associated with this word slot",
    "reference_category": "rule-based category inferred from citation text: biblical, church_father, reformer_or_contemporary, other_source, or multiple",
    "reference_author": "author name inferred from citation wording, when recognized",
    "reference_place": "TEI note placement: inline, margin, or foot",
    "reference_marker": "value of TEI note @n, when present",
    "margin_reference_text": "citation content from a TEI margin note",
    "foot_reference_text": "citation content from a TEI footnote",
    "tei_page_no": "one-based index of the contiguous TEI page-label group",
    "page_label": "label from the current TEI pb marker, when present",
    "page_ed": "edition or milestone label from the current TEI pb marker",
    "logical_id": "kb2tf-generated identifier of a logical TEI node",
    "logical_type": "logical TEI node type",
    "logical_text": "text of a logical TEI node; nested notes are excluded from paragraphs and divisions",
    "tei_type": "value of div @type on a TEI division node",
    "tei_n": "value of div @n on a TEI division node",
    "tei_tag": "original TEI element name represented by this node",
    "xml_id": "xml:id retained from the original TEI element, when present",
    "tei_attributes": "all source attributes on the represented TEI element as key=value pairs",
    "rend": "value of TEI @rend on the encoded element",
    "heading_text": "full text of the TEI heading linked to its target paragraph",
    "speaker_id": "identifier of the speaker node",
    "speaker_name_node": "recognized speaker name stored on the speaker node",
    "reference_category_node": "citation category stored on the reference node",
    "reference_text_node": "full citation text stored on the reference node",
    "reference_author_node": "citation author stored on the reference node",
    "reference_place_node": "note placement stored on the reference node",
    "syntactic_id": "kb2tf-generated ID for an inferred sentence or subsentence",
    "syntactic_type": "sentence or comma-delimited subsentence",
    "syntactic_no": "sequence number within the sentence or subsentence type",
    "syntactic_text": "text of the inferred sentence or subsentence span",
    "logical_paragraph": "ID of the TEI paragraph containing the syntactic span",
    "pointer_target": "target URI or identifier from a TEI xptr @to attribute",
    "interpretation_type": "TEI interp @type semantic category",
    "interpretation_value": "TEI interp @value semantic identifier",
    "anchor_token": "one-based token sequence used to anchor a text-free TEI annotation",
}

_NODE_DESCRIPTIONS = {
    "word": "token slot from any TEI body text stream",
    "document": "book-level node spanning all exported TEI body text slots",
    "tei_page": "contiguous body-text slots grouped by their TEI page label",
    "chapter": "TEI division classified as a chapter",
    "section": "TEI division classified as a section",
    "paragraph": "TEI p element span in the body",
    "heading": "TEI head element linked to a following paragraph",
    "reference": "inline citation or reference span encoded in the TEI",
    "speaker": "speaker name recognized in emphasized TEI text",
    "sentence": "running-text sentence inferred from terminal punctuation",
    "subsentence": "comma-delimited span inferred within a running-text sentence",
    "markup": "TEI highlighted span preserving rendition and original attributes",
    "figure": "TEI figure span, including its encoded text such as a displayed quotation",
    "media_pointer": "TEI xptr node preserving a linked media target",
    "interpretation": "anchored TEI interp semantic classification",
}


def _flat(value) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


_REPOSITORY = "https://github.com/tonyjurg/kb2tf"
_DATA_SOURCE_URL = "https://www.dbnl.org/tekst/coor001disp02_01/"


def _common_metadata(dataset_name: str, metadata: dict, source_file: str) -> str:
    """Shared, TEI-derived provenance copied to every generated TF file."""
    fields = {
        "name": dataset_name,
        "version": "0.2.0",
        "author": metadata.get("author", ""),
        "title": metadata.get("title", dataset_name),
        "converters": "Tony Jurg",
        "converter": "kb2tf",
        "converterVersion": __version__,
        "converterSourceLocation": f"{_REPOSITORY}/tree/main/src/kb2tf",
        "repository": _REPOSITORY,
        "dataSource": metadata.get("tei_source_description", "DBNL TEI edition"),
        "dataSourceFormat": metadata.get("tei_format", "TEI.2 XML"),
        "dataSourceLocation": _DATA_SOURCE_URL,
        "dataSourceEncoding": metadata.get("tei_encoding_project", ""),
        "dataSourceLanguage": metadata.get("tei_language", ""),
        "dataSourcePublicationDate": metadata.get("tei_transcription_date", ""),
        "xmlDoctype": metadata.get("tei_doctype", ""),
        "xmlPublicId": metadata.get("tei_public_id", ""),
        "xmlSystemId": metadata.get("tei_system_id", ""),
        "sourceFormat": "TEI.2 XML",
        "sourceFile": source_file,
        "xmlSourceDate": metadata.get("xml_source_date", ""),
        "xmlVersion": metadata.get("tei_format", ""),
        "xmlSourceIdentifier": metadata.get("tei_source_id", ""),
        "xmlSourceCopy": metadata.get("tei_source_copy", ""),
        "xmlEditionStatement": metadata.get("tei_edition", ""),
        "xmlEditorialNotes": metadata.get("editorial_corrections", ""),
        "xmlEditorialNoteCount": metadata.get("editorial_correction_count", ""),
        "editors": metadata.get("tei_editorial_responsibility", ""),
        "institute": metadata.get("tei_institute", ""),
        "writtenBy": f"kb2tf {__version__} (Text-Fabric format)",
        "dateWritten": metadata.get("date_written", ""),
    }
    return "".join(f"@{key}={value}\n" for key, value in fields.items() if value != "")


def _feature_file(path: Path, kind: str, dataset_name: str, metadata: dict, source_file: str,
                  description: str, value_type: str, records: Iterable[Tuple[int, object]]):
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(f"@{kind}\n{_common_metadata(dataset_name, metadata, source_file)}"
                     f"@description={description}\n@valueType={value_type}\n\n")
        for node, value in records:
            text = _flat(value)
            if text:
                stream.write(f"{node}\t{text}\n")


def _tf_ranges(slots: Sequence[int]) -> str:
    if not slots:
        return ""
    ranges = []
    first = last = slots[0]
    for slot in slots[1:]:
        if slot == last + 1:
            last = slot
        else:
            ranges.append(str(first) if first == last else f"{first}-{last}")
            first = last = slot
    ranges.append(str(first) if first == last else f"{first}-{last}")
    return " ".join(ranges)


def _header_features(root: ET.Element, doc_id: str, xml_path: Path, date_written: str) -> dict:
    header = next((element for element in root.iter() if _tag(element) == "teiHeader"), None)
    if header is None:
        return {"doc": doc_id, "title": xml_path.stem, "tei_source_id": doc_id,
                "date_written": date_written}

    def first_text(tag: str, parent_tag: str = "teiHeader", attr=None):
        parent = next((e for e in header.iter() if _tag(e) == parent_tag), header)
        for element in parent.iter():
            if _tag(element) == tag and (attr is None or all(element.get(k) == v for k, v in attr.items())):
                value = _flat("".join(element.itertext()))
                if value:
                    return value
        return ""

    corrections = [_flat("".join(e.itertext())) for e in header.iter() if _tag(e) == "corr"]
    corrections = [value for value in corrections if value]
    source_paragraphs = [_flat("".join(e.itertext())) for e in header.iter() if _tag(e) == "sourceDesc"]
    changes = []
    for change in (e for e in header.iter() if _tag(e) == "change"):
        date = next((_flat("".join(c.itertext())) for c in change if _tag(c) == "date"), "")
        item = next((_flat("".join(c.itertext())) for c in change if _tag(c) == "item"), "")
        if date or item:
            changes.append(f"{date}: {item}".strip(": "))
    editorial_responsibility = []
    for name in (e for e in header.iter() if _tag(e) == "name"):
        value = _flat("".join(name.itertext()))
        if value and value not in editorial_responsibility:
            editorial_responsibility.append(value)
    xml_head = xml_path.read_text(encoding="utf-8", errors="replace")[:4096]
    doctype_match = re.search(r"<!DOCTYPE\s+([^>]+)>", xml_head, re.IGNORECASE)
    doctype = _flat(doctype_match.group(1)) if doctype_match else ""
    public_match = re.search(r'PUBLIC\s+[\"\']([^\"\']*)[\"\']\s+[\"\']([^\"\']*)[\"\']', doctype, re.IGNORECASE)
    return {key: value for key, value in {
        "doc": doc_id,
        "title": first_text("title", "titleStmt", {"type": "main"}) or xml_path.stem,
        "author": first_text("author", "titleStmt"),
        "tei_edition": first_text("edition", "editionStmt"),
        "tei_source_id": first_text("idno", "fileDesc", {"type": "titelcode"}) or doc_id,
        "tei_format": first_text("idno", "fileDesc", {"type": "format"}),
        "editorial_corrections": " | ".join(corrections),
        "editorial_correction_count": len(corrections),
        "tei_source_description": " ; ".join(source_paragraphs),
        "tei_source_copy": first_text("idno", "sourceDesc", {"type": "usedcopy"}),
        "xml_source_date": " | ".join(changes),
        "tei_editorial_responsibility": ", ".join(editorial_responsibility),
        "tei_publisher": first_text("publisher", "publicationStmt"),
        "tei_institute": "Digitale Bibliotheek voor de Nederlandse Letteren (DBNL)",
        "tei_transcription_date": first_text("availability", "publicationStmt"),
        "tei_language": first_text("language"),
        "tei_encoding_project": " | ".join(_flat("".join(e.itertext())) for e in header.iter()
                                               if _tag(e) == "projectDesc"),
        "tei_doctype": doctype,
        "tei_public_id": public_match.group(1) if public_match else "",
        "tei_system_id": public_match.group(2) if public_match else "",
        "date_written": date_written,
    }.items() if value != "" and value is not None}


def export_xml_tf(xml_path, out_dir, doc_id: str = "", tagger_command=None, tagger_cwd=None,
                  tagger_url=None) -> dict:
    """Write a TF corpus from TEI body text and TEI-derived structure only.

    All TEI body text streams supply token slots. Structural and citation nodes
    preserve their context while ``text_stream`` distinguishes running text,
    headings, notes, title text, and other paratext.
    """
    xml_path, out = Path(xml_path), Path(out_dir)
    doc_id = doc_id or re.sub(r"[^A-Za-z0-9_-]+", "_", xml_path.stem).strip("_") or "document"
    source_file = xml_path.name
    data = build_logical_data(xml_path, doc_id)
    annotations = annotate_logical_data(data, tagger_command, tagger_cwd, tagger_url)
    root = ET.parse(xml_path).getroot()
    tokens = data["tokens"]
    if not tokens:
        raise ValueError("TEI body contains no text tokens")

    slot_by_seq = {token["seq"]: slot for slot, token in enumerate(tokens, start=1)}
    token_by_seq = {token["seq"]: token for token in tokens}
    slot_count = len(tokens)
    running_text_count = sum(bool(token.get("running_text")) for token in tokens)
    from datetime import datetime, timezone
    date_written = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    metadata = _header_features(root, doc_id, xml_path, date_written)
    titleblock_text = next((node.get("text", "") for node in data["logical_nodes"]
                            if node["type"] == "titleblock"), "")
    if titleblock_text:
        metadata["titleblock_text"] = titleblock_text

    nodes: List[dict] = []
    key_to_index: Dict[str, int] = {}

    def add_node(key: str, node_type: str, slots: Sequence[int], features: dict,
                 parent_key: str = "", layer: str = "logical", target_key: str = ""):
        slots = sorted(set(slots))
        if not slots:
            return None
        record = {"key": key, "type": re.sub(r"[^A-Za-z0-9_]+", "_", node_type),
                  "slots": slots, "features": dict(features), "parent": parent_key,
                  "layer": layer, "target": target_key}
        index = len(nodes)
        nodes.append(record)
        key_to_index[key] = index
        return index

    add_node("document", "document", range(1, slot_count + 1), metadata)

    # Page breaks are TEI pagination markers, not physical scan pages.
    page_groups = []
    group = []
    group_label = None
    group_ed = None
    for token in tokens:
        label = token.get("page_label", "")
        if group and label != group_label:
            page_groups.append((group_label, group_ed, group))
            group = []
        group_label = label
        group_ed = token.get("page_ed", "")
        group.append(token)
    if group:
        page_groups.append((group_label, group_ed, group))
    for page_no, (label, edition, page_tokens) in enumerate(page_groups, start=1):
        slots = [slot_by_seq[token["seq"]] for token in page_tokens]
        add_node(f"tei-page-{page_no:04d}", "tei_page", slots,
                 {"tei_page_no": page_no, "page_label": label, "page_ed": edition})

    logical_records = data["logical_nodes"]
    paragraph_records = [record for record in logical_records if record["type"] == "paragraph"]
    paragraph_slots = {}
    for record in paragraph_records:
        paragraph_slots[record["id"]] = [slot_by_seq[seq] for seq in range(
            record["start_token"], record["end_token"] + 1) if seq in slot_by_seq]

    # Attach each printed heading to the paragraph it introduces. Its wording is
    # stored on the heading node, while its single slot anchors navigation in text.
    heading_targets = {}
    for heading in (record for record in logical_records if record["type"] == "heading"):
        following = [para for para in paragraph_records
                     if para.get("parent", "") == heading.get("parent", "")
                     and para["start_token"] > heading["end_token"]
                     and paragraph_slots.get(para["id"])]
        if not following:
            following = [para for para in paragraph_records
                         if para["start_token"] > heading["end_token"]
                         and paragraph_slots.get(para["id"])]
        if following:
            target = min(following, key=lambda para: para["start_token"])
            heading_targets[heading["id"]] = target

    # Annotation notes are indexed as features on the closest running word.
    word_features: Dict[int, dict] = defaultdict(dict)
    annotation_count = 0

    def append_feature(slot: int, feature: str, value: object):
        if not value:
            return
        old = word_features[slot].get(feature, "")
        value = _flat(value)
        word_features[slot][feature] = f"{old} | {value}" if old else value

    logical_by_id = {record["id"]: record for record in logical_records}

    def nearest_slot(seq: int, parent_id: str = "") -> int:
        parent = logical_by_id.get(parent_id)
        bounds = (parent["start_token"], parent["end_token"]) if parent else (1, len(tokens))
        candidates = [candidate for candidate in slot_by_seq
                      if bounds[0] <= candidate <= bounds[1]]
        if seq in slot_by_seq and seq in candidates:
            return slot_by_seq[seq]
        previous = [candidate for candidate in candidates if candidate < seq]
        following = [candidate for candidate in candidates if candidate >= seq]
        if previous:
            return slot_by_seq[max(previous)]
        if following:
            return slot_by_seq[min(following)]
        if parent:
            # Fall back to the nearest running word in the document only when the
            # annotation's own TEI container has no running-text slots.
            return nearest_slot(seq)
        return 0

    for record in logical_records:
        if record["type"] != "reference" or record.get("reference_place") not in {"margin", "foot"}:
            continue
        anchor_seq = record.get("anchor_token", record["start_token"])
        slot = nearest_slot(anchor_seq, record.get("parent", ""))
        if not slot:
            continue
        annotation_count += 1
        append_feature(slot, "reference_text", record.get("text", ""))
        append_feature(slot, "reference_category", record.get("reference_category", ""))
        append_feature(slot, "reference_author", record.get("reference_author", ""))
        append_feature(slot, "reference_place", record.get("reference_place", ""))
        append_feature(slot, "reference_marker", record.get("reference_marker", ""))
        append_feature(slot, "reference_id", record.get("id", ""))
        feature_name = "margin_reference_text" if record.get("reference_place") == "margin" else "foot_reference_text"
        append_feature(slot, feature_name, record.get("text", ""))

    for record in logical_records:
        kind = record["type"]
        if kind in {"titleblock"}:
            continue
        if kind == "reference" and record.get("reference_place") in {"margin", "foot"}:
            continue
        if kind == "heading":
            target = heading_targets.get(record["id"])
            slots = paragraph_slots.get(target["id"], [])[:1] if target else []
        else:
            slots = [slot_by_seq[seq] for seq in range(
                record["start_token"], record["end_token"] + 1) if seq in slot_by_seq]
        if not slots and record.get("anchor_token"):
            anchor = record["anchor_token"]
            if anchor not in slot_by_seq:
                anchor = min(slot_by_seq, key=lambda seq: abs(seq - anchor))
            slots = [slot_by_seq[anchor]]
        if not slots:
            continue
        features = {"logical_id": record["id"], "logical_type": kind}
        for feature in ("tei_tag", "xml_id", "tei_attributes", "tei_type", "tei_n", "rend",
                        "pointer_target", "interpretation_type", "interpretation_value", "anchor_token", "reference_category",
                        "reference_place", "reference_marker", "reference_author", "speaker_name"):
            if record.get(feature):
                features[feature] = record[feature]
        text = _flat(record.get("text", ""))
        if kind == "heading":
            features["heading_text"] = text
        elif text:
            features["logical_text"] = text
        target_key = ""
        if kind == "heading" and record["id"] in heading_targets:
            target_key = heading_targets[record["id"]]["id"]
        add_node(record["id"], kind, slots, features, record.get("parent", ""), "logical", target_key)

    # Inline references and speaker markup also appear as word features for direct
    # slot queries, while their dedicated logical nodes retain span and hierarchy.
    for record in logical_records:
        kind = record["type"]
        if kind == "speaker":
            feature = "speaker_name"
            value = record.get("speaker_name", "")
        elif kind == "reference" and record.get("reference_place") == "inline":
            feature = "reference_text"
            value = record.get("text", "")
        else:
            continue
        for seq in range(record["start_token"], record["end_token"] + 1):
            slot = slot_by_seq.get(seq)
            if not slot:
                continue
            append_feature(slot, feature, value)
            if kind == "reference":
                for name in ("reference_category", "reference_author", "reference_place", "reference_marker", "reference_id"):
                    append_feature(slot, name, record.get(name, ""))

    syntactic_records = data["syntactic_nodes"]
    for record in syntactic_records:
        slots = [slot_by_seq[seq] for seq in range(
            record["start_token"], record["end_token"] + 1) if seq in slot_by_seq]
        if not slots:
            continue
        text = " ".join(token_by_seq[seq]["text"] for seq in range(
            record["start_token"], record["end_token"] + 1)
                        if seq in token_by_seq and seq in slot_by_seq)
        features = {"syntactic_id": record["id"], "syntactic_type": record["type"],
                    "syntactic_no": int(record["id"].rsplit("-", 1)[-1]),
                    "syntactic_text": text}
        if record.get("paragraph_id"):
            features["logical_paragraph"] = record["paragraph_id"]
        add_node(record["id"], record["type"], slots, features,
                 record.get("parent", ""), "syntactic")

    # Text-Fabric requires each node type to occupy one contiguous id range.
    next_node = slot_count + 1
    node_ids = {}
    by_type: Dict[str, List[Tuple[int, dict]]] = defaultdict(list)
    for index, record in sorted(enumerate(nodes), key=lambda item: (item[1]["type"], item[0])):
        node_id = next_node
        next_node += 1
        node_ids[index] = node_id
        by_type[record["type"]].append((node_id, record))

    out.mkdir(parents=True, exist_ok=True)
    dataset_name = _flat(metadata.get("title", doc_id)) or doc_id
    header = (f"@node\n{_common_metadata(dataset_name, metadata, source_file)}"
              "@description=type of each node in the Text-Fabric dataset\n@valueType=str\n\n")
    with (out / "otype.tf").open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(header)
        stream.write(f"1-{slot_count}\tword\n")
        for node_type, entries in by_type.items():
            first, last = entries[0][0], entries[-1][0]
            description = _NODE_DESCRIPTIONS.get(node_type, f"{node_type} node in the TEI-derived dataset")
            stream.write(f"@{node_type}={description}\n")
            stream.write(f"{first}-{last}\t{node_type}\n" if first != last else f"{first}\t{node_type}\n")

    with (out / "oslots.tf").open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(f"@edge\n{_common_metadata(dataset_name, metadata, source_file)}"
                     "@description=slot membership: word slots covered by each non-slot node\n@valueType=str\n\n")
        records = sorted(((node_id, record) for entries in by_type.values()
                          for node_id, record in entries), key=lambda item: item[0])
        for node_id, record in records:
            stream.write(f"{node_id}\t{_tf_ranges(record['slots'])}\n")

    feature_records: Dict[str, List[Tuple[int, object]]] = defaultdict(list)
    int_features = {"word_no", "running_text", "tei_page_no", "syntactic_no", "editorial_correction_count", "anchor_token"}
    for slot, token in enumerate(tokens, start=1):
        feature_records["xml_word_id"].append((slot, token["id"]))
        feature_records["word_no"].append((slot, slot))
        feature_records["text"].append((slot, token["text"]))
        annotation = annotations.get(token["seq"], {})
        if annotation.get("pos"):
            feature_records["pos"].append((slot, annotation["pos"]))
        if annotation.get("lemma"):
            feature_records["lemma"].append((slot, annotation["lemma"]))
        for feature in ("pos_type", "pos_features", "resp", "punct_pos", "punct_resp"):
            if annotation.get(feature):
                feature_records[feature].append((slot, annotation[feature]))
        feature_records["norm"].append((slot, token["text"]))
        feature_records["after"].append((slot, " " if slot < slot_count else ""))
        feature_records["text_stream"].append((slot, token.get("text_stream", "paratext")))
        feature_records["running_text"].append((slot, int(bool(token.get("running_text")))))
        feature_records["paragraph_id"].append((slot, token.get("paragraph_id", "")))
        feature_records["logical_path"].append((slot, "/".join(token.get("logical_path", []))))
        feature_records["page_label"].append((slot, token.get("page_label", "")))
        if token.get("speaker"):
            feature_records["speaker_name"].append((slot, token["speaker"]))
        for feature, value in word_features.get(slot, {}).items():
            feature_records[feature].append((slot, value))

    for node_type, entries in by_type.items():
        for node_id, record in entries:
            for feature, value in record["features"].items():
                feature_records[feature].append((node_id, value))
            if record["type"] == "speaker":
                feature_records["speaker_id"].append((node_id, record["features"].get("logical_id", record["key"])))
                feature_records["speaker_name_node"].append((node_id, record["features"].get("speaker_name", "")))
            if record["type"] == "reference" and record["layer"] == "logical":
                feature_records["reference_text_node"].append((node_id, record["features"].get("logical_text", "")))
                feature_records["reference_category_node"].append((node_id, record["features"].get("reference_category", "")))
                feature_records["reference_author_node"].append((node_id, record["features"].get("reference_author", "")))
                feature_records["reference_place_node"].append((node_id, record["features"].get("reference_place", "")))

    for feature, records in feature_records.items():
        _feature_file(out / f"{feature}.tf", "node", dataset_name, metadata, source_file,
                      _DESCRIPTIONS.get(feature, feature),
                      "int" if feature in int_features else "str", records)

    logical_edges, syntactic_edges, heading_edges = [], [], []
    for index, record in enumerate(nodes):
        node_id = node_ids[index]
        parent_index = key_to_index.get(record["parent"])
        if parent_index is not None:
            edge = (node_id, node_ids[parent_index])
            (logical_edges if record["layer"] == "logical" else syntactic_edges).append(edge)
        target_index = key_to_index.get(record.get("target", ""))
        if target_index is not None:
            heading_edges.append((node_id, node_ids[target_index]))

    siblings = defaultdict(list)
    for index, record in enumerate(nodes):
        if record["layer"] == "logical" and record["parent"]:
            siblings[record["parent"]].append((record["slots"][0], index))
    logical_next_edges = []
    for sibling_group in siblings.values():
        ordered = [index for _, index in sorted(sibling_group)]
        logical_next_edges.extend((node_ids[left], node_ids[right])
                                  for left, right in zip(ordered, ordered[1:]))
    annotation_anchor_edges = []
    for index, record in enumerate(nodes):
        anchor_seq = record["features"].get("anchor_token")
        if anchor_seq and record["slots"] and record["type"] in {"interpretation", "media_pointer"}:
            annotation_anchor_edges.append((node_ids[index], record["slots"][0]))

    for name, description, edges in (
        ("logical_parent", "edge from a logical node to its parent logical node", logical_edges),
        ("syntactic_parent", "edge from each subsentence to its sentence", syntactic_edges),
        ("heading_target", "paragraph introduced by a TEI heading", heading_edges),
        ("logical_next", "next logical sibling in TEI document order", logical_next_edges),
        ("annotation_anchor", "text-free TEI interpretation or media pointer linked to its anchor word", annotation_anchor_edges),
    ):
        _feature_file(out / f"{name}.tf", "edge", dataset_name, metadata, source_file,
                      description, "int", edges)

    section_types = "document,chapter,section"
    (out / "otext.tf").write_text(
        "@config\n@fmt:text-orig-full={text}{after}\n@fmt:text-norm-full={norm}{after}\n"
        f"{_common_metadata(dataset_name, metadata, source_file)}@description=Text-Fabric text formats and section navigation\n"
        f"@sectionFeatures=doc,logical_id\n"
        f"@sectionTypes={section_types}\n",
        encoding="utf-8", newline="\n")

    type_counts = {node_type: len(entries) for node_type, entries in by_type.items()}
    return {"doc": doc_id, "words": slot_count, "tokens": slot_count,
            "running_text_tokens": running_text_count,
            "logical_nodes": sum(count for kind, count in type_counts.items()
                                 if kind not in {"document", "tei_page", "sentence", "subsentence"}),
            "syntactic_nodes": type_counts.get("sentence", 0) + type_counts.get("subsentence", 0),
            "tei_pages": type_counts.get("tei_page", 0), "margin_and_foot_notes_as_features": annotation_count,
            "node_types": type_counts,
            "annotated_words": sum(bool(value.get("pos") or value.get("lemma")) for value in annotations.values()),
            "annotated_punctuation": sum(bool(value.get("punct_pos")) for value in annotations.values()),
            "out": str(out)}
