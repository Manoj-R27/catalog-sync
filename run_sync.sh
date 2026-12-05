#!/usr/bin/env bash
# Author: Manoj R (https://github.com/Manoj-R27)
# Copyright (c) 2026 Manoj R. Submitted for evaluation; all rights reserved.
# Unattended wrapper for cron / a VPS.  Usage: ./run_sync.sh product.xlsx farmer.xlsx [config.yaml]
# Exit codes: 0 ok | 2 bad input/config | 3 extract already applied | 4 integrity check failed
set -euo pipefail
cd "$(dirname "$0")"
STAMP=$(date +%Y%m%d_%H%M%S)
python3 -m catalog_sync --product "$1" --farmer "$2" ${3:+--config "$3"} --out-dir "output/$STAMP"
