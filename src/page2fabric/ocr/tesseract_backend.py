"""Tesseract backend (baseline engine; fine-tune or switch to Kraken for blackletter)."""

from __future__ import annotations

from .base import OcrBackend, OcrLine, OcrWord


class TesseractBackend(OcrBackend):
    name = "tesseract"

    def __init__(self, lang: str = "nld", psm: int = 3, tessdata_dir: str = None):
        try:
            import pytesseract
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("pytesseract is missing: pip install 'page2fabric[tesseract]'") from exc
        self.pt = pytesseract
        self.lang = lang
        self.psm = int(psm)
        self.tessdata_dir = tessdata_dir
        self._check_languages()

    def _config(self) -> str:
        cfg = f"--psm {self.psm}"
        if self.tessdata_dir:
            cfg += f' --tessdata-dir "{self.tessdata_dir}"'
        return cfg

    def _check_languages(self) -> None:
        cfg = f'--tessdata-dir "{self.tessdata_dir}"' if self.tessdata_dir else ""
        try:
            available = set(self.pt.get_languages(config=cfg))
        except Exception:  # cannot tell; let tesseract complain on first use
            return
        missing = [l for l in self.lang.split("+") if l not in available]
        if missing:
            raise RuntimeError(
                f"Tesseract language data missing: {', '.join(missing)}. "
                f"Installed: {', '.join(sorted(available))}. "
                "Install the traineddata files (e.g. tesseract-ocr-nld, or frk/lat from tessdata_best)."
            )

    def info(self) -> dict:
        return {
            "name": "tesseract",
            "version": str(self.pt.get_tesseract_version()),
            "model": self.lang,
            "psm": self.psm,
        }

    def recognize(self, image):
        d = self.pt.image_to_data(
            image, lang=self.lang, config=self._config(), output_type=self.pt.Output.DICT
        )
        groups, order = {}, []
        for i, level in enumerate(d["level"]):
            if int(level) != 5:
                continue
            text = d["text"][i]
            if not text or not text.strip():
                continue
            key = (d["block_num"][i], d["par_num"][i], d["line_num"][i])
            x, y = int(d["left"][i]), int(d["top"][i])
            w, h = int(d["width"][i]), int(d["height"][i])
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(OcrWord(text.strip(), (x, y, x + w, y + h), float(d["conf"][i])))
        lines = []
        for key in order:
            words = sorted(groups[key], key=lambda w: w.bbox[0])
            lines.append(OcrLine(words))
        return lines
