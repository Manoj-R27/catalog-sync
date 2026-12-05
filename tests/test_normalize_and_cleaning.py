# Author: Manoj R (https://github.com/Manoj-R27)
# Copyright (c) 2026 Manoj R. Submitted for evaluation; all rights reserved.
import pytest

from catalog_sync.cleaning import parse_number
from catalog_sync.config import load_config
from catalog_sync.normalize import Normalizer


@pytest.fixture(scope="module")
def norm():
    m = load_config()["matching"]
    return Normalizer(m["stopwords"], m["synonyms"])


@pytest.mark.parametrize("a,b", [
    ("Tomatoes (Fresh) - 500gm", "tomato 0.5 kg"),
    ("Red Onions 1kg", "Onion Red 1 KG"),
    ("Tamatar 500 g", "Tomato 500g"),
    ("A2 Cow Milk 1 Ltr", "milk a2 cow 1000 ml"),
    ("Okra (Ladyfinger) 250g", "Lady Finger 250 g"),
    ("Banana Robusta Dozen", "Banana Robusta 1 dozen"),
    ("1/2 kg Potato", "Aloo 500 g"),
])
def test_equivalent_names_share_a_key(norm, a, b):
    assert norm(a).key == norm(b).key


def test_different_pack_sizes_have_different_keys(norm):
    assert norm("Tomato 500 g").text == norm("Tomato 1 kg").text
    assert norm("Tomato 500 g").key != norm("Tomato 1 kg").key


def test_unit_column_is_used_only_when_it_has_a_number(norm):
    assert norm("Tomato", "500 g").size.canonical == "500g"
    assert norm("Tomato", "kg").size is None


@pytest.mark.parametrize("raw,value,status", [
    (12, 12.0, "ok"), (12.5, 12.5, "ok"), ("45", 45.0, "ok"),
    ("₹ 1,200", 1200.0, "cleaned"), ("Rs. 45.50", 45.5, "cleaned"), ("12,5", 12.5, "cleaned"),
    ("8 kg", 8.0, "cleaned"), (None, None, "blank"), ("", None, "blank"), ("N/A", None, "blank"),
    ("-", None, "blank"), ("five", None, "invalid"), (True, None, "invalid"), (float("nan"), None, "blank"),
])
def test_parse_number(raw, value, status):
    p = parse_number(raw)
    assert (p.value, p.status) == (value, status)
