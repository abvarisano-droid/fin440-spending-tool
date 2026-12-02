"""Strict amount shapes: only well-formed money cells parse, everything else is NaN."""

import math

import pandas as pd
import pytest

from core import ingest


def _num(*cells, **kw):
    return ingest.to_number(pd.Series(list(cells), name="Amount"), **kw).tolist()


BAD = ["0x10", "1e5", "12-34", "12abc34", "A1B2", "12.34.56", "1,23,4.56", "1..5", "--5",
       "(12.50", "=1+2", "$$5", "5 USD EUR", "12.5.0", "5-5"]


@pytest.mark.parametrize("cell", BAD)
def test_bad_cells_are_nan(cell):
    assert math.isnan(_num(cell)[0])


@pytest.mark.parametrize("cell,want", [
    ("$1,234.56", 1234.56),
    ("-12.00", -12.0),
    ("(45.00)", -45.0),
    ("12.5", 12.5),
    ("$3.00", 3.0),
    ("25", 25.0),
    ("USD 12.50", 12.5),
    ("12.50 CR", -12.5),
    ("1234.56-", -1234.56),
    ("+7.25", 7.25),
    ("1,000", 1000.0),
])
def test_good_cells_parse(cell, want):
    assert _num(cell) == [want]


def test_comma_style_column_checks_grouping():
    got = _num("12,50", "1.234,56", "1,23,4", "1,2,3")
    assert got[:2] == [12.5, 1234.56]
    assert math.isnan(got[2]) and math.isnan(got[3])


def test_end_to_end_bad_rows_are_reported_unreadable():
    good = [("2026-01-02", "Coffee", "-3.50"), ("2026-01-03", "Books", "-$1,234.56")]
    rows = good + [(f"2026-02-{i + 1:02d}", f"Item {i}", b) for i, b in enumerate(BAD)]
    df = pd.DataFrame(rows, columns=["Date", "Description", "Amount"])
    m = ingest.detect_columns(df)
    rep = ingest.skip_report(df, m, True)
    assert rep["unreadable amount"]["count"] == len(BAD)
    tx = ingest.normalize(df, m, True)
    assert sorted(tx["amount"].round(2).tolist()) == [3.5, 1234.56]
