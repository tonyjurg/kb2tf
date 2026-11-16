"""Diplomatic -> normalised text for early modern Dutch print.

``text`` in the dataset is always the diplomatic transcription (long s, ligatures,
abbreviation marks kept). ``norm`` is derived from it by the rules below, so it
can be regenerated at any time, and individual words can be overridden by hand
(``Word.norm_override``).

The expansion rules are deliberately conservative and *lossy by design*:
a vowel with a macron/tilde is expanded with ``nasal`` ('n' by default), which is
wrong for some words (m). Words containing such marks get ``abbr=1`` so you can
review them.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

HYPHENS = "-=‐‑‒–—⸗"  # includes ⸗ (U+2E17, double oblique hyphen)
_NASAL_MARKS = ("̃", "̄")  # combining tilde, combining macron
_NASAL_RE = re.compile("([aeiouyAEIOUY])[̃̄]")
_ABBR_CHARS = set("&⁊ꝑꝓ")  # & , ⁊ , ꝑ , ꝓ
_LIGATURES = {
    "ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi",
    "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st",
}
_VOWELS = set("aeiouyAEIOUY")


@dataclass(frozen=True)
class NormRules:
    long_s: bool = True  # ſ -> s, ꝛ -> r
    ligatures: bool = True  # ﬁ -> fi ...
    expand_abbr: bool = True  # macron/tilde, &, ⁊, ꝑ, ꝓ
    nasal: str = "n"  # expansion of macron/tilde on a vowel
    ampersand: str = "en"  # & in Dutch lines ('et' is used for Latin lines)
    uv: bool = False  # u/v spelling normalisation (heuristic)


def has_abbreviation(text: str) -> bool:
    if any(c in _ABBR_CHARS for c in text):
        return True
    return any(c in _NASAL_MARKS for c in unicodedata.normalize("NFD", text))


def ends_with_hyphen(text: str) -> bool:
    return len(text) > 1 and text[-1] in HYPHENS and text.rstrip(HYPHENS) != ""


def strip_hyphen(text: str) -> str:
    return text.rstrip(HYPHENS) if ends_with_hyphen(text) else text


def _uv(word: str) -> str:
    out = list(word)
    n = len(word)
    for i, c in enumerate(word):
        prev = word[i - 1] if i else ""
        nxt = word[i + 1] if i + 1 < n else ""
        word_start = not prev.isalpha()
        if c in "vV" and word_start and nxt.isalpha() and nxt not in _VOWELS:
            out[i] = "u" if c == "v" else "U"  # vnde -> unde
        elif c in "uU" and word_start and nxt in _VOWELS:
            out[i] = "v" if c == "u" else "V"  # uan -> van
        elif c in "uU" and prev in _VOWELS and nxt in _VOWELS:
            out[i] = "v" if c == "u" else "V"  # heuen -> heven
    return "".join(out)


def normalize(text: str, rules: NormRules = NormRules(), lang: str = "nld") -> str:
    s = unicodedata.normalize("NFD", text)
    if rules.expand_abbr:
        s = _NASAL_RE.sub(lambda m: m.group(1) + rules.nasal, s)
    s = unicodedata.normalize("NFC", s)
    if rules.ligatures:
        for k, v in _LIGATURES.items():
            s = s.replace(k, v)
    if rules.long_s:
        s = s.replace("ſ", "s").replace("ꝛ", "r")
    if rules.expand_abbr:
        amp = "et" if lang.lower().startswith("la") else rules.ampersand
        s = s.replace("&", amp).replace("⁊", amp)
        s = s.replace("ꝑ", "per").replace("ꝓ", "pro")
    if rules.uv:
        s = _uv(s)
    return s


def word_norm(word, rules: NormRules = NormRules(), lang: str = "nld") -> str:
    """Effective normalised form of a ``Word``: hand override, else rule-based."""
    return word.norm_override or normalize(word.text, rules, lang)
