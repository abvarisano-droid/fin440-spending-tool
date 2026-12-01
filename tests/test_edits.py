"""Ignore rows, rename and split categories: hand-built frames, expected values by hand."""
import pandas as pd
import pytest

from core import edits
from core.state import spending_only


def _tx():
    return pd.DataFrame({
        "date": pd.to_datetime(["2026-05-01", "2026-05-02", "2026-05-03", "2026-05-04", "2026-05-05"]),
        "description": ["NIKE", "TARGET", "TARGET", "KROGER", "CARD PAYMENT"],
        "amount": [50.0, 20.0, 30.0, 40.0, 500.0],
        "category": ["Shopping", "Shopping", "Shopping", "Groceries", "Transfers & Payments"],
        "discretionary": [True, True, True, False, False],
    })


def test_ignored_rows_leave_every_total():
    tx = edits.set_ignored(_tx(), pd.Series([True, False, False, False, False]))
    assert spending_only(tx)["amount"].sum() == 90.0          # 20 + 30 + 40, no Nike, no payment
    assert spending_only(tx, include_transfers=True)["amount"].sum() == 590.0
    assert spending_only(edits.ensure_columns(_tx()))["amount"].sum() == 140.0


def test_split_moves_only_the_picked_merchants():
    out, m = edits.split_category(_tx(), "Shopping", ["TARGET"], "Home", False, {})
    assert list(out["category"]) == ["Shopping", "Home", "Home", "Groceries", "Transfers & Payments"]
    assert list(out["discretionary"]) == [True, False, False, False, False]   # Home marked a need
    assert m == {"Home": False}
    assert edits.want_categories(out) == ["Shopping"]


def test_split_into_a_want_counts_as_wants():
    out, m = edits.split_category(_tx(), "Shopping", ["NIKE"], "  Clothing ", True, {})
    assert m == {"Clothing": True}
    assert out.loc[out["discretionary"], "amount"].sum() == 100.0            # unchanged total of wants
    assert edits.want_categories(out) == ["Shopping", "Clothing"]             # built-ins first


@pytest.mark.parametrize("name, merchants, msg", [
    ("", ["NIKE"], "Type a category name"),
    ("shopping", ["NIKE"], "already exists"),
    ("Transfers & Payments", ["NIKE"], "reserved"),
    ("x" * 31, ["NIKE"], "30 characters"),
    ("Clothing", [], "at least one merchant"),
    ("Clothing", ["KROGER"], "None of those merchants"),
])
def test_split_rejects_bad_input(name, merchants, msg):
    with pytest.raises(ValueError, match=msg):
        edits.split_category(_tx(), "Shopping", merchants, name, True, {})


def test_rename_keeps_the_want_flag():
    out, m = edits.rename_category(_tx(), "Shopping", "Retail", {})
    assert set(out["category"]) == {"Retail", "Groceries", "Transfers & Payments"}
    assert m == {"Retail": True}
    assert out.loc[out["category"] == "Retail", "discretionary"].all()


def test_rename_onto_existing_merges_and_takes_its_flag():
    out, m = edits.rename_category(_tx(), "Shopping", "Groceries", {})
    assert (out["category"] == "Groceries").sum() == 4
    assert not out["discretionary"].any()
    assert m == {}


def test_rename_onto_a_different_case_of_an_existing_category_merges():
    tx = _tx()
    tx.loc[1, "category"] = "Coffee"  # TARGET row becomes Coffee (custom, a want)
    out, m = edits.rename_category(tx, "Coffee", "dining", {"Coffee": True})
    assert set(out["category"]) == {"Dining", "Shopping", "Groceries", "Transfers & Payments"}
    assert (out["category"] == "Dining").sum() == 1
    assert "Coffee" not in m and "dining" not in m


def test_rename_to_a_new_case_of_the_same_name_is_a_plain_rename():
    tx = _tx()
    tx.loc[1, "category"] = "Coffee"
    out, m = edits.rename_category(tx, "Coffee", "COFFEE", {"Coffee": True})
    assert set(out["category"]) == {"COFFEE", "Shopping", "Groceries", "Transfers & Payments"}
    assert m == {"COFFEE": True}
    assert out.loc[out["category"] == "COFFEE", "discretionary"].all()


def test_rename_guards():
    with pytest.raises(ValueError, match="can't be renamed"):
        edits.rename_category(_tx(), "Transfers & Payments", "Bills", {})
    with pytest.raises(ValueError, match="same name"):
        edits.rename_category(_tx(), "Shopping", "Shopping", {})


def test_recategorize_uses_custom_flags():
    out = edits.recategorize(_tx(), pd.Series(["Clothing", "Home", "Shopping", "Groceries",
                                               "Transfers & Payments"]), {"Clothing": True, "Home": False})
    assert list(out["discretionary"]) == [True, False, True, False, False]
    assert edits.ordered_categories(out) == ["Transfers & Payments", "Groceries", "Shopping", "Clothing", "Home"]


def test_untick_a_want_keeps_it_as_spending():
    # untick the first TARGET row ($20): wants drop from 100 to 80, spending stays 640
    out = edits.set_wants(_tx(), pd.Series([True, False, True, False, False]), {})
    assert list(out["not_want"]) == [False, True, False, False, False]
    assert out.loc[out["discretionary"], "amount"].sum() == 80.0
    assert spending_only(out)["amount"].sum() == 140.0
    assert list(edits.unticked(out)) == [False, True, False, False, False]


def test_ticking_a_need_does_nothing():
    out = edits.set_wants(_tx(), pd.Series([True, True, True, True, False]), {})   # KROGER ticked
    assert not out["not_want"].any() and not out.loc[3, "discretionary"]


def test_untick_survives_a_rename_but_not_a_category_change_or_split():
    out = edits.set_wants(_tx(), pd.Series([False, True, True, False, False]), {})  # untick NIKE
    renamed, m = edits.rename_category(out, "Shopping", "Retail", {})
    assert not renamed.loc[0, "discretionary"] and renamed.loc[1, "discretionary"]
    moved = edits.recategorize(out, pd.Series(["Shopping", "Shopping", "Groceries", "Groceries",
                                               "Transfers & Payments"]), {})
    assert not moved.loc[0, "discretionary"]                 # same category: still unticked
    split, _ = edits.split_category(out, "Shopping", ["NIKE"], "Clothing", True, {})
    assert split.loc[0, "discretionary"] and not split.loc[0, "not_want"]   # moved: takes Clothing's flag
