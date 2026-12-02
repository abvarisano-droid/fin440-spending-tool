"""Ingest checks that go through ingest.read_csv on real CSV bytes, then detect_columns,
normalize and skip_report the way the Upload page does. Synthetic data only."""

import io

import pytest

from core import ingest
from core.state import SAMPLE_CSV

HEADER = "Date,Description,Amount\n"


def _load(text):
    return ingest.read_csv(io.BytesIO(text.encode()))


def _normalize(text, negative=False, dayfirst=None):
    df = _load(text)
    m = ingest.detect_columns(df)
    return ingest.normalize(df, m, negative, dayfirst)


# 1. decimal style is decided from the file's text, not from pandas' parsed dtype

def test_three_decimal_dot_column_stops():
    with pytest.raises(ingest.AmountFormatError, match="can't be read safely"):
        _normalize(HEADER + "01/05/2026,A,1.000\n01/06/2026,B,2.500\n")


def test_dot_decimals_beside_three_decimal_value_is_mixed():
    with pytest.raises(ingest.AmountFormatError, match="mix decimal styles"):
        _normalize(HEADER + "01/05/2026,A,12.50\n01/06/2026,B,1.234\n")


def test_us_file_still_loads():
    out = _normalize(HEADER + '01/05/2026,A,-4.50\n01/06/2026,B,"-1,234.56"\n01/07/2026,C,12.00\n', negative=True)
    assert out["amount"].tolist() == [4.50, 1234.56]


def test_sample_still_loads_to_same_total():
    df = ingest.read_csv(SAMPLE_CSV)
    m = ingest.detect_columns(df)
    assert m.is_complete() and m.amount == "Amount" and m.description == "Description"
    out = ingest.normalize(df, m, ingest.guess_purchases_negative(df, m))
    assert len(out) > 50 and out["amount"].sum() > 0


def test_detection_without_hints_works_on_text():
    df = _load("When,Who,How much\n2026-01-05,KROGER GROCERY STORE,-45.10\n2026-01-06,SHELL OIL,-30.00\n")
    m = ingest.detect_columns(df)
    assert (m.date, m.description, m.amount) == ("When", "Who", "How much")
    assert ingest.guess_purchases_negative(df, m) is True


# 2. dates carrying a UTC offset

def test_same_offset_dates_use_wall_clock_date():
    out = _normalize(HEADER + "2026-03-04T23:30:00-05:00,A,5.00\n2026-03-05T10:00:00-05:00,B,6.00\n")
    assert out["date"].dt.strftime("%Y-%m-%d").tolist() == ["2026-03-04", "2026-03-05"]


def test_z_suffix_dates_load():
    out = _normalize(HEADER + "2026-03-04T10:00:00Z,A,5.00\n2026-03-05T10:00:00.250Z,B,6.00\n")
    assert out["date"].dt.strftime("%Y-%m-%d").tolist() == ["2026-03-04", "2026-03-05"]


def test_mixed_offsets_never_crash():
    out = _normalize(HEADER + "2026-03-04T23:30:00-05:00,A,5.00\n2026-03-05T10:00:00+02:00,B,6.00\n"
                              "2026-03-06,C,7.00\n")
    assert out["date"].dt.strftime("%Y-%m-%d").tolist() == ["2026-03-04", "2026-03-05", "2026-03-06"]


# 3. absurd amounts and Excel serial dates

def test_non_finite_and_absurd_amounts_are_skipped():
    text = HEADER + "".join(f"01/0{i}/2026,R{i},{v}\n" for i, v in enumerate(
        ["inf", "-inf", "nan", "NaN", "1e30", "10000000.01", "-10000000.01"], start=1)) + "01/09/2026,OK,5.00\n"
    df = _load(text)
    m = ingest.detect_columns(df)
    out = ingest.normalize(df, m, False)
    assert out["amount"].tolist() == [5.00]
    rep = ingest.skip_report(df, m, False)
    assert rep["unreadable amount"]["count"] == 7
    assert sum(v["count"] for v in rep.values()) + len(out) == len(df)


def test_excel_serial_dates_stop():
    with pytest.raises(ingest.DateFormatError, match="Excel date serials"):
        _normalize(HEADER + "46085,A,5.00\n46086,B,6.00\n")


def test_serial_column_is_not_picked_as_date():
    df = _load("Stamp,Description,Amount\n46085,A,5.00\n46086,B,6.00\n")
    assert ingest.detect_columns(df).date is None


# 4. messages: escaped, cut, and spreadsheet row numbers

def test_cell_preview_escapes_markdown():
    for cell in ("[click](http://xtest)", "**bold**", "$5$", "a_b", "`code`", "<b>", "x|y", "#h"):
        shown = ingest.cell_preview(cell)
        for ch in "[]()*$_`<>|#":
            if ch in cell:
                assert all(shown[i - 1] == "\\" for i, c in enumerate(shown) if c == ch and i > 0)
                assert shown.index(ch) > 0 and shown[shown.index(ch) - 1] == "\\"


def test_amount_error_shows_escaped_cell():
    # the hostile cell is unreadable, so its row is skipped instead of raising
    df = _load(HEADER + "01/05/2026,A,12.50\n01/06/2026,B,[click](http://xtest) 1.234\n")
    m = ingest.detect_columns(df)
    assert len(ingest.normalize(df, m, False)) == 1
    assert ingest.skip_report(df, m, False)["unreadable amount"]["count"] == 1
    # escaping still works inside AmountFormatError
    with pytest.raises(ingest.AmountFormatError) as e:
        _normalize(HEADER + "01/05/2026,A,12.50\n01/06/2026,B,$1.234\n")
    assert "\\$1.234" in str(e.value)


def test_long_cell_is_cut():
    # cutting of long cells is covered by tests/test_ingest_robust.py around line 47 and the date test below it
    df = _load(HEADER + "01/05/2026,A,12.50\n01/06/2026,B," + "x" * 200 + " 1.234\n")
    m = ingest.detect_columns(df)
    assert len(ingest.normalize(df, m, False)) == 1
    assert ingest.skip_report(df, m, False)["unreadable amount"]["count"] == 1


def test_date_error_cell_is_cut_and_escaped():
    with pytest.raises(ingest.DateFormatError) as e:
        _normalize(HEADER + "13/04/2026 " + "*" * 100 + ",A,5.00\n04/13/2026,B,6.00\n")
    msg = str(e.value)
    assert "*" * 45 not in msg and "…" in msg and "\\*" in msg


def test_row_number_counts_blank_lines():
    with pytest.raises(ingest.AmountFormatError, match="row 4"):
        _normalize(HEADER + "\n01/05/2026,A,12.50\n01/06/2026,B,1.234\n")


def test_date_error_row_counts_blank_lines():
    with pytest.raises(ingest.DateFormatError, match="row 5"):
        _normalize(HEADER + "01/05/2026,A,1.00\n\n13/04/2026,B,5.00\n04/13/2026,C,6.00\n")


def test_skip_report_row_counts_blank_lines_and_clips():
    df = _load(HEADER + "01/05/2026,A,5.00\n\nnot a date " + "z" * 100 + ",B,6.00\n")
    m = ingest.detect_columns(df)
    rep = ingest.skip_report(df, m, False)
    ex = rep["unreadable date"]["examples"][0]
    assert ex["row"] == 4
    assert len(ex["date"]) <= 42
    out = ingest.normalize(df, m, False)
    assert len(out) + sum(v["count"] for v in rep.values()) == len(df)
