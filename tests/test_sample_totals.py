"""Pins the fictional sample's totals to the cent, through the same chain the Upload page uses.
If an ingest change moves any of these numbers, it changed how real files load too."""

import pandas as pd

from core import ingest
from core.categorize import categorize
from core.state import SAMPLE_CSV, spending_only

CATEGORY_TOTALS = {
    "Coffee": 519.92,
    "Dining": 763.66,
    "Entertainment": 184.15,
    "Gas": 537.36,
    "Groceries": 1626.89,
    "Health": 272.52,
    "Housing & Utilities": 390.00,
    "Shopping": 2052.11,
    "Subscriptions": 164.88,
    "Transport": 452.32,
}


def _load():
    df = ingest.read_csv(SAMPLE_CSV)
    m = ingest.detect_columns(df)
    return categorize(ingest.normalize(df, m, ingest.guess_purchases_negative(df, m)))


def test_sample_totals_to_the_cent():
    tx = _load()
    spend = spending_only(tx)
    assert len(tx) == 260
    assert len(spend) == 260
    assert round(spend["amount"].sum(), 2) == 6963.81
    assert round(spend.loc[spend["discretionary"], "amount"].sum(), 2) == 3684.72
    got = {k: round(v, 2) for k, v in tx.groupby("category")["amount"].sum().items()}
    assert got == CATEGORY_TOTALS
    assert tx["date"].min() == pd.Timestamp("2026-05-01")
    assert tx["date"].max() == pd.Timestamp("2026-10-31")
