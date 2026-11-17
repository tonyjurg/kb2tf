"""Align TEI tokens to physical word crops using anchored local sequence matching.

Long, repetitive books defeat a single ``SequenceMatcher`` pass: its popular-token
heuristic discards common words, and a distant insertion can spoil a large region.
This module anchors on distinctive short phrases, then aligns the text between
anchors locally. A conservative OCR normalization handles long-s read as ``f``.
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

from .logical import TOKEN_RE
from .schema import Project


def _key(text: str) -> str:
    """Normalize spelling and typography shared by TEI and OCR."""
    text = text.casefold().replace("ſ", "s").replace("ꝛ", "r")
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if c.isalnum())


def _align_key(text: str) -> str:
    """Normalize the common blackletter OCR confusion long-s -> ``f``."""
    return _key(text).replace("f", "s")


def _similar(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def _anchor_chain(left: Sequence[str], right: Sequence[str], width: int = 3):
    """Find a monotonic chain of unique exact (after OCR normalization) n-grams."""
    if min(len(left), len(right)) < width:
        return []
    left_grams = [tuple(left[i:i + width]) for i in range(len(left) - width + 1)]
    right_grams = [tuple(right[i:i + width]) for i in range(len(right) - width + 1)]
    left_counts, right_counts = Counter(left_grams), Counter(right_grams)
    right_unique = {gram: i for i, gram in enumerate(right_grams) if right_counts[gram] == 1}
    candidates = [(i, right_unique[gram]) for i, gram in enumerate(left_grams)
                  if left_counts[gram] == 1 and gram in right_unique]
    if not candidates:
        return []

    # Longest increasing subsequence of physical positions, with predecessor links.
    from bisect import bisect_left

    tails: List[int] = []
    tail_candidates: List[int] = []
    previous = [-1] * len(candidates)
    for candidate_index, (_left_pos, right_pos) in enumerate(candidates):
        level = bisect_left(tails, right_pos)
        if level == len(tails):
            tails.append(right_pos)
            tail_candidates.append(candidate_index)
        else:
            tails[level] = right_pos
            tail_candidates[level] = candidate_index
        if level:
            previous[candidate_index] = tail_candidates[level - 1]

    chain = []
    candidate_index = tail_candidates[-1]
    while candidate_index >= 0:
        chain.append(candidates[candidate_index])
        candidate_index = previous[candidate_index]
    chain.reverse()

    # Keep disjoint anchors; overlapping n-grams add no alignment information.
    disjoint = []
    for left_pos, right_pos in chain:
        if disjoint and (left_pos < disjoint[-1][0] + width or
                         right_pos < disjoint[-1][1] + width):
            continue
        disjoint.append((left_pos, right_pos))
    return disjoint


def _alignment_matches(xml_keys: Sequence[str], physical_keys: Sequence[str],
                       xml_raw: Sequence[str], physical_raw: Sequence[str]):
    """Yield (xml_index, physical_index, method) for conservative aligned tokens."""
    width = 3
    anchors = _anchor_chain(xml_keys, physical_keys, width)
    points = [(-1, -1)] + [(i + width - 1, j + width - 1) for i, j in anchors]
    points.append((len(xml_keys) - 1, len(physical_keys) - 1))

    matches: Dict[int, Tuple[int, str]] = {}

    def add(left_index: int, right_index: int, method: str):
        # Keep the first, strongest mapping if overlapping local blocks meet.
        rank = {"exact": 0, "ocr_long_s": 1, "fuzzy": 2, "split_merge": 3}
        old = matches.get(left_index)
        if old is None or rank[method] < rank[old[1]]:
            matches[left_index] = (right_index, method)

    for left_pos, right_pos in anchors:
        for offset in range(width):
            li, ri = left_pos + offset, right_pos + offset
            method = "exact" if xml_raw[li] == physical_raw[ri] else "ocr_long_s"
            add(li, ri, method)

    for (prev_left, prev_right), (next_left, next_right) in zip(points, points[1:]):
        left_start, right_start = prev_left + 1, prev_right + 1
        left_end, right_end = next_left, next_right
        left = xml_keys[left_start:left_end]
        right = physical_keys[right_start:right_end]
        if not left or not right:
            continue

        # Local matching avoids the global popular-token heuristic on normal spans.
        # For exceptionally large gaps, retain the safer heuristic to bound runtime.
        matcher = SequenceMatcher(None, left, right, autojunk=max(len(left), len(right)) > 900)
        for tag, a0, a1, b0, b1 in matcher.get_opcodes():
            if tag == "equal":
                for offset in range(a1 - a0):
                    li, ri = left_start + a0 + offset, right_start + b0 + offset
                    method = "exact" if xml_raw[li] == physical_raw[ri] else "ocr_long_s"
                    add(li, ri, method)
            elif tag == "replace":
                na, nb = a1 - a0, b1 - b0
                if na == nb:
                    for offset in range(na):
                        li, ri = left_start + a0 + offset, right_start + b0 + offset
                        original_left, original_right = xml_raw[li], physical_raw[ri]
                        if min(len(original_left), len(original_right)) >= 4 and _similar(
                                original_left, original_right) >= 0.88:
                            add(li, ri, "fuzzy")
                # Do not map unequal replacement blocks as a group. A concatenated
                # string can look similar while each linked crop belongs to another
                # token; preserving the physical word anchor is more important than
                # inflating coverage for split/merged OCR.

    return matches


def _align_tokens(source: dict, physical: Sequence[Tuple[str, str]], out_file,
                  source_label: str) -> dict:
    all_xml_tokens = source["tokens"]
    # Older token artifacts have no stream flag; preserve their previous behavior.
    xml_indices = [i for i, token in enumerate(all_xml_tokens)
                   if token.get("running_text", True)]
    xml_tokens = [all_xml_tokens[i] for i in xml_indices]
    xml_raw = [_key(token["text"]) for token in xml_tokens]
    xml_keys = [_align_key(token["text"]) for token in xml_tokens]
    physical_raw = [_key(text) for text, _word_id in physical]
    physical_keys = [_align_key(text) for text, _word_id in physical]
    word_ids = [word_id for _text, word_id in physical]

    matches = _alignment_matches(xml_keys, physical_keys, xml_raw, physical_raw)
    token_to_words: Dict[str, List[str]] = {token["id"]: [] for token in all_xml_tokens}
    token_methods: Dict[str, str] = {}
    for selected_index, (physical_index, method) in matches.items():
        token_id = xml_tokens[selected_index]["id"]
        token_to_words[token_id].append(word_ids[physical_index])
        token_methods[token_id] = method
    for token_id in token_to_words:
        token_to_words[token_id] = list(dict.fromkeys(token_to_words[token_id]))

    method_counts = Counter(token_methods.values())
    matched = sum(bool(token_to_words[token["id"]]) for token in xml_tokens)
    result = {
        "schema": 2,
        "doc": source["doc"],
        "tokens_file": str(source_label),
        "token_to_word_ids": token_to_words,
        "token_match_method": token_methods,
        "stats": {
            "tei_tokens": len(all_xml_tokens),
            "alignment_tokens": len(xml_tokens),
            "running_text_tokens": len(xml_tokens),
            "non_running_tokens": len(all_xml_tokens) - len(xml_tokens),
            "physical_tokens": len(physical),
            "matched_tei_tokens": matched,
            "unmatched_tei_tokens": len(xml_tokens) - matched,
            "coverage": round(matched / len(xml_tokens), 4) if xml_tokens else 0.0,
            "physical_words_linked": len({wid for ids in token_to_words.values() for wid in ids}),
            "matched_exact": method_counts["exact"],
            "matched_ocr_long_s": method_counts["ocr_long_s"],
            "matched_fuzzy": method_counts["fuzzy"],
            "matched_split_merge": method_counts["split_merge"],
            "anchor_width": 3,
            "alignment_method": "unique-phrase anchors with local sequence alignment",
        },
    }
    output = Path(out_file)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result["stats"]


def align_logical_to_project(project, token_file, out_file,
                             include=("body", "head", "margin")) -> dict:
    """Align TEI tokens to OCR words and save explicit physical ``Word.id`` links."""
    project = project if isinstance(project, Project) else Project.load(project)
    source = json.loads(Path(token_file).read_text(encoding="utf-8"))
    physical: List[Tuple[str, str]] = []
    for page_id in project.pages:
        page = project.load_page(page_id)
        for region, _line, word in page.iter_words():
            if region.type not in include or not word.text.strip():
                continue
            for part in TOKEN_RE.findall(word.text):
                if _key(part):
                    physical.append((part, word.id))
    stats = _align_tokens(source, physical, out_file, token_file)
    output = Path(out_file)
    result = json.loads(output.read_text(encoding="utf-8"))
    result["project"] = str(project.root)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return stats


def _tf_feature_values(path: Path) -> Dict[int, str]:
    """Read a simple Text-Fabric node feature, handling implicit consecutive ids."""
    lines = path.read_text(encoding="utf-8").splitlines()
    try:
        start = lines.index("") + 1
    except ValueError as exc:
        raise ValueError(f"malformed TF feature file: {path}") from exc
    values = {}
    node = 0
    for line in lines[start:]:
        if not line:
            continue
        first, sep, rest = line.partition("\t")
        if sep and first.isdigit():
            node, value = int(first), rest
        else:
            node += 1
            value = line
        values[node] = value
    return values


def align_logical_to_tf(tf_dir, token_file, out_file) -> dict:
    """Align TEI tokens against words in an existing physical TF export."""
    tf_dir = Path(tf_dir)
    source = json.loads(Path(token_file).read_text(encoding="utf-8"))
    text_values = _tf_feature_values(tf_dir / "text.tf")
    image_values = _tf_feature_values(tf_dir / "img.tf")
    physical = []
    for slot in sorted(text_values):
        crop = image_values.get(slot, "")
        word_id = crop.replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0]
        if not word_id:
            continue
        for part in TOKEN_RE.findall(text_values[slot]):
            if _key(part):
                physical.append((part, word_id))
    stats = _align_tokens(source, physical, out_file, token_file)
    output = Path(out_file)
    result = json.loads(output.read_text(encoding="utf-8"))
    result["physical_tf"] = str(tf_dir)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return stats
