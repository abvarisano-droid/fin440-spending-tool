import io

import pandas as pd
import pytest

from core import ingest
from core.categorize import categorize, categorize_one
from core.state import SAMPLE_CSV


def _df(text):
    return ingest.read_csv(io.BytesIO(text.encode()))


def test_chase_style_negative_purchases():
    df = _df("Transaction Date,Description,Category,Amount\n"
             "01/05/2026,STARBUCKS,Food,-5.25\n01/06/2026,Payment Thank You,,500.00\n"
             "01/07/2026,TARGET,Shopping,-20.00\n")
    m = ingest.detect_columns(df)
    assert (m.date, m.description, m.amount, m.category) == ("Transaction Date", "Description", "Amount", "Category")
    assert ingest.guess_purchases_negative(df, m) is True
    out = ingest.normalize(df, m, True)
    assert out["amount"].tolist() == [5.25, 20.00]  # payment dropped


def test_amex_style_positive_purchases():
    df = _df("Date,Description,Amount\n01/05/2026,UBER EATS,32.10\n01/06/2026,AMAZON,15.00\n"
             "01/07/2026,REFUND,-15.00\n")
    m = ingest.detect_columns(df)
    assert ingest.guess_purchases_negative(df, m) is False
    assert ingest.normalize(df, m, False)["amount"].tolist() == [32.10, 15.00]


def test_debit_credit_columns_and_money_strings():
    df = _df('Posted Date,Payee,Debit,Credit\n2026-01-05,KROGER,"$1,045.10",\n'
             "2026-01-06,PAYROLL,,2000.00\n")
    m = ingest.detect_columns(df)
    assert (m.debit, m.credit, m.description) == ("Debit", "Credit", "Payee")
    out = ingest.normalize(df, m, False)
    assert out["amount"].tolist() == [1045.10]


def test_blank_description_loads_and_categorizes():
    df = _df("Date,Description,Amount\n01/05/2026,,32.10\n01/06/2026,AMAZON,15.00\n")
    m = ingest.detect_columns(df)
    out = categorize(ingest.normalize(df, m, False))
    assert len(out) == 2
    assert out.loc[out["amount"] == 32.10, "description"].iloc[0] == "(no description)"


def test_count_unreadable_bad_date_and_bad_amount():
    df = _df("Date,Description,Amount\n01/05/2026,A,10.00\nnot a date,B,5.00\n01/07/2026,C,abc\n01/08/2026,D,7.00\n")
    assert ingest.count_unreadable(df, ingest.detect_columns(df)) == 2


def test_count_unreadable_clean_file_and_sample():
    df = _df("Date,Description,Amount\n01/05/2026,A,-10.00\n01/06/2026,B,25.00\n")
    assert ingest.count_unreadable(df, ingest.detect_columns(df)) == 0
    sample = ingest.read_csv(SAMPLE_CSV)
    assert ingest.count_unreadable(sample, ingest.detect_columns(sample)) == 0


def test_count_unreadable_ignores_debit_credit_refund_row():
    df = _df("Date,Description,Debit,Credit\n01/05/2026,A,10.00,\n01/06/2026,REFUND,,4.00\n"
             "bad,B,3.00,\n01/08/2026,C,x,y\n")
    assert ingest.count_unreadable(df, ingest.detect_columns(df)) == 2


def test_to_number_parentheses_negative():
    assert ingest.to_number(pd.Series(["(12.50)", "$3.00", "1,000"])).tolist() == [-12.5, 3.0, 1000.0]


@pytest.mark.parametrize("desc,cat", [
    ("UBER EATS ORDER", "Dining"), ("UBER TRIP", "Transport"), ("STARBUCKS 123", "Coffee"),
    ("AMAZON PRIME*1X", "Subscriptions"), ("AMAZON.COM*MK12", "Shopping"),
    ("Payment Thank You-Mobile", "Transfers & Payments"), ("CURRENT ACCOUNT FEE", "Other"),
])
def test_categorize_rules(desc, cat):
    assert categorize_one(desc) == cat


def test_amount_fallback_skips_date_column():
    df = _df("When,What,HowMuch\n01/05/2026,STARBUCKS,-12.50\n01/06/2026,TARGET,-20.00\n"
             "02/07/2026,KROGER,-5.25\n")
    m = ingest.detect_columns(df)
    assert (m.date, m.amount, m.description) == ("When", "HowMuch", "What")


@pytest.mark.parametrize("desc,cat", [
    ("SUBLIME DONUTS", "Other"), ("METRO PCS PAYMENT", "Housing & Utilities"),
    ("TOLLHOUSE COOKIES", "Other"), ("LIME*RIDE 1234", "Transport"),
    ("E-ZPASS NY", "Transport"), ("WMATA METRORAIL", "Transport"),
])
def test_categorize_transport_word_boundaries(desc, cat):
    assert categorize_one(desc) == cat
    if cat != "Transport":
        assert categorize_one(desc) != "Transport"


def test_sample_csv_loads():
    raw = ingest.read_csv(SAMPLE_CSV)
    m = ingest.detect_columns(raw)
    tx = categorize(ingest.normalize(raw, m, ingest.guess_purchases_negative(raw, m)))
    assert len(tx) > 100
    assert (tx["amount"] > 0).all()
    assert "Transfers & Payments" not in set(tx["category"])  # card payments are positive, dropped


# ---- amount formats (QA finding H2): one decimal convention per column ----

def _num(*cells, **kw):
    return ingest.to_number(pd.Series(list(cells), name="Amount"), **kw).tolist()


@pytest.mark.parametrize("cell,want", [
    ("-5,00", -5.0),
    ("€-5,00", -5.0),
    ("-1.234,56", -1234.56),
    ("1234.56-", -1234.56),
    ("(12.50)", -12.5),
    ("$1,234.56", 1234.56),
    ("1,000", 1000.0),
    ("USD 12.50", 12.5),
    ("12.50 CR", -12.5),
    ("£1.234,50", 1234.5),
])
def test_to_number_single_cells(cell, want):
    assert _num(cell) == [want]


def test_to_number_comma_decimal_column():
    assert _num("12,50", "-5,00", "1.234,56", strict=True) == [12.5, -5.0, 1234.56]


def test_strict_mixed_styles_names_the_rows():
    with pytest.raises(ingest.AmountFormatError) as e:
        _num("-5,00", "12.50", strict=True)
    msg = str(e.value)
    assert "'Amount'" in msg and "row 2: '-5,00'" in msg and "row 3: '12.50'" in msg
    assert isinstance(e.value, ValueError)


def test_strict_comma_thousands_without_decimals_is_clear():
    assert _num("1,000", "25", strict=True) == [1000.0, 25.0]
    assert _num("1,234", "2,500", strict=True) == [1234.0, 2500.0]


def test_strict_dot_thousands_without_decimals_is_ambiguous():
    with pytest.raises(ingest.AmountFormatError) as e:
        _num("1.234", "2.500", strict=True)
    assert "row 2: '1.234'" in str(e.value)


def test_strict_three_digit_comma_beside_comma_decimals_is_mixed():
    with pytest.raises(ingest.AmountFormatError):
        _num("1,234", "5,00", strict=True)


def test_strict_caps_examples_at_three():
    with pytest.raises(ingest.AmountFormatError) as e:
        _num("1,50", "2,50", "3,50", "4,50", "5.25", strict=True)
    assert str(e.value).count("row ") == 3


def test_lenient_never_raises():
    assert _num("-5,00", "12.50") == [-500.0, 12.5]  # falls back to the dot convention
    assert _num("1,234", "2,500") == [1234.0, 2500.0]


def test_normalize_comma_decimal_csv_end_to_end():
    df = _df('Date,Description,Amount\n05/01/2026,CAFE,"-5,00"\n05/02/2026,MARKT,"-1.234,56"\n'
             '05/03/2026,GEHALT,"2.000,00"\n')
    m = ingest.detect_columns(df)
    assert ingest.guess_purchases_negative(df, m) is True
    out = ingest.normalize(df, m, True)
    assert out["amount"].tolist() == [5.0, 1234.56]


def test_normalize_mixed_amount_column_raises():
    df = _df('Date,Description,Amount\n05/01/2026,A,"-5,00"\n05/02/2026,B,12.50\n')
    with pytest.raises(ingest.AmountFormatError):
        ingest.normalize(df, ingest.detect_columns(df), True)


# ---- date conventions (one reading per column) ----

def _dates(cells, **kw):
    rows = "".join(f"{c},ROW{i},-{i + 1}.00\n" for i, c in enumerate(cells))
    df = _df("Date,Description,Amount\n" + rows)
    out = ingest.normalize(df, ingest.detect_columns(df), True, **kw)
    return {r.description: r.date.strftime("%Y-%m-%d") for r in out.itertuples()}


def test_day_first_column_reads_every_row_day_first():
    got = _dates(["03/04/2026", "13/04/2026"])
    assert got == {"ROW0": "2026-04-03", "ROW1": "2026-04-13"}


def test_month_first_column_reads_every_row_month_first():
    got = _dates(["04/03/2026", "04/13/2026"])
    assert got == {"ROW0": "2026-04-03", "ROW1": "2026-04-13"}


def test_day_first_with_dashes_dots_and_two_digit_years():
    assert _dates(["03-04-26", "25-04-26"]) == {"ROW0": "2026-04-03", "ROW1": "2026-04-25"}
    assert _dates(["03.04.2026", "25.04.2026"]) == {"ROW0": "2026-04-03", "ROW1": "2026-04-25"}


def test_iso_and_month_names_unaffected_by_either_convention():
    day = _dates(["2026-04-01", "Apr 5 2026", "13/04/2026"])
    assert day == {"ROW0": "2026-04-01", "ROW1": "2026-04-05", "ROW2": "2026-04-13"}
    mon = _dates(["2026-04-01", "Apr 5 2026", "04/13/2026"])
    assert mon == {"ROW0": "2026-04-01", "ROW1": "2026-04-05", "ROW2": "2026-04-13"}


def test_ambiguous_column_defaults_to_month_first():
    assert ingest.date_convention(pd.Series(["03/04/2026", "05/06/2026"])) == "assumed month-first"
    assert _dates(["03/04/2026", "05/06/2026"]) == {"ROW0": "2026-03-04", "ROW1": "2026-05-06"}


def test_ambiguous_column_follows_the_dayfirst_choice():
    assert _dates(["03/04/2026", "05/06/2026"], dayfirst=True) == {"ROW0": "2026-04-03", "ROW1": "2026-06-05"}
    assert _dates(["03/04/2026", "05/06/2026"], dayfirst=False) == {"ROW0": "2026-03-04", "ROW1": "2026-05-06"}


def test_date_convention_labels():
    assert ingest.date_convention(pd.Series(["03/04/2026", "13/04/2026"])) == "day-first"
    assert ingest.date_convention(pd.Series(["04/03/2026", "04/13/2026"])) == "month-first"
    assert ingest.date_convention(pd.Series(["2026-04-13", "Apr 5 2026"])) == "assumed month-first"


def test_conflicting_conventions_raise_with_row_numbers():
    df = _df("Date,Description,Amount\n13/04/2026,A,-1.00\n03/04/2026,B,-2.00\n04/13/2026,C,-3.00\n")
    with pytest.raises(ingest.DateFormatError) as exc:
        ingest.normalize(df, ingest.detect_columns(df), True)
    msg = str(exc.value)
    assert "row 2: '13/04/2026'" in msg and "row 4: '04/13/2026'" in msg
    assert isinstance(exc.value, ValueError)


def test_conflicting_conventions_raise_even_when_dayfirst_is_given():
    df = _df("Date,Description,Amount\n13/04/2026,A,-1.00\n04/13/2026,B,-3.00\n")
    with pytest.raises(ingest.DateFormatError):
        ingest.normalize(df, ingest.detect_columns(df), True, dayfirst=True)
