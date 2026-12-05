# Author: Manoj R (https://github.com/Manoj-R27)
# Copyright (c) 2026 Manoj R. Submitted for evaluation; all rights reserved.
"""Reading workbooks into plain grids and locating the header row / columns."""
from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from .config import ConfigError

Grid = list[tuple]


def norm_header(v: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(v).lower()).strip() if v is not None else ""


def check_archive_safety(path: Path, max_mb: float, max_ratio: float) -> None:
    """Refuse zip-based files (xlsx/xlsm/zip) that expand suspiciously (zip-bomb guard)."""
    if not zipfile.is_zipfile(path):
        return
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        total = sum(i.file_size for i in infos)
        packed = max(sum(i.compress_size for i in infos), 1)
    if total > max_mb * 1024 * 1024:
        raise ConfigError(f"{path.name} expands to {total / 1048576:,.0f} MB (limit {max_mb:g} MB); refusing to open it.")
    if total / packed > max_ratio:
        raise ConfigError(f"{path.name} has a compression ratio of {total / packed:,.0f}:1 (limit {max_ratio:g}:1); refusing to open it.")


def read_grids(path: Path, data_only: bool = True) -> dict[str, Grid]:
    """Return {sheet name: list of row tuples}. Row number = list index + 1."""
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(path, read_only=True, data_only=data_only)
        try:
            return {ws.title: [tuple(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets}
        finally:
            wb.close()
    import pandas as pd  # legacy formats only
    if suffix == ".csv":
        frames = {path.stem: pd.read_csv(path, header=None, dtype=object, keep_default_na=False)}
    elif suffix == ".xls":
        frames = pd.read_excel(path, sheet_name=None, header=None, dtype=object)
    else:
        raise ConfigError(f"Unsupported file type {suffix!r} for {path.name} (use .xlsx, .xlsm, .xls or .csv).")
    return {n: [tuple(None if pd.isna(v) else v for v in row) for row in df.itertuples(index=False)] for n, df in frames.items()}


@dataclass
class Table:
    sheet: str
    header_row: int                 # 1-based
    cols: dict[str, int]            # field -> 0-based column index
    rows: Grid

    def data_rows(self) -> Iterator[tuple[int, tuple]]:
        for i in range(self.header_row, len(self.rows)):
            yield i + 1, self.rows[i]

    def get(self, row: tuple, field: str) -> Any:
        idx = self.cols.get(field)
        return row[idx] if idx is not None and idx < len(row) else None


def locate_table(grids: dict[str, Grid], section: dict, required: list[str], any_of: list[str], label: str) -> Table:
    wanted = {f: [norm_header(a) for a in aliases] for f, aliases in section["columns"].items()}
    sheet_cfg = section.get("sheet")
    if sheet_cfg:
        if sheet_cfg not in grids:
            raise ConfigError(f"{label}: sheet {sheet_cfg!r} not found. Available sheets: {', '.join(grids)}")
        sheets = [sheet_cfg]
    else:
        sheets = list(grids)

    hr = section.get("header_row", "auto")
    best, best_score = None, -1
    for sh in sheets:
        rows = grids[sh]
        candidates = range(1, min(len(rows), 40) + 1) if str(hr).lower() == "auto" else [int(hr)]
        for h in candidates:
            if h > len(rows):
                continue
            headers = [norm_header(c) for c in rows[h - 1]]
            cols: dict[str, int] = {}
            taken: set[int] = set()
            for fld, aliases in wanted.items():
                for a in aliases:
                    if a and a in headers:
                        idx = next((i for i, hd in enumerate(headers) if hd == a and i not in taken), None)
                        if idx is not None:
                            cols[fld] = idx
                            taken.add(idx)
                            break
            if not all(f in cols for f in required):
                continue
            if any_of and not any(f in cols for f in any_of):
                continue
            if len(cols) > best_score:
                best, best_score = Table(sh, h, cols, rows), len(cols)
    if best is None:
        first = next(iter(sheets))
        seen = [str(c) for c in (grids[first][0] if grids[first] else ()) if c is not None]
        need = ", ".join(required + ([f"one of {'/'.join(any_of)}"] if any_of else []))
        raise ConfigError(
            f"{label}: could not find the required columns ({need}). "
            f"Headers seen on the first row of sheet {first!r}: {seen}. "
            f"Add your header names under '{label.split()[0].lower()}_file.columns' in the config file."
        )
    return best
