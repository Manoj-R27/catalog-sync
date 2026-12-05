# Author: Manoj R (https://github.com/Manoj-R27)
# Copyright (c) 2026 Manoj R. Submitted for evaluation; all rights reserved.
"""Creates synthetic demo inputs (no real business data) that exercise every edge case."""
from __future__ import annotations

import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

# (SKU, name, category, MRP, sale, stock)
PRODUCTS = [
    ("G001", "Tomato 500 g", "Vegetables", 40, 32, 20),
    ("G002", "Tomato 1 kg", "Vegetables", 75, 60, 15),
    ("G003", "Onion Red 1 kg", "Vegetables", 55, 45, 40),
    ("G004", "Potato 1 kg", "Vegetables", 50, 40, 35),
    ("G005", "Lady Finger 250 g", "Vegetables", 30, 25, 8),
    ("G006", "Green Chilli 100 g", "Vegetables", 15, 12, 12),
    ("G007", "Capsicum Green 500 g", "Vegetables", 60, 48, 6),
    ("G008", "Brinjal Purple 500 g", "Vegetables", 35, 28, None),      # blank stock
    ("G009", "Spinach Bunch", "Leafy", 20, 15, 10),
    ("G010", "Coriander Leaves Bunch", "Leafy", 15, 10, "check store"),  # non-numeric stock
    ("G011", "Banana Robusta 1 dozen", "Fruits", 70, 58, 14),
    ("G012", "Mango Alphonso 1 kg", "Fruits", 320, 280, 5),
    ("G013", "A2 Cow Milk 500 ml", "Dairy", 40, 36, 50),
    ("G014", "A2 Cow Milk 1 L", "Dairy", 78, 70, 30),
    ("G015", "Curd 400 g", "Dairy", 45, 40, 22),
    ("G016", "Paneer 200 g", "Dairy", 90, 82, 9),
    ("G017", "Desi Ghee 500 ml", "Dairy", 420, 395, 7),
    ("G018", "Jaggery Powder 500 g", "Groceries", 85, 75, 18),
    ("G019", "Toor Dal 1 kg", "Groceries", 160, 148, 25),
    ("G020", "Basmati Rice 5 kg", "Groceries", 650, 599, 11),
    ("G021", "Carrot Ooty 500 g", "Vegetables", 45, 38, 16),
    ("G022", "Carrot Orange 500 g", "Vegetables", 40, 34, 14),         # near-twin of G021
    ("G023", "Cucumber 500 g", "Vegetables", 30, 24, 13),
    ("G024", "Garlic 250 g", "Vegetables", 60, 52, 17),
    ("G025", "Ginger 250 g", "Vegetables", 40, 34, 19),
]


def make_product(path: Path) -> Path:
    wb = Workbook()
    wb.properties.creator = "Manoj R"
    ws = wb.active
    ws.title = "Products"
    ws.append(["SKU", "Product Name", "Category", "MRP", "Sale Price", "Stock Quantity", "Margin %", "Notes"])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="2E7D32")
    for i, (sku, name, cat, mrp, sale, stock) in enumerate(PRODUCTS, start=2):
        ws.append([sku, name, cat, mrp, sale, stock, f"=(D{i}-E{i})/D{i}", "keep me" if i % 5 == 0 else None])
        ws.cell(i, 7).number_format = "0.0%"
        ws.cell(i, 4).number_format = '"₹"#,##0.00'
        ws.cell(i, 5).number_format = '"₹"#,##0.00'
    ws.column_dimensions["B"].width = 28
    ws.freeze_panes = "A2"
    ws2 = wb.create_sheet("Lookups")           # untouched second sheet
    ws2.append(["Category", "GST %"])
    ws2.append(["Vegetables", 0])
    ws2.append(["Dairy", 5])
    wb.save(path)
    return path


FARMER_ROWS = [
    # name, MRP, sale, delivered qty
    ("Tomatoes - 500gm", 42, 34, 30),                 # plural + unit spelling
    ("Tomato 1 Kg", 78, 63, 20),                      # exact after normalisation
    ("Red Onion 1kg", 58, 47, 50),                    # word order
    ("Aloo 1 kg", 52, "₹ 42", "25"),                  # synonym + currency text
    ("Okra (Ladyfinger) 250g", 32, 27, 10),           # synonym
    ("Green Chilli 100g", 16, 13, 0),                 # zero delivery
    ("Capsicum Green 1 kg", 118, 96, 12),             # size mismatch vs 500 g -> review
    ("Baingan Purple 500 g", 36, 29, 10),             # blank catalogue stock
    ("Palak bunch", 22, 16, 15),                      # synonym
    ("Coriander Leaves Bunch", 16, 11, 6),            # non-numeric catalogue stock
    ("Banana Robusta Dozen", 72, 60, 8),
    ("Alphonso Mango 1kg", 330, 290, 4),              # word order
    ("Milk A2 Cow", 80, 72, 20),                      # no size -> ambiguous (500 ml vs 1 L)
    ("A2 Cow Milk 1 Ltr", 80, 72, 12),                # exact after normalisation
    ("Dahi 400g", 46, 41, 10),                        # synonym
    ("Paneer 200 g", None, 84, 5),                    # blank MRP -> keep old MRP
    ("Ghee Desi 500 ml", 430, 405, "five"),           # invalid qty
    ("Jagery Powder 500g", 88, 77, 10),               # typo
    ("Toor Dal 1kg", 165, 150, -5),                   # negative qty
    ("Toor Dal 1 kg", 166, 152, 10),                  # duplicate hit on same product -> aggregated
    ("Basmati Rice 5kg", 640, 650, 3),                # sale price above MRP
    ("Carrot 500 g", 45, 38, 10),                     # ambiguous between two carrots
    ("Cucumber 500 g", 31, 25, "8 kg"),               # qty with unit text
    ("Garlic Organic 250 g", 65, 56, 5),              # extra word
    ("Dragon Fruit 1 kg", 250, 220, 6),               # not in catalogue
    ("Kale 250 g", 80, 70, 4),                        # not in catalogue
    (None, 10, 10, 10),                               # missing name
    ("Ginger 250 g", "n/a", "-", None),               # nothing usable
]


def make_farmer(path: Path) -> Path:
    wb = Workbook()
    wb.properties.creator = "Manoj R"
    ws = wb.active
    ws.title = "Extract"
    ws.append(["Farmer Extract - December delivery"])        # title row above the header
    ws.append([])
    ws.append(["Farmer Name", "Item", "Updated MRP", "Updated Sale Price", "Delivered Quantity"])
    for i, (name, mrp, sale, qty) in enumerate(FARMER_ROWS):
        ws.append([f"Farmer {i % 4 + 1}", name, mrp, sale, qty])
    wb.save(path)
    return path


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent
    out.mkdir(parents=True, exist_ok=True)
    print(make_product(out / "sample_product.xlsx"))
    print(make_farmer(out / "sample_farmer_extract.xlsx"))
