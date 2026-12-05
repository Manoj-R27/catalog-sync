# Author: Manoj R (https://github.com/Manoj-R27)
# Copyright (c) 2026 Manoj R. Submitted for evaluation; all rights reserved.
"""Tiered product matcher: manual mapping -> ID -> exact key -> guarded fuzzy match."""
from __future__ import annotations

from collections import defaultdict
from typing import Optional

from rapidfuzz import fuzz, process

from .models import Candidate, FarmerRec, MatchResult, ProductRec

_STATUS_RANK = {"match": 0, "none": 1, "partial": 2, "mismatch": 3}


def blended(a: str, b: str) -> float:
    """Typo/order tolerant similarity that does not give 100 to mere subsets."""
    return 0.6 * fuzz.token_sort_ratio(a, b) + 0.4 * fuzz.token_set_ratio(a, b)


def size_status(f, p) -> str:
    if f is None and p is None:
        return "none"
    if f is None or p is None:
        return "partial"
    return "match" if f.same_as(p) else "mismatch"


class Matcher:
    def __init__(self, products: list[ProductRec], cfg: dict, normalizer):
        self.cfg = cfg["matching"]
        self.normalizer = normalizer
        self.products = products
        self.by_row = {p.row: p for p in products}
        self.by_key: dict[str, list[ProductRec]] = defaultdict(list)
        self.by_text: dict[str, list[ProductRec]] = defaultdict(list)
        self.by_sku: dict[str, list[ProductRec]] = defaultdict(list)
        for p in products:
            self.by_key[p.norm.key].append(p)
            self.by_text[p.norm.text].append(p)
            if p.sku:
                self.by_sku[p.sku].append(p)
        self.texts = list(self.by_text)

    # ------------------------------------------------------------------ public
    def match(self, f: FarmerRec, manual: Optional[dict] = None) -> MatchResult:
        manual = manual or {}
        if f.norm.key in manual:
            return self._manual(f, manual[f.norm.key])

        if f.sku and f.sku in self.by_sku:
            hits = self.by_sku[f.sku]
            if len(hits) == 1:
                return MatchResult(f, "matched", "id", hits[0], 100.0, 100.0, f"SKU {f.sku}")
            return MatchResult(f, "review", "id", reason=f"SKU {f.sku} appears on {len(hits)} catalogue rows",
                               candidates=[Candidate(h, 100.0, "none") for h in hits[: self.cfg["top_candidates"]]])

        hits = self.by_key.get(f.norm.key)
        if hits:
            if len(hits) == 1:
                return MatchResult(f, "matched", "exact", hits[0], 100.0, 100.0, "identical after normalisation")
            rows = ", ".join(str(h.row) for h in hits[:5])
            return MatchResult(f, "review", "exact", reason=f"duplicate catalogue entries (rows {rows}) - cannot tell which to update",
                               candidates=[Candidate(h, 100.0, "match" if f.norm.size else "none") for h in hits[: self.cfg["top_candidates"]]])
        return self._fuzzy(f)

    # ------------------------------------------------------------------ manual
    def _manual(self, f: FarmerRec, decision: str) -> MatchResult:
        d = str(decision).strip()
        if d.lower() in ("skip", "ignore", "none", "no match"):
            return MatchResult(f, "ignored", "manual", reason="marked as skip by reviewer")
        p = None
        if d.replace(".0", "").isdigit():
            p = self.by_row.get(int(float(d)))
        if p is None:
            norm = self.normalizer(d)
            hits = self.by_key.get(norm.key) or ([x for x in self.by_text.get(norm.text, [])] if not norm.size else [])
            p = hits[0] if len(hits) == 1 else None
        if p is None:
            return MatchResult(f, "review", "manual", reason=f"reviewer decision {d!r} not found (or not unique) in catalogue")
        return MatchResult(f, "matched", "manual", p, 100.0, 100.0, "reviewer decision")

    # ------------------------------------------------------------------ fuzzy
    def _fuzzy(self, f: FarmerRec) -> MatchResult:
        c = self.cfg
        if not self.texts or not f.norm.text:
            return MatchResult(f, "unmatched", "fuzzy", reason="empty product name after cleaning")

        q = f.norm.text
        cutoff = max(c["review_threshold"] - 25, 0)
        short = {t for t, *_ in process.extract(q, self.texts, scorer=fuzz.token_sort_ratio, limit=20, score_cutoff=cutoff)}
        short |= {t for t, *_ in process.extract(q, self.texts, scorer=fuzz.token_set_ratio, limit=20, score_cutoff=cutoff)}

        cands: list[Candidate] = []
        for t in short:
            s = blended(q, t)
            for p in self.by_text[t]:
                cands.append(Candidate(p, round(s, 1), size_status(f.norm.size, p.norm.size)))
        cands.sort(key=lambda x: (-x.score, _STATUS_RANK[x.size_status], x.product.row))
        shown = cands[: c["top_candidates"]]
        if not cands or cands[0].score < c["review_threshold"]:
            return MatchResult(f, "unmatched", "fuzzy", score=cands[0].score if cands else None,
                               reason="no sufficiently similar product in catalogue", candidates=shown)

        eligible = [x for x in cands if x.size_status != "mismatch"]
        if not eligible:
            top = cands[0]
            fs = f.norm.size.canonical if f.norm.size else "?"
            ps = top.product.norm.size.canonical if top.product.norm.size else "?"
            return MatchResult(f, "review", "fuzzy", score=top.score,
                               reason=f"same-looking product but pack size differs (farmer {fs} vs catalogue {ps})", candidates=shown)

        top = eligible[0]
        runner = eligible[1].score if len(eligible) > 1 else 0.0
        margin = round(top.score - runner, 1)
        size_ok = top.size_status in ("match", "none") or (top.size_status == "partial" and c["allow_auto_when_size_on_one_side"])

        if size_ok and top.score >= c["auto_threshold"] and margin >= c["min_margin"]:
            return MatchResult(f, "matched", "fuzzy", top.product, top.score, margin,
                               f"fuzzy score {top.score}, margin {margin}", shown)
        if size_ok and top.score >= c["clear_winner_score"] and margin >= c["clear_winner_margin"]:
            return MatchResult(f, "matched", "fuzzy", top.product, top.score, margin,
                               f"clear winner: score {top.score}, margin {margin}", shown)

        if top.size_status == "partial" and not size_ok:
            why = "pack size is given on only one side"
        elif margin < c["min_margin"] and top.score >= c["auto_threshold"]:
            why = f"ambiguous: runner-up is only {margin} points behind"
        else:
            why = f"score {top.score} is below the auto-update threshold ({c['auto_threshold']})"
        return MatchResult(f, "review", "fuzzy", top.product, top.score, margin, why, shown)
