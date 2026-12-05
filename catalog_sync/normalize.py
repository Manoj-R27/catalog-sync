# Author: Manoj R (https://github.com/Manoj-R27)
# Copyright (c) 2026 Manoj R. Submitted for evaluation; all rights reserved.
"""Product-name normalisation.

A raw name such as ``"Tomatoes (Fresh) - 500gm"`` becomes
``NormName(text="tomato", size=Size('g', 500))`` so that spelling variants,
plurals, word order, unit spellings and local-language synonyms all collapse to
the same comparable form.  Pack size is kept *separate* from the name text so
the matcher can refuse to equate "1 kg" with "500 g".
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable, Optional

UNITS: dict[str, tuple[str, float]] = {}
for _names, _dim, _factor in (
    (("g", "gm", "gms", "gr", "gram", "grams"), "g", 1.0),
    (("kg", "kgs", "kilo", "kilos", "kilogram", "kilograms"), "g", 1000.0),
    (("ml", "mls", "millilitre", "millilitres", "milliliter", "milliliters"), "ml", 1.0),
    (("l", "lt", "ltr", "ltrs", "litre", "litres", "liter", "liters"), "ml", 1000.0),
    (("pc", "pcs", "piece", "pieces", "nos"), "pcs", 1.0),
    (("dozen", "doz", "dz"), "pcs", 12.0),
):
    for _n in _names:
        UNITS[_n] = (_dim, _factor)

_UNIT_ALT = "|".join(sorted(UNITS, key=len, reverse=True))
_SIZE_RE = re.compile(rf"(?<![\w.])(\d+\s*/\s*\d+|\d+(?:\.\d+)?)\s*({_UNIT_ALT})(?![a-z])")
_BARE_DOZEN_RE = re.compile(r"(?<![\w.])(dozen|doz|dz)(?![a-z])")


@dataclass(frozen=True)
class Size:
    dim: str          # g | ml | pcs
    amount: float     # in the base unit of ``dim``

    @property
    def canonical(self) -> str:
        return f"{self.amount:g}{self.dim}"

    def same_as(self, other: "Size") -> bool:
        return self.dim == other.dim and math.isclose(self.amount, other.amount, rel_tol=1e-3)


@dataclass(frozen=True)
class NormName:
    text: str                 # sorted, de-noised tokens
    size: Optional[Size]
    original: str

    @property
    def key(self) -> str:
        return f"{self.text}|{self.size.canonical if self.size else ''}"


def stem(tok: str) -> str:
    """Very small plural stripper (tomatoes->tomato, berries->berry, onions->onion)."""
    if len(tok) <= 3:
        return tok
    if tok.endswith("ies") and len(tok) > 4:
        return tok[:-3] + "y"
    if tok.endswith("oes"):
        return tok[:-2]
    if tok.endswith(("ches", "shes", "sses", "xes")):
        return tok[:-2]
    if tok.endswith(("ss", "us", "is")):
        return tok
    if tok.endswith("s"):
        return tok[:-1]
    return tok


def _ascii_lower(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _ascii_lower(text))


def _parse_amount(txt: str) -> float:
    if "/" in txt:
        a, b = (float(x) for x in txt.split("/"))
        return a / b if b else 0.0
    return float(txt)


class Normalizer:
    def __init__(self, stopwords: Iterable[str] = (), synonyms: Optional[dict[str, str]] = None):
        stops = {_ascii_lower(str(w)).strip() for w in stopwords}
        self._stop = stops | {stem(w) for w in stops}
        self._syn: dict[tuple[str, ...], tuple[str, ...]] = {}
        for k, v in (synonyms or {}).items():
            key = tuple(stem(t) for t in _tokens(str(k)))
            val = tuple(stem(t) for t in _tokens(str(v)))
            if key:
                self._syn[key] = val
        self._lengths = sorted({len(k) for k in self._syn}, reverse=True)

    def _apply_synonyms(self, toks: list[str]) -> list[str]:
        if not self._syn:
            return toks
        out: list[str] = []
        i = 0
        while i < len(toks):
            for n in self._lengths:
                chunk = tuple(toks[i:i + n])
                if len(chunk) == n and chunk in self._syn:
                    out.extend(self._syn[chunk])
                    i += n
                    break
            else:
                out.append(toks[i])
                i += 1
        return out

    def __call__(self, raw: object, unit: object = None) -> NormName:
        original = "" if raw is None else str(raw).strip()
        s = _ascii_lower(original).replace("&", " and ")
        if unit is not None and re.search(r"\d", str(unit)):
            s = f"{s} {_ascii_lower(str(unit))}"

        size = None
        m = _SIZE_RE.search(s)
        if m:
            dim, factor = UNITS[m.group(2)]
            amount = _parse_amount(re.sub(r"\s+", "", m.group(1))) * factor
            if amount > 0:
                size = Size(dim, amount)
            s = _SIZE_RE.sub(" ", s)
        elif _BARE_DOZEN_RE.search(s):            # "Bananas dozen" == 1 dozen
            size = Size("pcs", 12.0)
            s = _BARE_DOZEN_RE.sub(" ", s)

        toks = [t for t in re.findall(r"[a-z0-9]+", s) if t not in self._stop and t not in UNITS]
        toks = [stem(t) for t in toks]
        toks = [t for t in self._apply_synonyms(toks) if t not in self._stop]
        return NormName(" ".join(sorted(set(toks))), size, original)
