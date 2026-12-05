# Author: Manoj R (https://github.com/Manoj-R27)
# Copyright (c) 2026 Manoj R. Submitted for evaluation; all rights reserved.
import pytest

from catalog_sync.config import load_config
from catalog_sync.matcher import Matcher
from catalog_sync.models import FarmerRec, ProductRec
from catalog_sync.normalize import Normalizer

CFG = load_config()
NORM = Normalizer(CFG["matching"]["stopwords"], CFG["matching"]["synonyms"])


def products(*names):
    return [ProductRec(i + 2, n, None, NORM(n), 10, 8, 5) for i, n in enumerate(names)]


def farmer(name, row=2):
    return FarmerRec(row, name, None, NORM(name), 10.0, 12.0, 5.0)


def test_exact_after_normalisation():
    m = Matcher(products("Tomato 500 g", "Tomato 1 kg"), CFG, NORM)
    r = m.match(farmer("Tomatoes 1kg"))
    assert (r.status, r.method, r.product.name) == ("matched", "exact", "Tomato 1 kg")


def test_typo_is_matched_when_clear():
    m = Matcher(products("Jaggery Powder 500 g", "Toor Dal 1 kg", "Basmati Rice 5 kg"), CFG, NORM)
    r = m.match(farmer("Jagery Powder 500g"))
    assert r.status == "matched" and r.method == "fuzzy" and r.product.name.startswith("Jaggery")


def test_pack_size_mismatch_is_never_auto_matched():
    m = Matcher(products("Capsicum Green 500 g"), CFG, NORM)
    r = m.match(farmer("Capsicum Green 1 kg"))
    assert r.status == "review" and "pack size differs" in r.reason


def test_size_on_one_side_only_goes_to_review():
    m = Matcher(products("A2 Cow Milk 500 ml", "A2 Cow Milk 1 L"), CFG, NORM)
    r = m.match(farmer("Milk A2 Cow"))
    assert r.status == "review"
    assert len(r.candidates) == 2


def test_near_twins_are_flagged_as_ambiguous():
    m = Matcher(products("Carrot Ooty 500 g", "Carrot Orange 500 g"), CFG, NORM)
    r = m.match(farmer("Carrot 500 g"))
    assert r.status == "review"


def test_unknown_product_is_unmatched():
    m = Matcher(products("Tomato 500 g", "Onion 1 kg"), CFG, NORM)
    r = m.match(farmer("Dragon Fruit 1 kg"))
    assert r.status == "unmatched"


def test_duplicate_catalogue_entries_are_flagged():
    m = Matcher(products("Tomato 500 g", "Tomato 500 g"), CFG, NORM)
    r = m.match(farmer("Tomato 500g"))
    assert r.status == "review" and "duplicate" in r.reason


def test_manual_decision_by_name_row_and_skip():
    m = Matcher(products("Carrot Ooty 500 g", "Carrot Orange 500 g"), CFG, NORM)
    f = farmer("Carrot 500 g")
    assert m.match(f, {f.norm.key: "Carrot Orange 500 g"}).product.row == 3
    assert m.match(f, {f.norm.key: "2"}).product.row == 2
    assert m.match(f, {f.norm.key: "SKIP"}).status == "ignored"
    assert m.match(f, {f.norm.key: "No such product"}).status == "review"


def test_sku_match_wins_over_name():
    ps = products("Tomato 500 g", "Onion 1 kg")
    ps[1].sku = "X9"
    f = farmer("Totally different words")
    f.sku = "X9"
    r = Matcher(ps, CFG, NORM).match(f)
    assert r.status == "matched" and r.method == "id" and r.product.name == "Onion 1 kg"
