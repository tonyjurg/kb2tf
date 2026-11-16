"""Kraken backend (line segmentation + HTR; the better fit for blackletter print).

NOTE: this module was written against the documented Kraken APIs but could not be
run in the environment where page2fabric was assembled (no network/torch there).
The pure helpers at the bottom are unit-tested; the model-loading and prediction
calls are not. If your Kraken version differs, ``_load`` and ``recognize`` are the
only places that need touching.

Two API generations are supported:
  * kraken >= 7:  kraken.tasks.SegmentationTaskModel / RecognitionTaskModel
  * kraken 4-6:   kraken.blla.segment + kraken.rpred.rpred + kraken.lib.models.load_any

Word boxes are derived from per-character cuts. Because the cut format differs
between versions and segmentation types, ``char_boxes_from_cuts`` accepts the
known shapes and the pipeline falls back to proportional boxes
(``bbox_approx = 1``) when it cannot interpret them.
"""

from __future__ import annotations

from typing import List, Optional, Sequence

from .base import OcrBackend, OcrLine, OcrWord


class KrakenBackend(OcrBackend):
    name = "kraken"

    def __init__(self, model: str, seg_model: Optional[str] = None, device: str = "cpu"):
        try:
            import kraken  # noqa: F401
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("kraken is missing: pip install 'page2fabric[kraken]'") from exc
        self.model_path = str(model)
        self.seg_model_path = str(seg_model) if seg_model else None
        self.device = device
        self._api = None
        self._load()

    def _load(self):  # pragma: no cover - needs kraken + a model
        try:
            from kraken.configs import RecognitionInferenceConfig, SegmentationInferenceConfig
            from kraken.tasks import RecognitionTaskModel, SegmentationTaskModel

            self._rec = RecognitionTaskModel.load_model(self.model_path)
            self._seg = (SegmentationTaskModel.load_model(self.seg_model_path)
                         if self.seg_model_path else SegmentationTaskModel.load_model())
            self._seg_cfg = SegmentationInferenceConfig()
            self._rec_cfg = RecognitionInferenceConfig()
            self._api = "tasks"
        except ImportError:
            from kraken import blla, rpred
            from kraken.lib import models

            self._blla, self._rpred = blla, rpred
            self._net = models.load_any(self.model_path, device=self.device)
            self._segnet = None
            if self.seg_model_path:
                from kraken.lib import vgsl

                self._segnet = vgsl.TorchVGSLModel.load_model(self.seg_model_path)
            self._api = "legacy"

    def info(self) -> dict:
        try:
            from importlib.metadata import version

            ver = version("kraken")
        except Exception:
            ver = "unknown"
        return {"name": "kraken", "version": ver, "model": self.model_path,
                "segmentation_model": self.seg_model_path or "default", "api": self._api}

    def recognize(self, image) -> List[OcrLine]:  # pragma: no cover - needs kraken + a model
        if self._api == "tasks":
            seg = self._seg.predict(image, self._seg_cfg)
            records = list(self._rec.predict(image, seg, self._rec_cfg))
        else:
            kw = {"model": self._segnet} if self._segnet is not None else {}
            seg = self._blla.segment(image, **kw)
            records = list(self._rpred.rpred(self._net, image, seg))
        lines = []
        for rec in records:
            ln = record_to_line(rec, image.size)
            if ln.words:
                lines.append(ln)
        return lines


# ----------------------------------------------------------------- pure helpers


def box_of_points(points) -> Optional[tuple]:
    pts = [(float(p[0]), float(p[1])) for p in points]
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys)))


def line_box_of(record, page_size) -> Optional[tuple]:
    """Bounding box of a record's line polygon, across Kraken versions."""
    line = getattr(record, "line", None)
    boundary = None
    if line is not None:
        boundary = getattr(line, "boundary", None)
        if boundary is None and isinstance(line, dict):
            boundary = line.get("boundary")
        if boundary is None:
            bbox = getattr(line, "bbox", None)
            if bbox is None and isinstance(line, dict):
                bbox = line.get("bbox")
            if bbox is not None and len(bbox) == 4 and not isinstance(bbox[0], (list, tuple)):
                return tuple(int(v) for v in bbox)
    return box_of_points(boundary) if boundary else None


def char_boxes_from_cuts(cuts: Sequence, line_box: Optional[tuple]) -> List[Optional[tuple]]:
    """Per-character boxes from Kraken cuts.

    Understood shapes for each cut: a polygon ``[(x, y), ...]``, a flat box
    ``(x0, y0, x1, y1)``, or an x-range ``(x0, x1)`` (needs ``line_box`` for y).
    Raises ValueError for anything else.
    """
    cuts = list(cuts)
    if not cuts:
        return []
    first = cuts[0]
    out: List[Optional[tuple]] = []
    for c in cuts:
        c = list(c)
        if c and isinstance(c[0], (list, tuple)):
            out.append(box_of_points(c))
        elif len(c) == 4:
            out.append(tuple(int(v) for v in c))
        elif len(c) == 2 and line_box is not None:
            out.append((int(c[0]), line_box[1], int(c[1]), line_box[3]))
        else:
            raise ValueError(f"unrecognised Kraken cut format: {first!r}")
    return out


def proportional_char_boxes(n_chars: int, line_box: tuple) -> List[tuple]:
    """Equal-width character boxes across the line box (last-resort estimate)."""
    x0, y0, x1, y1 = line_box
    step = (x1 - x0) / max(n_chars, 1)
    return [(int(x0 + i * step), y0, int(x0 + (i + 1) * step), y1) for i in range(n_chars)]


def words_from_prediction(prediction: str, char_boxes: Sequence[Optional[tuple]],
                          confidences: Optional[Sequence[float]] = None,
                          approx: bool = False) -> List[OcrWord]:
    """Split a recognised line on whitespace; each word's box is the union of its characters."""
    groups, cur = [], []
    for i, ch in enumerate(prediction):
        if ch.isspace():
            if cur:
                groups.append(cur)
                cur = []
        else:
            cur.append(i)
    if cur:
        groups.append(cur)
    words = []
    for idx in groups:
        boxes = [char_boxes[i] for i in idx if i < len(char_boxes) and char_boxes[i] is not None]
        if not boxes:
            continue
        bbox = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes))
        confs = [confidences[i] for i in idx if confidences and i < len(confidences)]
        conf = 100.0 * sum(confs) / len(confs) if confs else -1.0
        words.append(OcrWord("".join(prediction[i] for i in idx), bbox, conf, approx))
    return words


def record_to_line(record, page_size) -> OcrLine:
    prediction = record.prediction
    cuts = getattr(record, "cuts", None) or []
    confs = list(getattr(record, "confidences", None) or [])
    line_box = line_box_of(record, page_size)
    approx = False
    try:
        boxes = char_boxes_from_cuts(cuts, line_box) if len(cuts) == len(prediction) else None
    except ValueError:
        boxes = None
    if boxes is None:
        if line_box is None:
            raise ValueError("cannot derive word boxes: no usable cuts and no line boundary")
        boxes = proportional_char_boxes(len(prediction), line_box)
        approx = True
    return OcrLine(words_from_prediction(prediction, boxes, confs, approx))
