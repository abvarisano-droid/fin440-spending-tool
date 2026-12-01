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
