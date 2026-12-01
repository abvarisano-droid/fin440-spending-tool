"""Bank category is a fallback for 'Other' rows only."""
import numpy as np
import pandas as pd

from core.categorize import ALL_CATEGORIES, BANK_CATEGORY_MAP, categorize, categorize_one


def test_keyword_beats_bank_label():
    assert categorize_one("STARBUCKS #123", "Shopping") == "Coffee"


def test_unknown_merchant_uses_bank_label():
    assert categorize_one("JOES PLACE 42", "Food & Drink") == "Dining"


def test_and_and_ampersand_both_map():
    assert categorize_one("ACME CO", "Bills and Utilities") == "Housing & Utilities"
    assert categorize_one("ACME CO", "  Bills  &  Utilities ") == "Housing & Utilities"


def test_unmapped_label_stays_other():
    assert categorize_one("ACME CO", "Fees & Adjustments") == "Other"
    assert categorize_one("ACME CO", "Mystery Label") == "Other"


def test_missing_label_stays_other():
    assert categorize_one("ACME CO", None) == "Other"
    assert categorize_one("ACME CO", "") == "Other"
    assert categorize_one("ACME CO", np.nan) == "Other"
    assert categorize_one("ACME CO") == "Other"


def test_categorize_without_bank_column():
    out = categorize(pd.DataFrame({"description": ["STARBUCKS", "ACME CO"]}))
    assert list(out["category"]) == ["Coffee", "Other"]


def test_categorize_with_bank_column():
    df = pd.DataFrame({"description": ["STARBUCKS", "JOES PLACE", "ACME CO"],
                       "bank_category": ["Shopping", "Restaurants", np.nan]})
    assert list(categorize(df)["category"]) == ["Coffee", "Dining", "Other"]


def test_map_values_valid():
    for v in BANK_CATEGORY_MAP.values():
        assert v in ALL_CATEGORIES and v != "Other"
