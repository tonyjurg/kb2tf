"""OCR backend interface. A backend turns a PIL image into lines of boxed words."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

from ..schema import union_box


@dataclass
class OcrWord:
    text: str
    bbox: tuple  # (x0, y0, x1, y1)
    conf: float = -1.0  # 0-100, -1 = unknown
    approx: bool = False  # box estimated, not measured


@dataclass
class OcrLine:
    words: List[OcrWord] = field(default_factory=list)

    @property
    def bbox(self):
        return union_box([w.bbox for w in self.words])


class OcrBackend:
    name = "base"

    def info(self) -> dict:
        return {"name": self.name}

    def recognize(self, image) -> List[OcrLine]:
        """Return lines in reading order, words left to right."""
        raise NotImplementedError


def get_backend(name: str, **opts) -> OcrBackend:
    if name == "tesseract":
        from .tesseract_backend import TesseractBackend

        return TesseractBackend(**opts)
    if name == "kraken":
        from .kraken_backend import KrakenBackend

        return KrakenBackend(**opts)
    raise ValueError(f"unknown OCR engine {name!r} (choose 'tesseract' or 'kraken')")
