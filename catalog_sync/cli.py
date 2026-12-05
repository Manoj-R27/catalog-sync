# Author: Manoj R (https://github.com/Manoj-R27)
# Copyright (c) 2026 Manoj R. Submitted for evaluation; all rights reserved.
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .config import ConfigError, load_config
from .engine import AlreadyApplied, IntegrityError, run_sync
from .report import write_report


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="catalog_sync", description="Update a product catalogue Excel file from a farmer delivery extract.")
    p.add_argument("--product", required=True, help="Product Excel (.xlsx/.xlsm) to update")
    p.add_argument("--farmer", required=True, help="Farmer extract (.xlsx/.xlsm/.xls/.csv)")
    p.add_argument("--config", help="Optional YAML overrides (column names, thresholds, synonyms)")
    p.add_argument("--out-dir", default="output", help="Where to write the updated workbook, report and log (default: output)")
    p.add_argument("--mappings", help="Reviewer decisions: a previous Reconciliation_Report.xlsx or a 2-column CSV")
    p.add_argument("--dry-run", action="store_true", help="Match and report only; do not write the updated workbook")
    p.add_argument("--force", action="store_true", help="Apply even if this farmer extract was already applied to the product file")
    p.add_argument("--inspect", action="store_true", help="Show how both files' columns are detected, then exit (changes nothing)")
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.inspect:
        from .inspect_files import inspect
        try:
            text, ok = inspect(load_config(args.config), Path(args.product), Path(args.farmer))
        except ConfigError as e:
            print(e)
            return 2
        print(text)
        return 0 if ok else 2
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(out_dir / "run.log", encoding="utf-8")])
    log = logging.getLogger("catalog_sync")
    try:
        cfg = load_config(args.config)
        res = run_sync(cfg, Path(args.product), Path(args.farmer), out_dir, args.mappings, args.dry_run, args.force)
        report = write_report(res, out_dir / cfg["output"]["report_name"])
    except ConfigError as e:
        log.error("%s", e)
        return 2
    except AlreadyApplied as e:
        log.error("%s", e)
        return 3
    except IntegrityError as e:
        log.error("Integrity check failed - output must not be used: %s", e)
        return 4

    matched = sum(r.status == "matched" for r in res.results)
    review = sum(r.status == "review" for r in res.results)
    other = len(res.results) - matched - review
    log.info("Farmer rows: %d | auto-matched: %d | manual review: %d | unmatched/ignored: %d", len(res.results), matched, review, other)
    log.info("Catalogue products updated: %d | integrity: %s", len(res.changes), res.integrity)
    if res.output_path:
        log.info("Updated workbook: %s", res.output_path)
    log.info("Report: %s", report)
    return 0
