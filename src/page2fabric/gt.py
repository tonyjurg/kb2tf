"""Training pairs: one line image plus a ``.gt.txt`` with its diplomatic transcription.

Reviewed lines are ground truth. The ``<line>.png`` / ``<line>.gt.txt`` pairing is the
plain line-image convention used by Tesseract's tesstrain and accepted by Kraken's
training tools (check the docs of your version for the exact flag).
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

from PIL import Image

from .crops import crop_box
from .schema import Project


def export_gt(project: Project, out_dir, include: Sequence[str] = ("body", "head", "margin"),
              only_reviewed: bool = True, pad: int = 4) -> int:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    for pid in project.pages:
        page = project.load_page(pid)
        img = Image.open(project.root / page.image)
        img.load()
        for region, line in page.iter_lines():
            if region.type not in include or not line.words:
                continue
            if only_reviewed and not line.reviewed:
                continue
            crop_box(img, line.bbox, pad).save(out_dir / f"{line.id}.png")
            (out_dir / f"{line.id}.gt.txt").write_text(line.text + "\n", encoding="utf-8")
            count += 1
    return count
