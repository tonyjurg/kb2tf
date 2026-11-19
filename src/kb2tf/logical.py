"""Build token, logical, and syntactic working data from a TEI XML source."""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional
from .xml_security import parse_xml_file

TOKEN_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)*(?:[-‐‑‒–—⸗][^\W_]+)*(?:[.,;:!?])?", re.UNICODE)
BIBLE_BOOK_RE = re.compile(
    r"\b(?:gen(?:esis)?|ex(?:od(?:us)?)?|lev(?:iticus)?|num(?:eri)?|deut(?:eronomium)?|"
    r"jos(?:ua)?|jud(?:icum|ges)?|rut(?:h)?|sam(?:uel)?|kon(?:ingen)?|reg(?:um)?|"
    r"cron(?:ieken)?|ps(?:alm(?:en)?)?|prov(?:erbia)?|spreuken|eccles(?:iastes)?|"
    r"pred(?:iker)?|hooghl(?:ied)?|is(?:ai(?:as|ah)|a(?:iah|ias))?|jer(?:emia|emias)?|ezech(?:iel)?|"
    r"dan(?:iel)?|hosea|joel|amos|obad(?:ia)?|jon(?:a)?|mic(?:ha)?|nah(?:um)?|"
    r"hab(?:akuk)?|zef(?:ania)?|zech(?:aria)?|mal(?:achia)?|mat(?:th(?:aeus)?)?|"
    r"mar(?:c(?:us)?)?|luc(?:as)?|ioan(?:nes)?|joh(?:annes)?|act(?:us)?|rom(?:einen)?|"
    r"cor(?:inth(?:iers|iërs)?)?|gal(?:aten)?|eph(?:esiers)?|phil(?:ippenzen)?|"
    r"col(?:ossenzen)?|thess(?:alonicenzen)?|tim(?:otheus)?|tit(?:us)?|philem(?:on)?|"
    r"hebr(?:eeën)?|jac(?:obus)?|pet(?:rus)?|apoc(?:alypse)?|openbaring|sap(?:ientia)?|wijsheid|cant(?:icum)?)\b"
    r"\.?\s*\d+(?:\s*[.:,]\s*\d+)*", re.IGNORECASE)
SOURCE_CUE_RE = re.compile(
    r"\b(?:\binst\.?|\blib\.?|\bcap\.?|\bcontra\b|\bde natura\b|"
    r"\bde baptismo\b|\bde peccatorum\b|\bde institutione\b|\bde temp\.?|"
    r"\btractat\w*|\bcommentar\w*|\bserm\w*)", re.IGNORECASE)


def _tag(element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _plain(element) -> str:
    return "".join(element.itertext()).strip()


def _plain_without_notes(element) -> str:
    """Return the element text with TEI note annotations omitted."""
    pieces = [element.text or ""]
    for child in element:
        if _tag(child) != "note":
            pieces.append(_plain_without_notes(child))
        pieces.append(child.tail or "")
    return "".join(pieces).strip()


def _speaker_name(text: str) -> str:
    key = re.sub(r"[^a-z]+", " ", unicodedata.normalize("NFKD", text).casefold()).strip()
    key = re.sub(r"\s+", " ", key)
    if re.fullmatch(r"(?:(?:d v|dirck volckaertsz) )?coornh(?:ert|)(?: s)?", key):
        return "D.V. Coornhert"
    if re.fullmatch(r"(?:(?:domine|adrianus) )?sarav(?:ia)?", key):
        return "Adrianus Saravia"
    return ""


def _reference_details(text: str) -> tuple[str, str]:
    has_bible = bool(BIBLE_BOOK_RE.search(text))
    key = re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()
    has_source = bool(SOURCE_CUE_RE.search(text) or any(cue in key for cue in ("de temp", "inst ", "lib ", "cap ")))
    father_terms = (
        ("augustin", "Augustinus"), ("ieronym", "Hieronymus"), ("jerom", "Hieronymus"),
        ("cyprian", "Cyprianus"), ("basili", "Basilius"), ("ambrosi", "Ambrosius"),
        ("origen", "Origenes"), ("chrysost", "Chrysostomus"),
        ("de peccatorum meritis", "Augustinus"), ("de natura", "Augustinus"),
        ("de temp", "Augustinus"), ("de baptismo", "Cyprianus"),
        ("de institutione", "Basilius"), ("contra pelag", "Augustinus"),
    )
    reformer_terms = (
        ("calvin", "Jean Calvin"), ("calvijn", "Jean Calvin"), ("luther", "Martin Luther"),
        ("zwingli", "Huldrych Zwingli"), ("beza", "Theodore Beza"),
        ("bullinger", "Heinrich Bullinger"), ("musculus", "Wolfgang Musculus"),
        ("saravia", "Adrianus Saravia"), ("inst", "Jean Calvin"),
    )
    authors = [author for term, author in father_terms + reformer_terms if term in key]
    if any(author in {"Augustinus", "Hieronymus", "Cyprianus", "Basilius", "Ambrosius",
                      "Origenes", "Chrysostomus"} for author in authors):
        category = "church_father"
    elif authors:
        category = "reformer_or_contemporary"
    else:
        category = "other_source"
    author_text = "; ".join(dict.fromkeys(authors))
    if has_bible and (has_source or authors):
        return "multiple", author_text
    if has_bible:
        return "biblical", ""
    return category, author_text


def _needs_boundary(left: str, right: str) -> bool:
    return bool(left and right and left[-1].isalnum() and right[0].isalnum())


def build_logical_data(xml_path, doc_id: str = "document") -> dict:
    """Parse TEI into token-indexed logical and syntactic spans."""
    return _build_logical_data(parse_xml_file(xml_path), xml_path, doc_id)


def _build_logical_data(root, xml_path, doc_id: str = "document") -> dict:
    """Build logical and syntactic data from an already parsed TEI root."""
    body = next((node for node in root.iter() if _tag(node) == "body"), root)
    tokens: List[dict] = []
    logical_nodes: List[dict] = []
    counters: Dict[str, int] = {}
    page_label = ""
    page_ed = ""

    def add_node(kind: str, attrs: dict, parent: Optional[str], start: int, text="") -> dict:
        counters[kind] = counters.get(kind, 0) + 1
        node = {"id": f"{kind}-{counters[kind]:06d}", "type": kind,
                "parent": parent or "", "start_token": start, "end_token": start - 1,
                **{k: v for k, v in attrs.items() if v}}
        if text:
            node["text"] = text
        logical_nodes.append(node)
        return node

    def emit(text: Optional[str], state: dict):
        if not text:
            return
        for match in TOKEN_RE.finditer(text):
            seq = len(tokens) + 1
            current = dict(state)
            if not current.get("reference_id") and BIBLE_BOOK_RE.search(match.group()):
                category, author = _reference_details(match.group())
                ref = add_node("reference", {"reference_category": category,
                                              "reference_author": author,
                                              "reference_place": "inline"},
                               current.get("logical_parent", ""), seq, match.group())
                ref["end_token"] = seq
                current["reference_id"] = ref["id"]
                current["logical_path"] = current.get("logical_path", []) + [ref["id"]]
            tokens.append({"seq": seq, "id": f"w-{seq:07d}", "text": match.group(),
                           "page_label": current.get("page_label", ""),
                           "page_ed": current.get("page_ed", ""),
                           "logical_path": list(current.get("logical_path", [])),
                           "paragraph_id": current.get("paragraph_id", ""),
                           "note_id": current.get("note_id", ""),
                           "reference_id": current.get("reference_id", ""),
                           "speaker": current.get("speaker", ""),
                           "text_stream": current.get("text_stream", "paratext"),
                           "running_text": bool(current.get("running_text", False))})

    def visit(element, state: dict):
        nonlocal page_label, page_ed
        tag = _tag(element)
        current = dict(state)
        current["page_label"] = page_label
        current["in_body"] = bool(current.get("in_body") or tag == "body")
        current["in_note"] = bool(current.get("in_note") or tag == "note")
        current["in_head"] = bool(current.get("in_head") or tag == "head")
        if current["in_note"]:
            current["text_stream"] = "note"
        elif current["in_head"]:
            current["text_stream"] = "heading"
        elif tag == "cf" or current.get("text_stream") == "titleblock":
            current["text_stream"] = "titleblock"
        elif tag == "p" and current["in_body"]:
            current["text_stream"] = "running_text"
        else:
            current["text_stream"] = current.get("text_stream", "paratext")
        if current["text_stream"] != "running_text":
            current["running_text"] = False
        else:
            current["running_text"] = True
        if tag == "pb":
            page_label = element.get("n", "")
            page_ed = element.get("ed", "")
            current["page_label"] = page_label
            current["page_ed"] = page_ed
        parent_id = current.get("logical_parent", "")
        start = len(tokens) + 1
        full_text = _plain(element)
        reading_text = _plain_without_notes(element) if tag in {"div", "p"} else full_text
        source_attrs = {"tei_tag": tag, "xml_id": element.get("{http://www.w3.org/XML/1998/namespace}id", ""),
                        "tei_attributes": " ".join(f"{key}={value}" for key, value in sorted(element.attrib.items()))}
        node = None
        span_nodes = []
        if tag == "div":
            kind = element.get("type") or "division"
            node = add_node(kind, {**source_attrs, "tei_type": element.get("type", ""),
                                   "tei_n": element.get("n", "")},
                            parent_id, start, reading_text)
            current["logical_parent"] = node["id"]
            current["logical_path"] = current.get("logical_path", []) + [node["id"]]
        elif tag in {"p", "head"}:
            kind = "heading" if tag == "head" else "paragraph"
            node = add_node(kind, {**source_attrs, "rend": element.get("rend", "")},
                            parent_id, start, reading_text)
            current["logical_parent"] = node["id"]
            current["logical_path"] = current.get("logical_path", []) + [node["id"]]
            current["paragraph_id"] = node["id"]
            if tag == "p":
                current["paragraph_start"] = start
        elif tag == "cf":
            node = add_node("titleblock", source_attrs, parent_id, start, full_text)
            current["logical_parent"] = node["id"]
            current["logical_path"] = current.get("logical_path", []) + [node["id"]]
        elif tag == "note":
            note_text = full_text
            ref_category, ref_author = _reference_details(note_text)
            anchor_token = len(tokens) if len(tokens) >= current.get("paragraph_start", start) else start
            node = add_node("reference", {
                **source_attrs,
                "reference_category": ref_category,
                "reference_author": ref_author,
                "reference_place": element.get("place", ""),
                "reference_marker": element.get("n", ""),
                "reference_note_type": element.get("type", ""),
                "anchor_token": anchor_token,
            }, parent_id, start, note_text)
            current["logical_parent"] = node["id"]
            current["logical_path"] = current.get("logical_path", []) + [node["id"]]
            current["reference_id"] = node["id"]
            current["note_id"] = node["id"]
        elif tag == "hi":
            markup = add_node("markup", {**source_attrs, "rend": element.get("rend", "")},
                              parent_id, start, full_text)
            span_nodes.append(markup)
            speaker = _speaker_name(full_text) if not current.get("reference_id") else ""
            if speaker:
                node = add_node("speaker", {**source_attrs, "rend": element.get("rend", ""),
                                             "speaker_name": speaker}, parent_id, start, full_text)
                current["logical_parent"] = node["id"]
                current["logical_path"] = current.get("logical_path", []) + [node["id"]]
                current["speaker"] = speaker
            elif not current.get("reference_id") and (BIBLE_BOOK_RE.search(full_text) or SOURCE_CUE_RE.search(full_text)):
                ref_category, ref_author = _reference_details(full_text)
                node = add_node("reference", {
                    **source_attrs,
                    "reference_category": ref_category,
                    "reference_author": ref_author,
                    "reference_place": "inline",
                }, parent_id, start, full_text)
                current["logical_parent"] = node["id"]
                current["logical_path"] = current.get("logical_path", []) + [node["id"]]
                current["reference_id"] = node["id"]
        elif tag == "figure":
            node = add_node("figure", source_attrs, parent_id, start, full_text)
            current["logical_parent"] = node["id"]
            current["logical_path"] = current.get("logical_path", []) + [node["id"]]
        elif tag == "xptr":
            node = add_node("media_pointer", {**source_attrs, "pointer_target": element.get("to", ""),
                                               "anchor_token": max(1, start - 1)},
                            parent_id, start, full_text)
        elif tag == "interp":
            node = add_node("interpretation", {**source_attrs,
                                                "interpretation_type": element.get("type", ""),
                                                "interpretation_value": element.get("value", ""),
                                                "anchor_token": start},
                            parent_id, start)

        emit(element.text, current)
        child_state = current
        previous = element.text or ""
        for child in element:
            child_text = "".join(child.itertext())
            if _needs_boundary(previous, child_text):
                emit(" ", child_state)
            if _tag(child) == "pb":
                child_state = dict(child_state)
                page_label = child.get("n", "")
                page_ed = child.get("ed", "")
                child_state["page_label"] = page_label
                child_state["page_ed"] = page_ed
            visit(child, child_state)
            child_state["page_label"] = page_label
            child_state["page_ed"] = page_ed
            tail = child.tail or ""
            prior = child_text
            if _needs_boundary(prior, tail):
                emit(" ", child_state)
            emit(tail, child_state)
            previous = tail or prior
        if node is not None:
            node["end_token"] = len(tokens)
        for span_node in span_nodes:
            span_node["end_token"] = len(tokens)

    visit(body, {"logical_path": [], "page_label": "", "page_ed": ""})

    syntactic_nodes: List[dict] = []
    sentence_no = clause_no = 0
    sentence_tokens: List[dict] = []
    clause_tokens: List[dict] = []
    active_sentence = ""
    active_paragraph = ""

    pending_clauses: List[dict] = []

    def close_clause():
        nonlocal clause_no, clause_tokens
        if not clause_tokens:
            return
        clause_no += 1
        pending_clauses.append({"id": f"subsentence-{clause_no:07d}",
                                "type": "subsentence", "parent": "",
                                "paragraph_id": active_paragraph,
                                "start_token": clause_tokens[0]["seq"],
                                "end_token": clause_tokens[-1]["seq"]})
        clause_tokens = []

    def close_sentence():
        nonlocal sentence_no, sentence_tokens, active_sentence
        if not sentence_tokens:
            close_clause()
            return
        close_clause()
        sentence_no += 1
        active_sentence = f"sentence-{sentence_no:07d}"
        syntactic_nodes.append({"id": active_sentence, "type": "sentence", "parent": "",
                                "paragraph_id": active_paragraph,
                                "start_token": sentence_tokens[0]["seq"],
                                "end_token": sentence_tokens[-1]["seq"]})
        for child in pending_clauses:
            child["parent"] = active_sentence
            syntactic_nodes.append(child)
        pending_clauses.clear()
        sentence_tokens = []
        active_sentence = ""

    for token in tokens:
        if not token["running_text"]:
            continue
        paragraph_id = token["paragraph_id"]
        if paragraph_id != active_paragraph:
            close_sentence()
            active_paragraph = paragraph_id
        sentence_tokens.append(token)
        clause_tokens.append(token)
        if token["reference_id"]:
            continue
        text = token["text"]
        if text.endswith(","):
            close_clause()
        if text.endswith((".", "?", "!")):
            close_sentence()
    close_sentence()

    return {"schema": 1, "doc": doc_id, "source": str(xml_path), "tokens": tokens,
            "logical_nodes": logical_nodes, "syntactic_nodes": syntactic_nodes}


def write_logical_data(xml_path, out_dir, doc_id: str = "document") -> dict:
    """Write separate logical, syntactic, and token artifacts without touching image work."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", doc_id):
        raise ValueError("document id may contain only ASCII letters, digits, underscores, and hyphens")
    data = build_logical_data(xml_path, doc_id)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    token_data = {k: data[k] for k in ("schema", "doc", "source", "tokens")}
    logical_data = {k: data[k] for k in ("schema", "doc", "source", "logical_nodes")}
    syntax_data = {k: data[k] for k in ("schema", "doc", "source", "syntactic_nodes")}
    paths = {"tokens": out / f"{doc_id}.tokens.json",
             "logical": out / f"{doc_id}.logical.json",
             "syntactic": out / f"{doc_id}.syntactic.json"}
    for key, payload in (("tokens", token_data), ("logical", logical_data), ("syntactic", syntax_data)):
        paths[key].write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"tokens": len(data["tokens"]), "logical_nodes": len(data["logical_nodes"]),
            "running_text_tokens": sum(1 for token in data["tokens"] if token["running_text"]),
            "syntactic_nodes": len(data["syntactic_nodes"]), "files": {k: str(v) for k, v in paths.items()}}
