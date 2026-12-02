"""Strict amount shapes: only well-formed money cells parse, everything else is NaN."""

import math
import time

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


# space (regular, no-break, narrow no-break) as a thousands separator, only in correct groups
@pytest.mark.parametrize("cell,want", [
    ("1 234,56", 1234.56),
    ("1 234,56", 1234.56),
    ("1 234,56", 1234.56),
    ("1 234.56", 1234.56),
    ("1 234 567,89", 1234567.89),
    ("$1 234.56", 1234.56),
    ("-1 234,56", -1234.56),
    ("USD 12.50", 12.5),
    ("- 5", -5.0),
    ("1 234", 1234.0),
])
def test_space_thousands_single_cell(cell, want):
    assert _num(cell)[0] == pytest.approx(want)


@pytest.mark.parametrize("cell,want", [
    ("1 234,56", 1234.56),
    ("1 234,56", 1234.56),
    ("1 234,56", 1234.56),
    ("1 234 567,89", 1234567.89),
    ("-1 234,56", -1234.56),
])
def test_space_thousands_in_comma_column(cell, want):
    got = _num(cell, "5,00", strict=True)
    assert got[0] == pytest.approx(want)
    assert got[1] == pytest.approx(5.0)


@pytest.mark.parametrize("cell", ["1 23 4,56", "12 34", "1  234,56", "1 2345,56", "1 234 56",
                                  "1 234 5", "12 3456"])
def test_bad_space_cells_are_nan(cell):
    assert math.isnan(_num(cell)[0])
    assert math.isnan(_num(cell, "5,00")[0])


@pytest.mark.parametrize("cell,want", [
    ("12.50 DR", 12.5),
    ("12.50DR", 12.5),
    ("12.50 dr", 12.5),
    ("12.50 Dr", 12.5),
    ("-12.50 DR", -12.5),
    ("(12.50) DR", -12.5),
    ("12.50 CR", -12.5),
])
def test_trailing_dr(cell, want):
    assert _num(cell)[0] == pytest.approx(want)


@pytest.mark.parametrize("cell", ["12.50 CR DR", "12.50 DR CR", "12.50DRXY", "DR 12.50", "12.50*"])
def test_bad_dr_cells_are_nan(cell):
    assert math.isnan(_num(cell)[0])


# apostrophe (ASCII or U+2019) as thousands mark, only in correct groups
@pytest.mark.parametrize("cell,want", [
    ("1'234.56", 1234.56),
    ("CHF 1'234.50", 1234.5),
    ("1'234'567.00", 1234567.0),
    ("1’234.56", 1234.56),
    ("-1'234.56", -1234.56),
    ("'1'234.56'", 1234.56),
])
def test_apostrophe_thousands(cell, want):
    assert _num(cell, "12.50")[0] == pytest.approx(want)


@pytest.mark.parametrize("cell", ["1'23'4.56", "12'34", "1''234.56", "1'2345.00", "1'234.56'", "'1'234"])
def test_bad_apostrophe_cells_are_nan(cell):
    assert math.isnan(_num(cell, "12.50")[0])


# multi-character currency markers
@pytest.mark.parametrize("cell,want", [
    ("US$12.50", 12.5), ("C$12.50", 12.5), ("CA$5", 5.0), ("R$ 10.00", 10.0), ("A$3.00", 3.0),
    ("NZ$4.00", 4.0), ("HK$7.00", 7.0), ("kr 12.50", 12.5), ("12.50 kr", 12.5), ("12.50 KR", 12.5),
    ("Rs. 500", 500.0), ("Rs 500", 500.0), ("Rs.500", 500.0), ("500 Rs.", 500.0),
    ("-Rs. 500", -500.0), ("12.50 US$", 12.5),
    # an ISO code written next to its symbol (CAD$, USD$) is one clear marker, so USD$5 reads as 5.
    # It moved here from the unreadable list when ISO code plus $ became accepted.
    ("USD$5", 5.0), ("CAD$ 5", 5.0),
])
def test_multi_char_markers(cell, want):
    assert _num(cell, "12.50")[0] == pytest.approx(want)


@pytest.mark.parametrize("cell", ["$US$5", "ABC$", "Rs..5", "Rs.", "kr kr 5", "XY 5", "€12,50"])
def test_bad_multi_char_markers_are_nan(cell):
    assert math.isnan(_num(cell, "12.50")[0])


# dotted local words (kr., Rs.) read as their number, whatever the case of the word
@pytest.mark.parametrize("cell,want", [
    ("kr. 5", 5.0), ("5 kr.", 5.0), ("KR. 5", 5.0), ("5 KR.", 5.0),
    ("Rs. 500", 500.0), ("500 Rs.", 500.0), ("RS. 500", 500.0), ("500 rs.", 500.0),
    ("kr. -5", -5.0),
])
def test_dotted_local_words_keep_their_number(cell, want):
    assert _num(cell, "12.50")[0] == pytest.approx(want)


# literal quotes: one matching pair is stripped
@pytest.mark.parametrize("cell,want", [
    ('"12.50"', 12.5), ("'12.50'", 12.5), ('"(45.00)"', -45.0), ('  "12.50"  ', 12.5),
])
def test_outer_quotes_stripped(cell, want):
    assert _num(cell, "12.50")[0] == pytest.approx(want)


@pytest.mark.parametrize("cell", ['"12.50', '""12.50""', "12.50'", "'12.50\"", '"'])
def test_bad_quotes_are_nan(cell):
    assert math.isnan(_num(cell, "12.50")[0])


# trailing decimal point
@pytest.mark.parametrize("cell,want", [("5.", 5.0), ("1,234.", 1234.0), ("$5.", 5.0), ("-5.", -5.0)])
def test_trailing_decimal_point(cell, want):
    assert _num(cell, "12.50")[0] == pytest.approx(want)


@pytest.mark.parametrize("cell", ["5..", "12.50.", "1.234.", "."])
def test_bad_trailing_point_is_nan(cell):
    assert math.isnan(_num(cell, "12.50")[0])


def test_trailing_point_gives_no_decimal_evidence():
    got = _num("5.", "1.234,50", "2,00", strict=True)
    assert math.isnan(got[0]) and got[1] == pytest.approx(1234.5)  # '5.' is NaN in comma style
    assert _num("5.", "12.50", strict=True) == [5.0, 12.5]


# DB and D suffixes behave like DR
@pytest.mark.parametrize("cell,want", [
    ("12.50 DB", 12.5), ("12.50 D", 12.5), ("-12.50 DB", -12.5), ("12.50db", 12.5), ("12.50D", 12.5),
])
def test_trailing_db_and_d(cell, want):
    assert _num(cell, "12.50")[0] == pytest.approx(want)


@pytest.mark.parametrize("cell", ["12.50 C", "12.50 CR DB", "12.50 DB CR", "12.50 CR D", "12 XD",
                                  "12.50 XD"])
def test_bad_db_and_d_cells_are_nan(cell):
    assert math.isnan(_num(cell, "12.50")[0])


# length cap
def test_overlong_cell_is_nan_fast():
    n = 50000
    cell = " " * n + "1" + " " * n + "x"
    t0 = time.perf_counter()
    got = _num(cell, "12.50")
    assert time.perf_counter() - t0 < 1.0
    assert math.isnan(got[0])


def test_cell_over_64_chars_is_nan_but_64_is_not():
    assert ingest._amount_shape("0" * 64)[0] is not None
    assert ingest._amount_shape("0" * 65) == (None, False)


def test_long_amount_cell_is_cut_in_error_message():
    cell = "1.234.567.890.123.456.789.012.345.678.901"
    assert 40 < len(cell) <= 64
    with pytest.raises(ingest.AmountFormatError) as exc:
        _num(cell, "12.50", strict=True)
    msg = str(exc.value)
    assert "…" in msg and cell not in msg


# trailing decimal point: a decimal mark in dot style only
@pytest.mark.parametrize("cells,want", [
    (("5.", "12.50"), [5.0, 12.5]),
    (("1,234.", "12.50"), [1234.0, 12.5]),
    (("5.",), [5.0]),
])
def test_trailing_dot_good(cells, want):
    assert _num(*cells) == pytest.approx(want)


@pytest.mark.parametrize("cells", [("1,234.", "5,00"), ("5.", "5,00"), ("5.", "1.234,50")])
def test_trailing_dot_in_comma_column_is_nan(cells):
    got = _num(*cells)
    assert math.isnan(got[0]) and not math.isnan(got[1])


# repeated suffixes
@pytest.mark.parametrize("cell,want", [
    ("12.50 DR", 12.5), ("12.50 CR", -12.5), ("12.50 DB", 12.5), ("12.50 D", 12.5),
])
def test_single_suffix_good(cell, want):
    assert _num(cell, "12.50")[0] == pytest.approx(want)


@pytest.mark.parametrize("cell", ["12.50 DR DR", "12.50 CR CR", "12.50 DB D", "12.50 D D",
                                  "12.50 CR D", "12.50 DR CR"])
def test_repeated_suffix_is_nan(cell):
    assert math.isnan(_num(cell, "12.50")[0])
