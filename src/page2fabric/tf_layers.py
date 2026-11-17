"""Merge independent logical/syntactic spans into a physical Text-Fabric export."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .export_tf import DEFAULT_INCLUDE
from .schema import Project
from .alignment import _tf_feature_values


@dataclass
class _Node:
    node_type: str
    slots: List[int]
    features: Dict[str, object] = field(default_factory=dict)
    parent_key: str = ""
    layer: str = "logical"
    key: str = ""


def _slot_map(project: Project, include: Sequence[str]) -> Dict[str, int]:
    """Map physical Word.id values to the same sequential slots used by build_walk."""
    result = {}
    slot = 0
    for page_id in project.pages:
        page = project.load_page(page_id)
        page_has_words = False
        for region in page.regions:
            if region.type not in include:
                continue
            for line in region.lines:
                for word in line.words:
                    if not word.text.strip():
                        continue
                    slot += 1
                    page_has_words = True
                    result[word.id] = slot
        # build_plan omits empty pages, which have no slots and therefore need no offset.
        if not page_has_words:
            continue
    return result


def _slots_for_span(start: int, end: int, tokens: Dict[int, str], token_to_words: dict,
                    word_slots: Dict[str, int]) -> List[int]:
    slots = set()
    for seq in range(start, end + 1):
        token_id = tokens.get(seq)
        if not token_id:
            continue
        for word_id in token_to_words.get(token_id, []):
            slot = word_slots.get(word_id)
            if slot is not None:
                slots.add(slot)
    return sorted(slots)


def _parse_otype(path: Path):
    lines = path.read_text(encoding="utf-8").splitlines()
    split = lines.index("")
    max_node = max_slot = 0
    existing_types = set()
    for line in lines[split + 1:]:
        parts = line.split()
        if len(parts) < 2:
            continue
        span = parts[0]
        start, end = (map(int, span.split("-", 1)) if "-" in span else (int(span), int(span)))
        max_node = max(max_node, end)
        existing_types.add(parts[1])
        if parts[1] == "word":
            max_slot = end
    name = next((x.split("=", 1)[1] for x in lines[:split] if x.startswith("@name=")), "")
    version = next((x.split("=", 1)[1] for x in lines[:split] if x.startswith("@version=")), "0.1")
    writer = next((x.split("=", 1)[1] for x in lines[:split]
                   if x.startswith("@writtenBy=") and "Text-Fabric" not in x), "page2fabric")
    return max_node, max_slot, existing_types, name, version, writer


def _feature_file(path: Path, kind: str, name: str, description: str, value_type: str,
                  writer: str, records: Iterable[Tuple[int, object]]):
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"@{kind}\n@name={name}\n@description={description}\n"
                 f"@valueType={value_type}\n@version=0.1\n@writtenBy={writer}\n\n")
        for node, value in records:
            fh.write(f"{node}\t{value}\n")


def _slot_map_from_tf(out_dir: Path) -> Dict[str, int]:
    """Use wid.tf, or derive stable word ids from the crop paths in img.tf."""
    wid_file = out_dir / "wid.tf"
    if wid_file.is_file():
        values = _tf_feature_values(wid_file)
    else:
        images = _tf_feature_values(out_dir / "img.tf")
        values = {slot: image.replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0]
                  for slot, image in images.items()}
        max_node, max_slot, _types, name, _version, writer = _parse_otype(out_dir / "otype.tf")
        _feature_file(wid_file, "node", name,
                      "stable word id from the physical page record; used to link logical and syntactic layers back to the image crop",
                      "str", writer, sorted(values.items()))
    return {wid: slot for slot, wid in values.items() if wid}


def merge_tf_layers(out_dir, project, logical_dir, alignment_file,
                    include: Sequence[str] = DEFAULT_INCLUDE, min_coverage: float = 0.5,
                    allow_low_coverage: bool = False) -> dict:
    """Add TEI logical nodes and punctuation-based syntactic nodes over physical slots."""
    if project is not None and not isinstance(project, Project):
        project = Project.load(project)
    logical_dir, out = Path(logical_dir), Path(out_dir)
    alignment = json.loads(Path(alignment_file).read_text(encoding="utf-8"))
    stem = alignment.get("doc", "")
    if not stem:
        raise ValueError("alignment file has no document id")
    tokens_data = json.loads((logical_dir / f"{stem}.tokens.json").read_text(encoding="utf-8"))
    logical_data = json.loads((logical_dir / f"{stem}.logical.json").read_text(encoding="utf-8"))
    syntax_data = json.loads((logical_dir / f"{stem}.syntactic.json").read_text(encoding="utf-8"))
    if project is not None and alignment.get("doc") != project.doc:
        raise ValueError(f"alignment is for {alignment.get('doc')}, not {project.doc}")
    coverage = alignment.get("stats", {}).get("coverage", 0.0)
    if coverage < min_coverage and not allow_low_coverage:
        raise ValueError(f"TEI alignment coverage is only {coverage:.1%}; need at least "
                         f"{min_coverage:.0%} to avoid incomplete or misleading spans. "
                         "The TF files were not changed; inspect the alignment or explicitly "
                         "allow a low-coverage merge.")
    word_slots = _slot_map(project, include) if project is not None else _slot_map_from_tf(out)
    token_ids = {token["seq"]: token["id"] for token in tokens_data["tokens"]}
    token_to_words = alignment.get("token_to_word_ids", {})

    nodes: List[_Node] = []
    key_to_index: Dict[str, int] = {}
    logical_key_to_index: Dict[str, int] = {}
    for record in logical_data["logical_nodes"]:
        slots = _slots_for_span(record["start_token"], record["end_token"], token_ids,
                                token_to_words, word_slots)
        if not slots:
            continue
        feature = {"logical_id": record["id"], "logical_type": record["type"]}
        for key in ("tei_type", "tei_n", "rend", "reference_category", "reference_place",
                    "reference_marker", "reference_author", "speaker_name"):
            if record.get(key):
                feature[key] = record[key]
        if record.get("text"):
            feature["logical_text"] = " ".join(record["text"].split())
            if record["type"] == "reference":
                feature["reference_text"] = feature["logical_text"]
        idx = len(nodes)
        key_to_index[record["id"]] = idx
        logical_key_to_index[record["id"]] = idx
        nodes.append(_Node(record["type"], slots, feature, record.get("parent", ""),
                           "logical", record["id"]))

    for record in syntax_data["syntactic_nodes"]:
        slots = _slots_for_span(record["start_token"], record["end_token"], token_ids,
                                token_to_words, word_slots)
        if not slots:
            continue
        suffix = record["id"].rsplit("-", 1)[-1]
        feature = {"syntactic_id": record["id"], "syntactic_type": record["type"]}
        if suffix.isdigit():
            feature["syntactic_no"] = int(suffix)
        if record.get("paragraph_id"):
            feature["logical_paragraph"] = record["paragraph_id"]
        idx = len(nodes)
        key_to_index[record["id"]] = idx
        nodes.append(_Node(record["type"], slots, feature, record.get("parent", ""),
                           "syntactic", record["id"]))

    otype, oslots = out / "otype.tf", out / "oslots.tf"
    if not otype.is_file() or not oslots.is_file():
        raise RuntimeError(f"not a Text-Fabric export: {out}")
    max_node, max_slot, existing_types, name, version, writer = _parse_otype(otype)
    duplicate = sorted({n.node_type for n in nodes} & existing_types)
    if duplicate:
        raise RuntimeError(f"TF output already has these layer node types: {', '.join(duplicate)}")

    new_ids: Dict[int, int] = {}
    by_type: Dict[str, List[Tuple[int, _Node]]] = {}
    next_node = max_node + 1
    # Text-Fabric requires each node type to occupy a contiguous id range.
    # Parent links are explicit edges, so ids need not follow hierarchy order.
    for index, node in sorted(enumerate(nodes), key=lambda x: (x[1].node_type, x[0])):
        new_ids[index] = next_node
        by_type.setdefault(node.node_type, []).append((next_node, node))
        next_node += 1
    # Add node-type descriptions in the otype metadata header.
    content = otype.read_text(encoding="utf-8")
    split_at = content.find("\n\n")
    type_descriptions = {
        "reference": "TEI source citation span linked to physical word slots",
        "speaker": "speaker label span linked to physical word slots",
        "sentence": "sentence span inferred from TEI punctuation and linked to physical words",
        "subsentence": "comma-delimited subsentence linked to physical word slots",
    }
    metadata = "".join(f"@{kind}={description}\n" for kind, description in type_descriptions.items()
                       if kind in by_type)
    otype.write_text(content[:split_at] + metadata + content[split_at:], encoding="utf-8", newline="\n")
    with otype.open("a", encoding="utf-8", newline="\n") as fh:
        if otype.stat().st_size and not otype.read_bytes().endswith(b"\n"):
            fh.write("\n")
        for node_type, entries in by_type.items():
            first, last = entries[0][0], entries[-1][0]
            fh.write(f"{first}-{last}\t{node_type}\n" if first != last else f"{first}\t{node_type}\n")
    content = oslots.read_text(encoding="utf-8")
    split_at = content.find("\n\n")
    oslots.write_text(content[:split_at] +
                      "@description=slot membership: physical word slots covered by each logical or syntactic node\n" +
                      content[split_at:], encoding="utf-8", newline="\n")
    with oslots.open("a", encoding="utf-8", newline="\n") as fh:
        if oslots.stat().st_size and not oslots.read_bytes().endswith(b"\n"):
            fh.write("\n")
        all_nodes = ((node_id, node) for entries in by_type.values() for node_id, node in entries)
        for node_id, node in sorted(all_nodes, key=lambda x: x[0]):
            ranges = []
            first = last = node.slots[0]
            for slot in node.slots[1:]:
                if slot == last + 1:
                    last = slot
                else:
                    ranges.append(str(first) if first == last else f"{first}-{last}")
                    first = last = slot
            ranges.append(str(first) if first == last else f"{first}-{last}")
            fh.write(f"{node_id}\t{' '.join(ranges)}\n")

    feature_values: Dict[str, List[Tuple[int, object]]] = {}
    logical_edges, syntactic_edges = [], []
    int_features = {"syntactic_no"}
    for index, node in enumerate(nodes):
        node_id = new_ids[index]
        for feature, value in node.features.items():
            feature_values.setdefault(feature, []).append((node_id, value))
        parent_index = (logical_key_to_index.get(node.parent_key) if node.layer == "logical"
                        else key_to_index.get(node.parent_key))
        if parent_index is not None:
            edge = (node_id, new_ids[parent_index])
            (logical_edges if node.layer == "logical" else syntactic_edges).append(edge)

    descriptions = {
        "logical_id": "stable id from the TEI logical layer",
        "logical_type": "TEI structural node type",
        "logical_text": "display text for this logical node, when present in the XML",
        "tei_type": "TEI division type",
        "tei_n": "TEI division label",
        "reference_category": "reference class: biblical, church father, reformer/contemporary, or other source",
        "reference_place": "reference location in TEI, such as margin, foot, or inline",
        "reference_marker": "TEI note marker",
        "reference_author": "source author when explicitly identifiable in the citation text",
        "speaker_name": "speaker identified from an explicit name marker in the TEI",
        "syntactic_id": "stable id from the TEI-derived syntactic layer",
        "syntactic_type": "sentence or comma-delimited subsentence",
        "syntactic_no": "sequential number in the syntactic layer",
        "logical_paragraph": "logical paragraph containing this syntactic span",
    }
    for feature, records in feature_values.items():
        value_type = "int" if feature in int_features else "str"
        _feature_file(out / f"{feature}.tf", "node", name,
                      descriptions.get(feature, feature), value_type, writer, records)

    _feature_file(out / "logical_parent.tf", "edge", name,
                  "parent node in the TEI logical hierarchy", "int", writer, logical_edges)
    _feature_file(out / "syntactic_parent.tf", "edge", name,
                  "parent sentence of a syntactic span", "int", writer, syntactic_edges)
    counts = {kind: len(items) for kind, items in by_type.items()}
    return {"nodes": counts, "aligned_tokens": alignment.get("stats", {}).get("matched_tei_tokens", 0),
            "alignment_coverage": alignment.get("stats", {}).get("coverage", 0.0),
            "slots": max_slot}
