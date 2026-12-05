# Author: Manoj R (https://github.com/Manoj-R27)
# Copyright (c) 2026 Manoj R. Submitted for evaluation; all rights reserved.
"""Pipeline: load -> clean -> match -> apply -> verify -> report data."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import logging
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from openpyxl import load_workbook

from .cleaning import parse_number
from .config import ConfigError
from .matcher import Matcher
from .models import Change, FarmerRec, Issue, MatchResult, ProductRec
from .normalize import Normalizer
from .tables import check_archive_safety, locate_table, norm_header, read_grids

log = logging.getLogger("catalog_sync")
MARKER = "catalog_sync_applied"


class AlreadyApplied(Exception):
    """The same farmer extract was already applied to this workbook."""


class IntegrityError(Exception):
    """A cell other than Sale Price / MRP / Stock changed."""


@dataclass
class RunResult:
    started: str
    product_path: Path
    farmer_path: Path
    output_path: Optional[Path]
    farmer_hash: str
    dry_run: bool
    cfg: dict
    product_sheet: str = ""
    farmer_sheet: str = ""
    products: list[ProductRec] = field(default_factory=list)
    results: list[MatchResult] = field(default_factory=list)
    changes: list[Change] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    untouched: list[ProductRec] = field(default_factory=list)
    integrity: str = "not run (dry run)"
    cells_compared: int = 0


# --------------------------------------------------------------------------- helpers
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _num(x: float):
    x = round(float(x), 6)
    return int(x) if x.is_integer() else x


def _norm_id(v: Any) -> Optional[str]:
    if v is None or str(v).strip() == "":
        return None
    s = str(v).strip().upper()
    return s[:-2] if s.endswith(".0") else s


def _text(v: Any) -> str:
    return "" if v is None else str(v).strip()


def get_marker(wb) -> list[str]:
    try:
        for p in wb.custom_doc_props.props:
            if p.name == MARKER:
                return [x for x in str(p.value).split(",") if x]
    except AttributeError:
        pass
    return []


def set_marker(wb, hashes: list[str]) -> None:
    from openpyxl.packaging.custom import StringProperty
    cp = wb.custom_doc_props
    cp.props[:] = [p for p in cp.props if p.name != MARKER]
    cp.append(StringProperty(name=MARKER, value=",".join(hashes)))


def fidelity_risks(path: Path) -> list[str]:
    """Parts that openpyxl cannot round-trip (so the user is warned up front)."""
    if not zipfile.is_zipfile(path):
        return []
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
    found = []
    if any(n.startswith("xl/charts/") for n in names):
        found.append("charts")
    if any(n.startswith("xl/drawings/drawing") and n.endswith(".xml") for n in names):
        found.append("drawings/shapes")
    if any(n.startswith("xl/slicers/") for n in names):
        found.append("slicers")
    if any(n.startswith("xl/threadedComments/") for n in names):
        found.append("threaded comments")
    if any(n.startswith(("xl/activeX/", "xl/ctrlProps/")) for n in names):
        found.append("form controls")
    return found


# --------------------------------------------------------------------------- mappings
def load_mappings(path: Optional[Path], normalizer) -> dict[str, str]:
    """Reviewer decisions: {normalised farmer key: product name | catalogue row | 'skip'}."""
    if not path:
        return {}
    pairs: list[tuple[str, str]] = []
    if path.suffix.lower() == ".csv":
        with open(path, newline="", encoding="utf-8-sig") as fh:
            for i, row in enumerate(csv.reader(fh)):
                if len(row) >= 2 and row[0].strip() and row[1].strip():
                    if i == 0 and norm_header(row[1]) in ("product", "product name", "catalogue product", "decision"):
                        continue
                    pairs.append((row[0], row[1]))
    else:
        grids = read_grids(path, data_only=True)
        rows = grids.get("Manual Review") or next(iter(grids.values()))
        for h, hdr in enumerate(rows[:5]):
            heads = [norm_header(c) for c in hdr]
            if "farmer product" in heads and any(x.startswith("decision") for x in heads):
                a = heads.index("farmer product")
                b = next(i for i, x in enumerate(heads) if x.startswith("decision"))
                for r in rows[h + 1:]:
                    if len(r) > max(a, b) and _text(r[a]) and _text(r[b]):
                        pairs.append((_text(r[a]), _text(r[b])))
                break
        else:
            raise ConfigError(f"{path.name}: no 'Farmer Product' / 'Decision' columns found for manual mappings.")
    out = {}
    for farmer_name, decision in pairs:
        out[normalizer(farmer_name).key] = decision.strip()
    log.info("Loaded %d manual mapping(s) from %s", len(out), path.name)
    return out


# --------------------------------------------------------------------------- builders
def build_products(table, normalizer, issues: list[Issue]) -> list[ProductRec]:
    recs = []
    for rownum, row in table.data_rows():
        name = _text(table.get(row, "name"))
        vals = [table.get(row, f) for f in table.cols]
        if not name:
            if any(_text(v) for v in vals):
                issues.append(Issue("warning", "product", table.sheet, rownum, "name", "Row has data but no product name; ignored."))
            continue
        extra_name = _text(table.get(row, "name_extra"))
        norm = normalizer(" ".join(part for part in (name, extra_name) if part), table.get(row, "unit"))
        if not norm.text:
            issues.append(Issue("warning", "product", table.sheet, rownum, "name", "Product name has no usable words after cleaning; ignored.", name))
            continue
        recs.append(ProductRec(rownum, name, _norm_id(table.get(row, "id")), norm,
                               table.get(row, "sale_price"), table.get(row, "mrp"), table.get(row, "stock")))
    return recs


def _clean_field(parsed, label, sheet, rownum, raw, issues, positive_only) -> Optional[float]:
    if parsed.status == "invalid":
        issues.append(Issue("warning", "farmer", sheet, rownum, label, f"{parsed.note}; value ignored.", raw))
        return None
    if parsed.status == "cleaned":
        issues.append(Issue("info", "farmer", sheet, rownum, label, f"Value cleaned ({parsed.note}) -> {parsed.value:g}.", raw))
    v = parsed.value
    if v is not None and (v < 0 or (positive_only and v == 0)):
        issues.append(Issue("warning", "farmer", sheet, rownum, label, "Non-positive value; ignored." if positive_only else "Negative quantity; ignored.", raw))
        return None
    return v


def build_farmers(table, normalizer, issues: list[Issue]) -> list[FarmerRec]:
    recs = []
    for rownum, row in table.data_rows():
        vals = [table.get(row, f) for f in table.cols]
        if not any(_text(v) for v in vals):
            continue
        name = _text(table.get(row, "name"))
        if not name:
            issues.append(Issue("warning", "farmer", table.sheet, rownum, "name", "Row has values but no product name; skipped."))
            continue
        norm = normalizer(name, table.get(row, "unit"))
        if not norm.text:
            issues.append(Issue("warning", "farmer", table.sheet, rownum, "name", "Product name has no usable words after cleaning; skipped.", name))
            continue
        raw_s, raw_m, raw_q = (table.get(row, f) for f in ("sale_price", "mrp", "delivered_qty"))
        sale = _clean_field(parse_number(raw_s), "sale_price", table.sheet, rownum, raw_s, issues, True) if "sale_price" in table.cols else None
        mrp = _clean_field(parse_number(raw_m), "mrp", table.sheet, rownum, raw_m, issues, True) if "mrp" in table.cols else None
        qty = None
        if "delivered_qty" in table.cols:
            pq = parse_number(raw_q)
            qty = _clean_field(pq, "delivered_qty", table.sheet, rownum, raw_q, issues, False)
            if pq.status == "blank":
                issues.append(Issue("info", "farmer", table.sheet, rownum, "delivered_qty", "Delivered quantity is blank; stock left unchanged.", raw_q))
        recs.append(FarmerRec(rownum, name, _norm_id(table.get(row, "id")), norm, sale, mrp, qty))
    return recs


# --------------------------------------------------------------------------- apply
def _pick(values: list[Optional[float]], mode: str) -> Optional[float]:
    vals = [v for v in values if v is not None]
    if not vals:
        return None
    return {"last": vals[-1], "first": vals[0], "max": max(vals), "min": min(vals)}[mode]


def compute_changes(results: list[MatchResult], cfg: dict, product_sheet: str, issues: list[Issue]) -> list[Change]:
    groups: dict[int, list[MatchResult]] = defaultdict(list)
    for r in results:
        if r.status == "matched":
            groups[r.product.row].append(r)

    mode = cfg["behavior"]["price_conflict"]
    changes: list[Change] = []
    for prow in sorted(groups):
        rs = groups[prow]
        p = rs[0].product
        ch = Change(p, [r.farmer.row for r in rs], [r.farmer.name for r in rs],
                    "/".join(sorted({r.method for r in rs})), min(r.score for r in rs if r.score is not None))
        ch.old_sale, ch.old_mrp, ch.old_stock = p.sale_raw, p.mrp_raw, p.stock_raw

        if len(rs) > 1:
            ch.notes.append(f"{len(rs)} farmer rows map to this product")
            issues.append(Issue("warning", "match", product_sheet, prow, "match",
                                f"Farmer rows {ch.farmer_rows} all map to catalogue row {prow}: quantities summed, price rule '{mode}' used."))
        for label, attr in (("sale_price", "sale"), ("mrp", "mrp")):
            vals = [getattr(r.farmer, attr) for r in rs]
            distinct = {v for v in vals if v is not None}
            if len(distinct) > 1:
                issues.append(Issue("warning", "match", product_sheet, prow, label, f"Conflicting {label} values {sorted(distinct)} for one product; '{mode}' applied."))
            setattr(ch, "new_" + attr, _pick(vals, mode))

        qtys = [r.farmer.qty for r in rs if r.farmer.qty is not None]
        ch.qty = sum(qtys) if qtys else None

        if ch.qty:
            raw = p.stock_raw
            if isinstance(raw, str) and raw.startswith("="):
                issues.append(Issue("warning", "product", product_sheet, prow, "stock", "Stock cell holds a formula; stock NOT updated.", raw))
                ch.notes.append("stock is a formula - skipped")
            else:
                ps = parse_number(raw)
                if ps.status == "invalid":
                    issues.append(Issue("warning", "product", product_sheet, prow, "stock", f"Existing stock {raw!r} is not numeric; stock NOT updated.", raw))
                    ch.notes.append("existing stock not numeric - skipped")
                else:
                    if ps.status == "blank":
                        issues.append(Issue("info", "product", product_sheet, prow, "stock", "Existing stock blank; treated as 0.", raw))
                    elif ps.status == "cleaned":
                        issues.append(Issue("info", "product", product_sheet, prow, "stock", f"Existing stock text cleaned ({ps.note}).", raw))
                    ch.new_stock = _num((ps.value or 0.0) + ch.qty)

        if cfg["behavior"]["warn_sale_above_mrp"]:
            s = ch.new_sale if ch.new_sale is not None else parse_number(p.sale_raw).value
            m = ch.new_mrp if ch.new_mrp is not None else parse_number(p.mrp_raw).value
            if s is not None and m is not None and s > m:
                issues.append(Issue("warning", "product", product_sheet, prow, "sale_price", f"Sale price {s:g} is above MRP {m:g} after update.", s))
                ch.notes.append("sale price above MRP")
        if ch.new_sale is None and ch.new_mrp is None and ch.new_stock is None:
            ch.notes.append("nothing to update (all farmer values blank/invalid/zero)")
        changes.append(ch)
    return changes


def _cells(sheet_grid) -> dict[tuple[int, int], Any]:
    return {(r + 1, c + 1): v for r, row in enumerate(sheet_grid) for c, v in enumerate(row) if v is not None}


def verify_integrity(original: dict, out_path: Path, allowed: set[tuple[str, int, int]]) -> int:
    after = read_grids(out_path, data_only=False)
    compared = 0
    if set(after) != set(original):
        raise IntegrityError(f"Sheet list changed: {sorted(original)} -> {sorted(after)}")
    for sh in original:
        a, b = _cells(original[sh]), _cells(after[sh])
        for key in set(a) | set(b):
            if (sh, *key) in allowed:
                continue
            compared += 1
            if a.get(key) != b.get(key):
                raise IntegrityError(f"Unexpected change at {sh}!R{key[0]}C{key[1]}: {a.get(key)!r} -> {b.get(key)!r}")
    return compared


# --------------------------------------------------------------------------- main entry
def run_sync(cfg: dict, product_path: Path, farmer_path: Path, out_dir: Path,
             mappings: Optional[Path] = None, dry_run: bool = False, force: bool = False) -> RunResult:
    product_path, farmer_path, out_dir = Path(product_path), Path(farmer_path), Path(out_dir)
    for p in (product_path, farmer_path):
        if not p.exists():
            raise ConfigError(f"File not found: {p}")
    if product_path.suffix.lower() not in (".xlsx", ".xlsm"):
        raise ConfigError("The product file must be .xlsx or .xlsm (convert .xls files first so formatting is preserved).")

    lim = cfg["limits"]
    for p in (product_path, farmer_path):
        check_archive_safety(p, lim["max_uncompressed_mb"], lim["max_compression_ratio"])

    issues: list[Issue] = []
    fhash = sha256_file(farmer_path)[:16]
    res = RunResult(dt.datetime.now().isoformat(timespec="seconds"), product_path, farmer_path, None, fhash, dry_run, cfg, issues=issues)

    risks = fidelity_risks(product_path)
    if risks:
        issues.append(Issue("warning", "system", "", None, "workbook",
                            f"Workbook contains {', '.join(risks)} which the Excel library may not preserve. Check the output or edit a copy."))

    keep_vba = product_path.suffix.lower() == ".xlsm"
    wb = load_workbook(product_path, keep_vba=keep_vba)
    applied = get_marker(wb)
    if fhash in applied and not force:
        raise AlreadyApplied(f"This farmer extract (fingerprint {fhash}) was already applied to {product_path.name}. "
                             "Re-applying would add the delivered quantities to stock twice. Use --force to override.")

    original = {ws.title: [tuple(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets}
    ptable = locate_table(original, cfg["product_file"], ["name", "sale_price", "mrp", "stock"], [], "Product file")
    res.product_sheet = ptable.sheet

    fgrids = read_grids(farmer_path, data_only=True)
    ftable = locate_table(fgrids, cfg["farmer_file"], ["name"], ["sale_price", "mrp", "delivered_qty"], "Farmer file")
    res.farmer_sheet = ftable.sheet
    missing = [f for f in ("sale_price", "mrp", "delivered_qty") if f not in ftable.cols]
    for f in missing:
        issues.append(Issue("warning", "system", ftable.sheet, None, f, f"Farmer file has no '{f}' column; that field will not be updated."))

    m = cfg["matching"]
    normalizer = Normalizer(m["stopwords"], m["synonyms"])
    res.products = build_products(ptable, normalizer, issues)
    farmers = build_farmers(ftable, normalizer, issues)
    log.info("Catalogue rows: %d | farmer rows: %d (sheets %r / %r)", len(res.products), len(farmers), ptable.sheet, ftable.sheet)

    matcher = Matcher(res.products, cfg, normalizer)
    manual = load_mappings(Path(mappings) if mappings else None, normalizer)
    res.results = [matcher.match(f, manual) for f in farmers]
    for r in res.results:
        if r.method == "manual" and r.status == "review":
            issues.append(Issue("warning", "farmer", ftable.sheet, r.farmer.row, "name", r.reason, r.farmer.name))

    res.changes = compute_changes(res.results, cfg, ptable.sheet, issues)
    touched = {c.product.row for c in res.changes}
    res.untouched = [p for p in res.products if p.row not in touched]

    if dry_run:
        return res

    ws = wb[ptable.sheet]
    allowed: set[tuple[str, int, int]] = set()
    for ch in res.changes:
        for fld, val in (("sale_price", ch.new_sale), ("mrp", ch.new_mrp), ("stock", ch.new_stock)):
            if val is not None:
                col = ptable.cols[fld] + 1
                ws.cell(row=ch.product.row, column=col).value = _num(val)
                allowed.add((ptable.sheet, ch.product.row, col))
    set_marker(wb, applied + [fhash])

    out_dir.mkdir(parents=True, exist_ok=True)
    res.output_path = out_dir / f"{product_path.stem}{cfg['output']['updated_suffix']}{product_path.suffix}"
    wb.save(res.output_path)
    res.cells_compared = verify_integrity(original, res.output_path, allowed)
    res.integrity = f"PASS - {res.cells_compared:,} other cells compared, none changed"
    return res
