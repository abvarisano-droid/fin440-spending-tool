"""Odd amount shapes (invented in tests/amount_variants.py) read, or stay unreadable, as decided."""

import math

import pandas as pd
import pytest

from core import ingest

from tests import amount_variants as av


def _col(cells):
    return ingest.to_number(pd.Series(list(cells), name="Amount")).tolist()


def _by_cell(cells):
    return dict(zip(cells, _col(cells)))


DOT_GOOD = {
    "-12.50": -12.5, "$(12.50)": -12.5, "(12.50) USD": -12.5, "US $12.50": 12.5,
    "12.50 Cr.": -12.5, "12.50 Dr.": 12.5, "CAD$ 5": 5.0, "USD$5": 5.0,
    "RM 5": 5.0, "zł 5": 5.0, "5 zł": 5.0, "Kč 5": 5.0, "kr. 5": 5.0, "5 Ft": 5.0,
    "Rs 500": 500.0, "Rs. 500": 500.0, "1,23,456.78": 123456.78,
    "100 CR": -100.0, "100CR": -100.0, "1'234.56": 1234.56,
}
DOT_BAD = ["1,23,4.56", "100 USDCR", "100 EURCR", "100 SCR", "12.50 FEE", "12.50 ABC", "XY 5",
           "12.50*", "0x10", "12abc34"]

COMMA_GOOD = {
    "€12,50": 12.5, "€ 1.234,56": 1234.56, "12,50 EUR": 12.5, "Kč 5,00": 5.0, "5,00 zł": 5.0,
    "kr. 5,00": 5.0, "5,00 Ft": 5.0, "RM 5,00": 5.0, "100,00CR": -100.0,
}
COMMA_BAD = ["100,00 USDCR", "12,50 FEE"]


def test_every_dot_cell_is_decided():
    assert set(av.DOT_CELLS) == set(DOT_GOOD) | set(DOT_BAD) | {"-3.00"}


def test_every_comma_cell_is_decided():
    assert set(av.COMMA_CELLS) == set(COMMA_GOOD) | set(COMMA_BAD) | {"-12,50", "-3,00"}


@pytest.mark.parametrize("cell,want", list(DOT_GOOD.items()))
def test_dot_column_good_cells(cell, want):
    assert _by_cell(av.DOT_CELLS)[cell] == pytest.approx(want)


@pytest.mark.parametrize("cell", DOT_BAD)
def test_dot_column_bad_cells(cell):
    assert math.isnan(_by_cell(av.DOT_CELLS)[cell])


@pytest.mark.parametrize("cell,want", list(COMMA_GOOD.items()))
def test_comma_column_good_cells(cell, want):
    assert _by_cell(av.COMMA_CELLS)[cell] == pytest.approx(want)


@pytest.mark.parametrize("cell", COMMA_BAD)
def test_comma_column_bad_cells(cell):
    assert math.isnan(_by_cell(av.COMMA_CELLS)[cell])


def test_comma_style_column_is_read_as_comma_style_in_strict_mode():
    got = ingest.to_number(pd.Series(["€12,50", "-3,00"], name="Amount"), strict=True).tolist()
    assert got == [12.5, -3.0]


def test_mixed_column_is_refused_in_strict_mode():
    with pytest.raises(ingest.AmountFormatError, match="mix decimal styles"):
        ingest.to_number(pd.Series(av.MIXED_CELLS, name="Amount"), strict=True)


def test_mixed_column_comma_cell_is_unreadable_not_a_hundred_times_too_big():
    assert math.isnan(_by_cell(av.MIXED_CELLS)["€12,50"])


# glued CR: the letters before CR belong to a currency code, so it is not a credit
@pytest.mark.parametrize("cell,want", [("100 CR", -100.0), ("100CR", -100.0), ("12.50 Cr.", -12.5),
                                       ("12.50 cr", -12.5)])
def test_credit_suffix_reads_as_credit(cell, want):
    assert _col([cell, "12.50"])[0] == pytest.approx(want)


@pytest.mark.parametrize("cell", ["100 USDCR", "100 EURCR", "100 SCR", "100 ABCR", "100 XCR"])
def test_glued_cr_is_not_a_credit(cell):
    assert math.isnan(_col([cell, "12.50"])[0])


# three-letter markers must be real ISO 4217 codes
@pytest.mark.parametrize("code", ["USD", "EUR", "GBP", "CAD", "CHF", "JPY", "INR", "AUD", "usd"])
def test_iso_codes_read_before_and_after(code):
    assert _col([f"{code} 12.50", "1.00"])[0] == pytest.approx(12.5)
    assert _col([f"12.50 {code}", "1.00"])[0] == pytest.approx(12.5)


@pytest.mark.parametrize("word", ["FEE", "ABC", "TAX", "SCR", "XYZ"])
def test_non_iso_three_letter_words_are_unreadable(word):
    assert math.isnan(_col([f"12.50 {word}", "1.00"])[0])
    assert math.isnan(_col([f"{word} 12.50", "1.00"])[0])


def test_scr_is_left_out_on_purpose():
    assert "SCR" not in ingest._ISO_CURRENCIES  # Seychelles rupee: see the comment in core/ingest.py


# the closed list of local currency words, before or after the number
@pytest.mark.parametrize("word", ["RM", "zł", "Kč", "kr", "kr.", "Ft", "Rs", "Rs."])
def test_local_currency_words_both_sides(word):
    assert _col([f"{word} 5", "1.00"])[0] == pytest.approx(5.0)
    assert _col([f"5 {word}", "1.00"])[0] == pytest.approx(5.0)


@pytest.mark.parametrize("cell", ["XY 5", "5 XY", "Zz 5", "RMB 5", "Kc 5"])
def test_other_letters_are_unreadable(cell):
    assert math.isnan(_col([cell, "1.00"])[0])


# Indian lakh grouping is dot-decimal evidence and only valid in its own shape
def test_lakh_grouping_reads_in_a_dot_column():
    got = _col(["1,23,456.78", "12,34,567.00", "1,00,000", "12.50"])
    assert got == pytest.approx([123456.78, 1234567.0, 100000.0, 12.5])


def test_lakh_cell_alone_is_dot_style_evidence():
    # strict mode would refuse a mix, and a lakh cell next to a comma-decimal cell is one
    with pytest.raises(ingest.AmountFormatError, match="mix decimal styles"):
        ingest.to_number(pd.Series(["1,23,456.78", "5,00"], name="Amount"), strict=True)
    assert ingest.to_number(pd.Series(["1,23,456.78", "12.50"], name="Amount"), strict=True).tolist() == [
        123456.78, 12.5]


@pytest.mark.parametrize("cell", ["1,23,4.56", "1,2,456.78", "123,45,678.00", "1,234,56.00"])
def test_malformed_lakh_groups_are_unreadable(cell):
    assert math.isnan(_col([cell, "12.50"])[0])


@pytest.mark.parametrize("cell,want", [("$(12.50)", -12.5), ("$ (12.50)", -12.5), ("(12.50) USD", -12.5),
                                       ("(12.50)USD", -12.5), ("(12.50 USD)", -12.5), ("(US$12.50)", -12.5)])
def test_parentheses_with_a_marker_outside_are_negative(cell, want):
    assert _col([cell, "12.50"])[0] == pytest.approx(want)


@pytest.mark.parametrize("cell", ["$(12.50", "12.50)", "$(12.50) USD", "($)(12.50)", "((12.50))"])
def test_bad_parentheses_are_unreadable(cell):
    assert math.isnan(_col([cell, "12.50"])[0])


@pytest.mark.parametrize("name", ["DOT_STYLE", "COMMA_STYLE", "MIXED_STYLE"])
def test_variant_csv_text_has_the_cells(name):
    text = getattr(av, name)
    assert text.splitlines()[0] == "Date,Description,Amount"
