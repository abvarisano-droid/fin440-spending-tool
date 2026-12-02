"""Playground math on hand-built prices; every expected value worked by hand."""
import pandas as pd
import pytest

from core import playground as pg


def _prices(values, start="2025-01-01"):
    return pd.Series(values, index=pd.bdate_range(start, periods=len(values)), dtype=float)


def test_start_date_is_years_back():
    assert pg.start_date(5, pd.Timestamp("2026-11-30")) == pd.Timestamp("2021-11-30")


def test_practice_buys_lump_then_each_first():
    b = pg.practice_buys(pd.Timestamp("2026-01-15"), pd.Timestamp("2026-04-20"), 1000, 100)
    assert list(b["date"]) == list(pd.to_datetime(["2026-01-15", "2026-02-01", "2026-03-01", "2026-04-01"]))
    assert list(b["amount"]) == [1000.0, 100.0, 100.0, 100.0]
    assert b["amount"].sum() == 1300.0


def test_practice_buys_monthly_only_and_lump_only():
    assert len(pg.practice_buys(pd.Timestamp("2026-01-01"), pd.Timestamp("2026-03-31"), 0, 50)) == 2  # Feb 1, Mar 1
    assert len(pg.practice_buys(pd.Timestamp("2026-01-01"), pd.Timestamp("2026-03-31"), 500, 0)) == 1


@pytest.mark.parametrize("lump, monthly, msg", [(0, 0, "lump sum, a monthly"), (-1, 10, "negative")])
def test_practice_buys_rejects(lump, monthly, msg):
    with pytest.raises(ValueError, match=msg):
        pg.practice_buys(pd.Timestamp("2026-01-01"), pd.Timestamp("2026-03-31"), lump, monthly)


def test_race_same_buys_in_each_fund():
    # $100 on Jan 1 2025 (a Wednesday). Fund A doubles, fund B halves.
    buys = pg.practice_buys(pd.Timestamp("2025-01-01"), pd.Timestamp("2025-01-03"), 100, 0)
    results, lines = pg.race(buys, {"A": _prices([10, 15, 20]), "B": _prices([10, 8, 5])})
    assert results["A"].value == pytest.approx(200.0)   # 10 shares x $20
    assert results["B"].value == pytest.approx(50.0)    # 10 shares x $5
    assert set(lines["name"]) == {"100% A", "100% B", pg.PUT_IN}
    assert lines.loc[lines["name"] == pg.PUT_IN, "value"].tolist() == [100.0, 100.0, 100.0]


def test_race_60_40_equals_the_portfolio_engine_on_the_same_buys():
    from core.portfolios import PRESETS, build_portfolio

    voo = _prices([100, 104, 103, 110, 115, 112, 120, 118, 125, 130], start="2025-01-01")
    bnd = _prices([70, 70.5, 70.2, 71, 70.8, 71.5, 71.2, 72, 71.9, 72.4], start="2025-01-01")
    buys = pg.practice_buys(pd.Timestamp("2025-01-01"), pd.Timestamp("2025-01-14"), 1000, 100)
    results, lines = pg.race(buys, {"VOO": voo}, mix_prices={"VOO": voo, "BND": bnd})
    want = build_portfolio(buys, {"VOO": voo, "BND": bnd}, PRESETS["60/40 VOO/BND"])
    got = results[pg.MIX]
    assert got.value == pytest.approx(want.value, abs=1e-9)
    assert got.xirr == pytest.approx(want.xirr, abs=1e-9)
    assert got.invested == pytest.approx(want.invested, abs=1e-9)
    assert set(lines["name"]) == {"100% VOO", "60/40 VOO/BND", pg.PUT_IN}


def test_mix_is_last_in_funds_so_pill_colours_keep_their_positions():
    assert list(pg.FUNDS)[-1] == pg.MIX == "60/40"
    assert list(pg.FUNDS)[:6] == ["VOO", "SCHD", "QQQ", "BND", "XLV", "GLD"]


def test_cagr_by_hand():
    s = pd.Series([100.0, 121.0], index=pd.to_datetime(["2020-01-01", "2021-12-31"]))  # 730 days
    assert pg.cagr(s) == pytest.approx(1.21 ** (365 / 730) - 1)                    # 10.0%
    assert pg.cagr(s.iloc[:1]) is None
    assert pg.cagr(pd.Series([1.0, 2.0], index=pd.to_datetime(["2026-01-01", "2026-06-01"]))) is None


def test_xirr_cell_none_is_cant_compute_not_zero():
    assert pg.xirr_cell(None) == "can't compute"


def test_xirr_cell_real_zero_is_zero_percent():
    assert pg.xirr_cell(0.0) == "0.0%"


def test_xirr_cell_one_decimal_percent():
    assert pg.xirr_cell(0.0734) == "7.3%"


def test_xirr_cell_keeps_sign_on_a_loss():
    assert pg.xirr_cell(-0.0412) == "-4.1%"


def test_xirr_cell_tiny_loss_that_rounds_to_zero_shows_no_sign():
    assert pg.xirr_cell(-0.0004) == "0.0%"


def test_xirr_cell_nan_is_cant_compute():
    assert pg.xirr_cell(float("nan")) == "can't compute"


def test_xirr_cell_inf_is_cant_compute():
    assert pg.xirr_cell(float("inf")) == "can't compute"
