"""Bounded, hardened XML parsing shared by the conversion pipeline."""
from __future__ import annotations

from pathlib import Path

from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException

MAX_XML_BYTES = 64 * 1024 * 1024
MAX_XML_ELEMENTS = 250_000
MAX_XML_DEPTH = 256
MAX_XML_ATTRIBUTES = 128


def _validate_tree(root, source: str):
    count = 0
    stack = [(root, 1)]
    while stack:
        element, depth = stack.pop()
        count += 1
        if count > MAX_XML_ELEMENTS:
            raise ValueError(f"XML source {source} exceeds the {MAX_XML_ELEMENTS:,}-element limit")
        if depth > MAX_XML_DEPTH:
            raise ValueError(f"XML source {source} exceeds the {MAX_XML_DEPTH}-level nesting limit")
        if len(element.attrib) > MAX_XML_ATTRIBUTES:
            raise ValueError(f"XML source {source} has an element with too many attributes")
        stack.extend((child, depth + 1) for child in element)
    return root


def parse_xml_bytes(data: bytes, source: str = "<XML data>"):
    """Parse bounded XML, allowing declarations but rejecting entity expansion."""
    if len(data) > MAX_XML_BYTES:
        raise ValueError(f"XML source {source} exceeds the {MAX_XML_BYTES // (1024 * 1024)} MiB limit")
    try:
        root = ET.fromstring(data, forbid_dtd=False, forbid_entities=True, forbid_external=True)
    except (ET.ParseError, DefusedXmlException) as exc:
        raise ValueError(f"invalid or unsafe XML in {source}: {exc}") from exc
    return _validate_tree(root, source)


def parse_xml_file(path):
    """Read and parse an XML file with a strict input-size cap."""
    path = Path(path)
    try:
        with path.open("rb") as stream:
            data = stream.read(MAX_XML_BYTES + 1)
    except OSError:
        raise
    return parse_xml_bytes(data, str(path))
