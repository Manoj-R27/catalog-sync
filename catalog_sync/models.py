# Author: Manoj R (https://github.com/Manoj-R27)
# Copyright (c) 2026 Manoj R. Submitted for evaluation; all rights reserved.
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from .normalize import NormName


@dataclass
class Issue:
    severity: str            # info | warning | error
    source: str              # product | farmer | system
    sheet: str
    row: Optional[int]
    field: str
    message: str
    value: Any = None


@dataclass
class ProductRec:
    row: int
    name: str
    sku: Optional[str]
    norm: NormName
    sale_raw: Any
    mrp_raw: Any
    stock_raw: Any


@dataclass
class FarmerRec:
    row: int
    name: str
    sku: Optional[str]
    norm: NormName
    sale: Optional[float]
    mrp: Optional[float]
    qty: Optional[float]


@dataclass
class Candidate:
    product: ProductRec
    score: float
    size_status: str         # match | none | partial | mismatch


@dataclass
class MatchResult:
    farmer: FarmerRec
    status: str              # matched | review | unmatched | ignored
    method: str = ""         # id | exact | fuzzy | manual
    product: Optional[ProductRec] = None
    score: Optional[float] = None
    margin: Optional[float] = None
    reason: str = ""
    candidates: list[Candidate] = field(default_factory=list)


@dataclass
class Change:
    product: ProductRec
    farmer_rows: list[int]
    farmer_names: list[str]
    method: str
    score: Optional[float]
    old_mrp: Any = None
    new_mrp: Optional[float] = None
    old_sale: Any = None
    new_sale: Optional[float] = None
    old_stock: Any = None
    qty: Optional[float] = None
    new_stock: Optional[float] = None
    notes: list[str] = field(default_factory=list)
