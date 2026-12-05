# Author: Manoj R (https://github.com/Manoj-R27)
# Copyright (c) 2026 Manoj R. Submitted for evaluation; all rights reserved.
"""Configuration loading: built-in defaults merged with an optional user YAML file."""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Optional

import yaml

DEFAULT_PATH = Path(__file__).with_name("default_config.yaml")


class ConfigError(Exception):
    """Raised for unusable configuration or input files (reported without a traceback)."""


def _merge(base: dict, over: dict) -> dict:
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = value
    return base


def load_config(path: Optional[str | Path] = None) -> dict:
    with open(DEFAULT_PATH, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    if path:
        p = Path(path)
        if not p.exists():
            raise ConfigError(f"Config file not found: {p}")
        with open(p, encoding="utf-8") as fh:
            user = yaml.safe_load(fh) or {}
        if not isinstance(user, dict):
            raise ConfigError("Config file must contain a YAML mapping at the top level.")
        cfg = _merge(copy.deepcopy(cfg), user)
    _validate(cfg)
    return cfg


def _validate(cfg: dict) -> None:
    m = cfg["matching"]
    for k in ("auto_threshold", "review_threshold", "min_margin", "clear_winner_score", "clear_winner_margin"):
        if not isinstance(m[k], (int, float)) or not 0 <= m[k] <= 100:
            raise ConfigError(f"matching.{k} must be a number between 0 and 100 (got {m[k]!r}).")
    if m["review_threshold"] > m["auto_threshold"]:
        raise ConfigError("matching.review_threshold cannot be higher than matching.auto_threshold.")
    if cfg["behavior"]["price_conflict"] not in ("last", "first", "max", "min"):
        raise ConfigError("behavior.price_conflict must be one of: last, first, max, min.")
