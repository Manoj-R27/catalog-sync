# Author: Manoj R (https://github.com/Manoj-R27)
# Copyright (c) 2026 Manoj R. Submitted for evaluation; all rights reserved.
"""Tolerant number parsing for messy spreadsheet cells."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Optional

_BLANKS = {"", "na", "n/a", "nan", "none", "null", "nil", "-", "--", "?", "tbd"}
_CURRENCY = re.compile(r"(₹|rs\.?|inr|usd|\$|/-)", re.I)


@dataclass(frozen=True)
class Parsed:
    value: Optional[float]
    status: str          # ok | cleaned | blank | invalid
    note: str = ""


def parse_number(raw: Any) -> Parsed:
    """Convert a cell value to a float without raising.

    ok       - already numeric
    cleaned  - text that needed cleanup ("₹ 1,200", "12 kg")
    blank    - empty / placeholder such as "N/A" or "-"
    invalid  - could not be interpreted as a number
    """
    if raw is None:
        return Parsed(None, "blank")
    if isinstance(raw, bool):
        return Parsed(None, "invalid", "boolean value")
    if isinstance(raw, (int, float)):
        f = float(raw)
        if math.isnan(f):
            return Parsed(None, "blank")
        if math.isinf(f):
            return Parsed(None, "invalid", "infinite value")
        return Parsed(f, "ok")

    s = str(raw).replace("\u00a0", " ").strip()
    if s.lower() in _BLANKS:
        return Parsed(None, "blank")

    t = _CURRENCY.sub("", s).strip()
    if re.fullmatch(r"[-+]?\d+,\d{1,2}", t):          # decimal comma: "12,5"
        t = t.replace(",", ".")
    compact = t.replace(",", "").replace(" ", "")
    if re.fullmatch(r"[-+]?(\d+(\.\d*)?|\.\d+)", compact):
        return Parsed(float(compact), "ok" if compact == s else "cleaned", f"cleaned from {s!r}" if compact != s else "")
    m = re.fullmatch(r"([-+]?\d+(?:\.\d+)?)\s*[A-Za-z]+\.?", t.replace(",", ""))   # "12 kg"
    if m:
        return Parsed(float(m.group(1)), "cleaned", f"unit text dropped from {s!r}")
    return Parsed(None, "invalid", f"not a number: {s!r}")


def is_blank_cell(raw: Any) -> bool:
    return parse_number(raw).status == "blank" if not isinstance(raw, str) else raw.strip() == ""
