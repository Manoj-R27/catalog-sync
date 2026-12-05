# Author: Manoj R (https://github.com/Manoj-R27)
# Copyright (c) 2026 Manoj R. Submitted for evaluation; all rights reserved.
import shutil
from pathlib import Path

import pytest
from openpyxl import load_workbook

from catalog_sync.cli import main
from catalog_sync.config import ConfigError, load_config
from catalog_sync.engine import AlreadyApplied, run_sync
from generate_sample_data import make_farmer, make_product


@pytest.fixture()
def files(tmp_path):
    return make_product(tmp_path / "product.xlsx"), make_farmer(tmp_path / "farmer.xlsx"), tmp_path / "out"


def stock_by_sku(path):
    ws = load_workbook(path)["Products"]
    return {r[0]: r for r in ws.iter_rows(min_row=2, values_only=True)}


def test_values_updated_and_everything_else_preserved(files):
    product, farmer, out = files
    res = run_sync(load_config(), product, farmer, out)
    assert res.integrity.startswith("PASS")
    before, after = stock_by_sku(product), stock_by_sku(res.output_path)

    # SKU: (MRP, Sale, Stock)  -> overwritten / overwritten / old + delivered
    assert after["G001"][3:6] == (42, 34, 50)                    # Tomato 500 g: 20 + 30
    assert after["G004"][3:6] == (52, 42, 60)                    # "Aloo 1 kg" synonym, "₹ 42" text price, "25" text qty
    assert after["G019"][3:6] == (166, 152, 35)                  # duplicate farmer rows: last price, qty 10 (-5 ignored)
    assert after["G016"][3:6] == (90, 84, 14)                    # blank farmer MRP keeps old MRP
    assert after["G008"][5] == 10                                # blank catalogue stock treated as 0
    assert after["G010"][5] == "check store"                     # non-numeric stock never overwritten
    assert after["G006"][5] == 12                                # delivered 0 -> unchanged
    assert after["G023"][5] == 21                                # "8 kg" -> 8

    # untouched rows and every non-target column are byte-for-byte identical
    for sku in ("G007", "G013", "G024"):
        assert after[sku] == before[sku]
    for sku, row in before.items():
        assert row[:3] == after[sku][:3] and row[6:] == after[sku][6:]   # SKU/Name/Category, Margin formula, Notes
    assert load_workbook(res.output_path)["Lookups"]["B3"].value == 5


def test_review_and_unmatched_are_reported_not_applied(files):
    product, farmer, out = files
    res = run_sync(load_config(), product, farmer, out)
    review = {r.farmer.name for r in res.results if r.status == "review"}
    unmatched = {r.farmer.name for r in res.results if r.status == "unmatched"}
    assert {"Capsicum Green 1 kg", "Milk A2 Cow", "Carrot 500 g", "Garlic Organic 250 g"} <= review
    assert unmatched == {"Dragon Fruit 1 kg", "Kale 250 g"}
    after = stock_by_sku(res.output_path)
    assert after["G007"][5] == 6 and after["G013"][5] == 50        # not touched


def test_same_extract_cannot_be_applied_twice(files):
    product, farmer, out = files
    first = run_sync(load_config(), product, farmer, out)
    with pytest.raises(AlreadyApplied):
        run_sync(load_config(), first.output_path, farmer, out / "again")
    run_sync(load_config(), first.output_path, farmer, out / "forced", force=True)   # explicit override works


def test_dry_run_writes_no_workbook(files):
    product, farmer, out = files
    res = run_sync(load_config(), product, farmer, out, dry_run=True)
    assert res.output_path is None and not list(out.glob("*.xlsx"))
    assert res.changes


def test_manual_review_round_trip(files):
    product, farmer, out = files
    assert main(["--product", str(product), "--farmer", str(farmer), "--out-dir", str(out), "--dry-run"]) == 0
    report = out / "Reconciliation_Report.xlsx"
    wb = load_workbook(report)
    ws = wb["Manual Review"]
    decisions = {"Carrot 500 g": "Carrot Ooty 500 g", "Capsicum Green 1 kg": "SKIP"}
    for row in ws.iter_rows(min_row=2):
        if row[1].value in decisions:
            row[9].value = decisions[row[1].value]
    wb.save(report)

    out2 = out / "round2"
    assert main(["--product", str(product), "--farmer", str(farmer), "--out-dir", str(out2), "--mappings", str(report)]) == 0
    after = stock_by_sku(out2 / "product_updated.xlsx")
    assert after["G021"][5] == 26                                  # Carrot Ooty: 16 + 10
    assert after["G007"][5] == 6                                   # capsicum skipped
    assert after["G022"][5] == 14                                  # the other carrot untouched


def test_missing_columns_give_a_clear_error(tmp_path):
    from openpyxl import Workbook
    wb = Workbook(); wb.active.append(["Foo", "Bar"]); wb.save(tmp_path / "bad.xlsx")
    good = make_farmer(tmp_path / "farmer.xlsx")
    with pytest.raises(ConfigError, match="could not find the required columns"):
        run_sync(load_config(), tmp_path / "bad.xlsx", good, tmp_path / "o")
    assert main(["--product", str(tmp_path / "bad.xlsx"), "--farmer", str(good), "--out-dir", str(tmp_path / "o")]) == 2


def test_custom_column_names_via_config(tmp_path):
    from openpyxl import Workbook
    import yaml
    p = Workbook(); ws = p.active
    ws.append(["Item Title", "Maximum Price", "Selling Rate", "On Hand"]); ws.append(["Tomato 500 g", 40, 30, 10]); p.save(tmp_path / "p.xlsx")
    f = Workbook(); ws = f.active
    ws.append(["Produce", "New MRP", "New Sale", "Qty In"]); ws.append(["Tomatoes 500g", 45, 35, 5]); f.save(tmp_path / "f.xlsx")
    cfgfile = tmp_path / "c.yaml"
    cfgfile.write_text(yaml.safe_dump({
        "product_file": {"columns": {"name": ["Item Title"], "mrp": ["Maximum Price"], "sale_price": ["Selling Rate"], "stock": ["On Hand"]}},
        "farmer_file": {"columns": {"name": ["Produce"], "mrp": ["New MRP"], "sale_price": ["New Sale"], "delivered_qty": ["Qty In"]}},
    }))
    res = run_sync(load_config(cfgfile), tmp_path / "p.xlsx", tmp_path / "f.xlsx", tmp_path / "o")
    row = [c.value for c in load_workbook(res.output_path).active[2]]
    assert row == ["Tomato 500 g", 45, 35, 15]


def test_extra_product_name_column_contributes_to_pack_size_guard(tmp_path):
    from openpyxl import Workbook
    import yaml

    product = Workbook()
    ws = product.active
    ws.append(["Parent Name", "Variant", "Sale Price", "MRP", "Stock", "Unit"])
    ws.append(["Test Item", "500 g", None, None, None, "g"])
    product_path = tmp_path / "product.xlsx"
    product.save(product_path)

    farmer = Workbook()
    ws = farmer.active
    ws.append(["Product", "Sale", "Retail", "Delivered", "Unit"])
    ws.append(["Test Item 1 kg", None, None, None, "kg"])
    farmer_path = tmp_path / "farmer.xlsx"
    farmer.save(farmer_path)

    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.safe_dump({
        "product_file": {"columns": {
            "name": ["Parent Name"], "name_extra": ["Variant"], "sale_price": ["Sale Price"],
            "mrp": ["MRP"], "stock": ["Stock"], "unit": ["Unit"],
        }},
        "farmer_file": {"columns": {
            "name": ["Product"], "sale_price": ["Sale"], "mrp": ["Retail"],
            "delivered_qty": ["Delivered"], "unit": ["Unit"],
        }},
    }))

    res = run_sync(load_config(config_path), product_path, farmer_path, tmp_path / "out", dry_run=True)

    assert res.results[0].status == "review"
    assert "pack size differs" in res.results[0].reason
    assert res.results[0].candidates[0].size_status == "mismatch"


def test_zip_bomb_guard(tmp_path):
    import zipfile
    from catalog_sync.tables import check_archive_safety
    bomb = tmp_path / "bomb.xlsx"
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/big.xml", "0" * 50_000_000)
    with pytest.raises(ConfigError, match="compression ratio"):
        check_archive_safety(bomb, 500, 200)


def test_inspect_reports_detected_columns(files, capsys, tmp_path):
    product, farmer, _ = files
    assert main(["--inspect", "--product", str(product), "--farmer", str(farmer)]) == 0
    out = capsys.readouterr().out
    assert "header on row 3" in out and "delivered_qty" in out and "Delivered Quantity" in out
    from openpyxl import Workbook
    wb = Workbook(); wb.active.append(["Foo", "Bar"]); wb.save(tmp_path / "bad.xlsx")
    assert main(["--inspect", "--product", str(tmp_path / "bad.xlsx"), "--farmer", str(farmer)]) == 2
    assert "PROBLEM" in capsys.readouterr().out
