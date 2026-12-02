"""Invented per-bank export shapes load through the real load path with exact totals."""

import io

import pandas as pd
import pytest

from core import ingest

from tests import bank_shapes as shapes


def _load(text):
    """The path Upload takes: read, detect, guess sign, normalize."""
    raw = ingest.read_csv(io.BytesIO(text.encode("utf-8")))
    m = ingest.detect_columns(raw)
    negative = ingest.guess_purchases_negative(raw, m)
    return raw, m, ingest.normalize(raw, m, negative), ingest.skip_report(raw, m, negative)


@pytest.mark.parametrize("name", list(shapes.SHAPES))
def test_shape_loads_with_exact_totals(name):
    text, total, rows = shapes.SHAPES[name]
    _, _, tx, report = _load(text)
    assert len(tx) == rows
    assert round(tx["amount"].sum(), 2) == total
    assert report["unreadable amount"]["count"] == 0
    assert report["unreadable date"]["count"] == 0


def test_chase_checking_picks_the_amount_column_not_the_balance():
    _, m, _, _ = _load(shapes.CHASE_CHECKING)
    assert (m.date, m.amount, m.description) == ("Posting Date", "Amount", "Description")


def test_amex_and_discover_charges_are_positive():
    for text in (shapes.AMEX, shapes.DISCOVER):
        raw = ingest.read_csv(io.BytesIO(text.encode()))
        assert not ingest.guess_purchases_negative(raw, ingest.detect_columns(raw))


def test_capital_one_uses_debit_and_credit_columns():
    _, m, _, report = _load(shapes.CAPITAL_ONE)
    assert (m.debit, m.credit, m.amount) == ("Debit", "Credit", None)
    assert report["refund or credit"]["count"] == 1  # the payment row


def test_boa_summary_block_current_behaviour():
    # CURRENT BEHAVIOUR, NOT A GOAL: the branch fix/bank-loading changes this test (it makes the summary
    # block export load); flip it there. Today the summary lines above the header have a different
    # field count, so the CSV reader fails and Upload says it doesn't look like a CSV. Not an amount
    # parsing issue.
    with pytest.raises(Exception):
        ingest.read_csv(io.BytesIO(shapes.BOFA_CHECKING.encode()))


def test_wells_fargo_headerless_current_behaviour():
    # CURRENT BEHAVIOUR, NOT A GOAL: the branch fix/bank-loading changes this test (it makes the
    # header-less export load all its rows); flip it there. Today the first transaction is taken as the
    # header row, so only the other three rows are read; no header-less detection exists.
    raw, m, tx, _ = _load(shapes.WELLS_FARGO)
    assert len(raw) == 3
    assert list(raw.columns)[0] == "05/03/2026"
    assert m.is_complete()
    assert round(tx["amount"].sum(), 2) == 1254.75 and len(tx) == 2
