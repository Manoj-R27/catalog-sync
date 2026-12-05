# Author: Manoj R (https://github.com/Manoj-R27)
# Copyright (c) 2026 Manoj R. Submitted for evaluation; all rights reserved.
"""--inspect: show how the tool reads each file, without changing anything."""
from __future__ import annotations

from pathlib import Path

from .config import ConfigError
from .tables import check_archive_safety, locate_table, norm_header, read_grids


def _describe(path: Path, section: dict, required: list[str], any_of: list[str], label: str, cfg: dict) -> tuple[list[str], bool]:
    lim = cfg["limits"]
    check_archive_safety(path, lim["max_uncompressed_mb"], lim["max_compression_ratio"])
    grids = read_grids(path, data_only=True)
    lines = [f"{label}: {path.name}", f"  sheets: {', '.join(grids)}"]
    try:
        t = locate_table(grids, section, required, any_of, label)
    except ConfigError as e:
        lines.append(f"  PROBLEM: {e}")
        first = next((g for g in grids.values() if g), [])
        for i, row in enumerate(first[:4], 1):
            lines.append(f"  row {i}: {[c for c in row if c is not None]}")
        return lines, False
    header = t.rows[t.header_row - 1]
    lines.append(f"  using sheet {t.sheet!r}, header on row {t.header_row}, {len(t.rows) - t.header_row} data rows")
    for fld, idx in t.cols.items():
        lines.append(f"  {fld:<14} <- column {idx + 1}: {header[idx]!r}")
    optional_missing = [f for f in section["columns"] if f not in t.cols]
    if optional_missing:
        lines.append(f"  not found (ok if optional): {', '.join(optional_missing)}")
    used = set(t.cols.values())
    extra = [str(h) for i, h in enumerate(header) if i not in used and norm_header(h)]
    if extra:
        lines.append(f"  other columns (left untouched): {', '.join(extra)}")
    return lines, True


def inspect(cfg: dict, product: Path, farmer: Path) -> tuple[str, bool]:
    a, ok1 = _describe(Path(product), cfg["product_file"], ["name", "sale_price", "mrp", "stock"], [], "Product file", cfg)
    b, ok2 = _describe(Path(farmer), cfg["farmer_file"], ["name"], ["sale_price", "mrp", "delivered_qty"], "Farmer file", cfg)
    return "\n".join(a + [""] + b), ok1 and ok2
