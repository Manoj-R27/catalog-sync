# Author: Manoj R (https://github.com/Manoj-R27)
# Copyright (c) 2026 Manoj R. Submitted for evaluation; all rights reserved.
"""Reconciliation report workbook (what changed, what needs a human, what was left alone)."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .engine import RunResult

FONT = "Arial"
HEAD_FILL = PatternFill("solid", fgColor="1F3864")
INPUT_FILL = PatternFill("solid", fgColor="FFF2CC")
SEV_FILL = {"error": "F8CBAD", "warning": "FFE699", "info": "DDEBF7"}


def _sheet(wb, title, headers, rows, widths=None, input_col=None):
    ws = wb.create_sheet(title)
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(name=FONT, bold=True, color="FFFFFF", size=10)
        c.fill = HEAD_FILL
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for r in rows:
        ws.append(list(r))
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.font = Font(name=FONT, size=10)
            c.alignment = Alignment(wrap_text=True, vertical="top")
    if input_col:
        for row in ws.iter_rows(min_row=2, min_col=input_col, max_col=input_col):
            for c in row:
                c.fill = INPUT_FILL
    for i, h in enumerate(headers, 1):
        ws.column_dimensions[get_column_letter(i)].width = (widths or {}).get(i, max(12, min(40, len(h) + 4)))
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = ws.dimensions
    return ws


def _cand(c):
    p = c.product
    return f"{p.name}  [row {p.row}]  score {c.score:g}, size: {c.size_status}"


def write_report(res: RunResult, path: Path) -> Path:
    wb = Workbook()
    wb.properties.creator = "Manoj R"
    wb.remove(wb.active)

    matched = [r for r in res.results if r.status == "matched"]
    review = [r for r in res.results if r.status == "review"]
    unmatched = [r for r in res.results if r.status in ("unmatched", "ignored")]
    sev = Counter(i.severity for i in res.issues)
    methods = Counter(r.method for r in matched)

    # Summary
    ws = wb.create_sheet("Summary")
    lines = [
        ("Run time", res.started),
        ("Product file", res.product_path.name),
        ("Farmer extract", f"{res.farmer_path.name} (fingerprint {res.farmer_hash})"),
        ("Sheets used", f"product: {res.product_sheet} | farmer: {res.farmer_sheet}"),
        ("Mode", "DRY RUN - no file was written" if res.dry_run else f"Updated workbook: {res.output_path.name if res.output_path else '-'}"),
        ("", ""),
        ("Farmer rows read", len(res.results)),
        ("Matched automatically", len(matched)),
        ("   by SKU / exact name / fuzzy / reviewer", f"{methods.get('id', 0)} / {methods.get('exact', 0)} / {methods.get('fuzzy', 0)} / {methods.get('manual', 0)}"),
        ("Flagged for manual review", len(review)),
        ("Unmatched / additional products", len(unmatched)),
        ("Catalogue products updated", len(res.changes)),
        ("Catalogue products not in the extract", len(res.untouched)),
        ("", ""),
        ("Data issues (errors / warnings / info)", f"{sev.get('error', 0)} / {sev.get('warning', 0)} / {sev.get('info', 0)}"),
        ("Integrity check (all other cells unchanged)", res.integrity),
        ("", ""),
        ("Thresholds", f"auto >= {res.cfg['matching']['auto_threshold']}, margin >= {res.cfg['matching']['min_margin']}, review >= {res.cfg['matching']['review_threshold']}"),
        ("How to resolve reviews", "Type the catalogue product name (or row number, or SKIP) in the yellow 'Decision' column of 'Manual Review', then re-run on the ORIGINAL product file with --mappings <this report>."),
    ]
    for a, b in lines:
        ws.append([a, b])
    for row in ws.iter_rows():
        row[0].font = Font(name=FONT, bold=True, size=10)
        row[1].font = Font(name=FONT, size=10)
        row[1].alignment = Alignment(wrap_text=True, vertical="top", horizontal="left")
    ws.column_dimensions["A"].width = 46
    ws.column_dimensions["B"].width = 90

    _sheet(wb, "Applied Changes",
           ["Product Row", "SKU", "Product Name", "Farmer Row(s)", "Farmer Name(s)", "Match", "Score",
            "Old MRP", "New MRP", "Old Sale Price", "New Sale Price", "Old Stock", "Delivered Qty", "New Stock", "Notes"],
           [(c.product.row, c.product.sku, c.product.name, ", ".join(map(str, c.farmer_rows)), " | ".join(c.farmer_names),
             c.method, c.score, c.old_mrp, c.new_mrp, c.old_sale, c.new_sale, c.old_stock, c.qty, c.new_stock, "; ".join(c.notes))
            for c in res.changes],
           {3: 32, 5: 32, 15: 40})

    _sheet(wb, "Manual Review",
           ["Farmer Row", "Farmer Product", "Why flagged", "Farmer MRP", "Farmer Sale Price", "Farmer Delivered Qty",
            "Candidate 1", "Candidate 2", "Candidate 3", "Decision (catalogue product name, row number, or SKIP)"],
           [(r.farmer.row, r.farmer.name, r.reason, r.farmer.mrp, r.farmer.sale, r.farmer.qty,
             *[_cand(r.candidates[i]) if i < len(r.candidates) else "" for i in range(3)], "")
            for r in review],
           {2: 30, 3: 44, 7: 46, 8: 46, 9: 46, 10: 40}, input_col=10)

    _sheet(wb, "Unmatched Farmer Items",
           ["Farmer Row", "Farmer Product", "Farmer MRP", "Farmer Sale Price", "Farmer Delivered Qty", "Reason", "Closest catalogue item"],
           [(r.farmer.row, r.farmer.name, r.farmer.mrp, r.farmer.sale, r.farmer.qty, r.reason,
             _cand(r.candidates[0]) if r.candidates else "") for r in unmatched],
           {2: 32, 6: 40, 7: 50})

    _sheet(wb, "Products Not In Extract",
           ["Product Row", "SKU", "Product Name", "MRP", "Sale Price", "Stock"],
           [(p.row, p.sku, p.name, p.mrp_raw, p.sale_raw, p.stock_raw) for p in res.untouched], {3: 36})

    ws = _sheet(wb, "Data Issues",
                ["Severity", "Source", "Sheet", "Row", "Field", "Message", "Original value"],
                [(i.severity, i.source, i.sheet, i.row, i.field, i.message, "" if i.value is None else str(i.value))
                 for i in sorted(res.issues, key=lambda x: ({"error": 0, "warning": 1, "info": 2}[x.severity], x.source, x.row or 0))],
                {6: 70, 7: 24})
    for row in ws.iter_rows(min_row=2, max_col=1):
        row[0].fill = PatternFill("solid", fgColor=SEV_FILL.get(row[0].value, "FFFFFF"))

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path
