# catalog-sync

**Author:** Manoj R - https://github.com/Manoj-R27
Copyright (c) 2026 Manoj R. Submitted for evaluation; all rights reserved.

Updates a product-catalogue Excel file from a farmer delivery extract.

| Field | Rule |
|---|---|
| Sale Price | overwritten with the farmer's value |
| MRP | overwritten with the farmer's value |
| Stock Quantity | **existing stock + delivered quantity** |
| everything else | untouched (verified after every run) |

Names rarely agree between the two files, so the tool matches products with a normaliser plus a guarded fuzzy matcher, and **sends anything it is not sure about to a human instead of guessing**. A wrong stock update is worse than a skipped one.

## Quick start

```bash
pip install -r requirements.txt

# 1. try it on the synthetic demo data (no real data in this repo)
python examples/generate_sample_data.py examples
python -m catalog_sync --product examples/sample_product.xlsx --farmer examples/sample_farmer_extract.xlsx --out-dir output

# 2. real run
python -m catalog_sync --product Product.xlsx --farmer FarmerExtract.xlsx --out-dir output
```

Outputs in `output/`: `<name>_updated.xlsx`, `Reconciliation_Report.xlsx`, `run.log`.
Add `--dry-run` to see the report without writing the workbook. See `examples/sample_output/` for a finished demo run.

### First time with new files: check column detection

```bash
python -m catalog_sync --inspect --product Product.xlsx --farmer FarmerExtract.xlsx
```
Prints the sheet, header row and which column was mapped to each field (or the first rows of the file if detection fails), then exits without changing anything. Fix mismatches by adding the real header names to your config.

### Reviewing flagged rows (the only manual step)

1. Open `Reconciliation_Report.xlsx` -> **Manual Review**. Each row lists the top 3 candidates with scores.
2. In the yellow **Decision** column type the correct catalogue product name (or its row number, or `SKIP`).
3. Re-run on the **original** product file: `--mappings output/Reconciliation_Report.xlsx`.
   Decisions are applied as manual matches; the rest of the run is unchanged. A CSV (`farmer name,product`) also works, so decisions can be kept and reused for every future extract.

## Report sheets

`Summary` · `Applied Changes` (old -> new for every cell touched) · `Manual Review` (ambiguous) · `Unmatched Farmer Items` (additional products not in the catalogue) · `Products Not In Extract` · `Data Issues` (every cleaned, skipped or suspicious value, with row numbers).

## Results on the assignment data

- Dry run: 9 farmer rows; 2 auto-matched; 3 manual review; 4 unmatched; 0 data issues.
- Real run: 9 farmer rows; 2 auto-matched; 3 manual review; 4 unmatched; 2 products updated; integrity PASS.

## Assumptions and notes

- Delivered Quantity is added to Stock exactly as given; no unit conversion is applied. Where the farmer unit (kg, bundle) differs from the catalogue pack, a conversion rule would be needed.
- The catalogue stores variant/pack text in a separate (Devanagari) column; the optional name_extra setting appends it before normalisation so the pack-size check can protect against wrong matches.
- Ambiguous items are never auto-applied; they are listed in the Manual Review sheet.

## How matching works

Each farmer row goes through these tiers; the first that gives a safe answer wins.

1. **Reviewer decision** (`--mappings`) - always trusted.
2. **SKU / ID** if both files have an id column.
3. **Exact key** after normalisation: lower-case, accents and punctuation removed, plurals stripped (`tomatoes`->`tomato`), filler words dropped (`fresh`, `pack`...), local-language synonyms mapped (`tamatar`->`tomato`, `lady finger`->`okra`), words **sorted** (so `Red Onion` == `Onion Red`), and the pack size parsed out and converted to a base unit (`0.5 kg` == `500gm`, `1 Ltr` == `1000 ml`, `dozen` == 12 pcs).
4. **Fuzzy match** (RapidFuzz) on the normalised name, scored as 0.6 x token-sort + 0.4 x token-set similarity so a mere subset ("Tomato" vs "Cherry Tomato") does not score 100.

Safety rules applied to the fuzzy tier:

* **Pack size is a hard guard.** `Capsicum 1 kg` is never auto-matched to `Capsicum 500 g`; it goes to review with the reason stated.
* If the size appears on only one side (`Milk` vs `Milk 500 ml` / `Milk 1 L`), it goes to review.
* Auto-update needs score >= 88 **and** a margin of >= 8 points over the runner-up (or score >= 80 with a margin >= 25). Near-twins like `Carrot Ooty` / `Carrot Orange` are therefore flagged, not guessed.
* Score < 65 -> reported as an additional / unmatched product.
* Duplicate catalogue entries for the same key are flagged; so is a name that maps to a different product than the reviewer chose.

All thresholds, column names and synonyms live in `catalog_sync/default_config.yaml`; override only what you need in your own file (`config.example.yaml`).

## Data handling

* **Columns are found by header name** (many aliases accepted, header row auto-detected, title rows above the table are fine). If your headers differ, add them in the config - no code changes.
* Prices like `₹ 1,200`, `Rs. 45`, `12,5` and quantities like `8 kg` are cleaned (logged as *info*). Text, negative or zero prices, and negative quantities are **ignored and logged**, never written.
* Blank farmer price -> the old value is kept. Blank quantity -> stock unchanged. Blank catalogue stock -> treated as 0. Non-numeric catalogue stock (`check store`) or a formula in the stock cell -> **not overwritten**, logged.
* Several farmer rows for one product: quantities are summed; for price the rule `behavior.price_conflict` (default `last`) is used and the conflict is logged.
* Sale price above MRP after the update is flagged (still applied).
* Only the three target cells are written (`openpyxl`, by cell). Formatting, formulas, other columns and other sheets stay as they are. After saving, the tool **re-reads the output and compares every other cell with the original**; any difference aborts with exit code 4.

## Safety and reuse

* **Idempotency guard** - applying the same extract twice would double the stock. A fingerprint of each applied extract is stored in the output workbook's document properties (not in any cell); a repeat run is refused (exit 3) unless `--force`.
* **Archive guard** - files that expand beyond 500 MB or with an absurd compression ratio are refused before opening (zip-bomb protection).
* Clear errors with exit codes: `0` ok, `2` bad input/config, `3` already applied, `4` integrity failure. `run.log` is written every run.
* `run_sync.sh` and the `Dockerfile` make it cron/VPS-friendly. Example: `0 7 * * * /opt/catalog-sync/run_sync.sh /data/Product.xlsx /data/Farmer.xlsx`.

## Tests

```bash
python -m pytest -q      # 41 tests: normaliser, number cleaning, matcher rules, end-to-end, review round trip, guards
```

## Tools

Python 3.10+, `openpyxl` (cell-level Excel editing), `RapidFuzz` (fuzzy scoring), `PyYAML` (config), `pandas` (only for legacy `.xls`/`.csv` farmer files), `pytest`.

AI tools were used during development, as permitted by the assignment brief.

## Limitations

* The product file must be `.xlsx`/`.xlsm` (convert `.xls` first). `openpyxl` cannot preserve charts, slicers, shapes or threaded comments; the tool warns in *Data Issues* when the workbook contains them.
* Matching is lexical, not semantic: it will not know that two unrelated words mean the same thing unless you add a synonym. Unknown pairs go to review rather than being guessed.
* Never commit real business data; `.gitignore` excludes spreadsheets except the synthetic demo files.
