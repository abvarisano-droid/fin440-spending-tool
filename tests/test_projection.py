"""Tests for core/projection.py and the block/percentiles options of montecarlo.simulate_roth.

Synthetic prices only: no network, no sample bank data.
"""

from __future__ import annotations

import itertools

import numpy as np
import pandas as pd
import pytest

from core import montecarlo as mc
from core import projection


def _prices(years: float, seed: int = 1, drift: float = 0.0006, vol: float = 0.01) -> pd.Series:
    """Calendar-day synthetic adjusted closes ending 2026-11-30."""
    end = pd.Timestamp("2026-11-30")
    n = int(round(years * 365.25)) + 1
    idx = pd.date_range(end=end, periods=n, freq="D")
    rng = np.random.default_rng(seed)
    rets = rng.normal(drift, vol, size=n)
    rets[0] = 0.0
    return pd.Series(100.0 * np.cumprod(1.0 + rets), index=idx)


AS_OF = pd.Timestamp("2026-11-30")


# ---------- montecarlo.simulate_roth: block and percentiles ----------

def _one_year(**kw):
    return mc.simulate_roth(0, 1, 0.0, 1.0, method="bootstrap", enforce_limit=False, n_sims=400, seed=3, **kw)


def test_block_one_matches_old_rng_choice_path():
    hist = np.linspace(-0.05, 0.08, 30)
    res = _one_year(history=hist, block=1)
    rng = np.random.default_rng(3)
    expected = np.prod(1.0 + rng.choice(hist, size=(12, 400), replace=True), axis=0)
    np.testing.assert_array_equal(res["final"], expected)
    np.testing.assert_array_equal(res["final"], _one_year(history=hist)["final"])


def test_block_bootstrap_draws_consecutive_months():
    hist = np.array([0.001 * (i + 1) ** 1.5 for i in range(24)])
    res = _one_year(history=hist, block=12)
    windows = {round(float(np.prod(1.0 + hist[i : i + 12])), 12) for i in range(len(hist) - 12 + 1)}
    finals = {round(float(f), 12) for f in res["final"]}
    assert finals <= windows
    assert len(finals) > 3  # actually random over start indices


def test_block_bootstrap_concatenates_runs_and_truncates():
    hist = np.array([0.001 * (i + 1) ** 1.5 for i in range(20)])
    res = _one_year(history=hist, block=5)  # 5 + 5 + 2 months
    w5 = [np.prod(1.0 + hist[i : i + 5]) for i in range(len(hist) - 5 + 1)]
    w2 = [np.prod(1.0 + hist[i : i + 2]) for i in range(len(hist) - 5 + 1)]
    allowed = {round(float(a * b * c), 10) for a, b in itertools.product(w5, w5) for c in w2}
    # third run is truncated to its first 2 months: a window of 5 starting at j gives w2[j]
    finals = {round(float(f), 10) for f in res["final"]}
    assert finals <= allowed
    assert len(finals) > 3


def test_block_validation():
    hist = np.linspace(-0.02, 0.03, 20)
    with pytest.raises(ValueError):
        _one_year(history=hist, block=0)
    with pytest.raises(ValueError):
        _one_year(history=hist, block=21)


def test_percentiles_argument_sets_columns():
    hist = np.linspace(-0.02, 0.03, 20)
    res = _one_year(history=hist, percentiles=(10, 50, 90))
    assert list(res["percentiles"].columns) == ["p10", "p50", "p90"]


# ---------- trailing_cagr ----------

def test_trailing_cagr_matches_hand_computation():
    px = _prices(12)
    cagr, years_used, short = projection.trailing_cagr(px, 10)
    start = px.index[-1] - pd.DateOffset(years=10)
    window = px[px.index >= start]
    days = (window.index[-1] - window.index[0]).days
    assert not short
    assert years_used == pytest.approx(days / 365.25)
    assert cagr == pytest.approx((window.iloc[-1] / window.iloc[0]) ** (365.25 / days) - 1)
    assert years_used == pytest.approx(10, abs=0.02)


def test_trailing_cagr_short_history_uses_full_series():
    px = _prices(4)
    cagr, years_used, short = projection.trailing_cagr(px, 10)
    days = (px.index[-1] - px.index[0]).days
    assert short
    assert years_used == pytest.approx(4, abs=0.02)
    assert cagr == pytest.approx((px.iloc[-1] / px.iloc[0]) ** (365.25 / days) - 1)


def test_trailing_cagr_ten_day_slack_is_not_short():
    px = _prices(9.98)  # 9.98 years is within 10 days of 10 years
    _, _, short = projection.trailing_cagr(px, 10)
    assert not short


# ---------- project ----------

def _project(px=None, **kw):
    px = _prices(12) if px is None else px
    return px, projection.project(10_000.0, px, AS_OF, **kw)


def test_center_end_is_value_times_cagr_growth():
    px, p = _project(n_sims=500)
    start = px.index[-1] - pd.DateOffset(years=10)
    window = px[px.index >= start]
    days = (window.index[-1] - window.index[0]).days
    cagr = (window.iloc[-1] / window.iloc[0]) ** (365.25 / days) - 1
    assert p.cagr == pytest.approx(cagr)
    assert p.center_end == pytest.approx(10_000.0 * (1 + cagr) ** 5)
    assert p.center["value"].iloc[0] == pytest.approx(10_000.0)
    assert p.center["value"].iloc[-1] == pytest.approx(p.center_end)
    assert len(p.center) == 61
    assert p.center["date"].iloc[0] == AS_OF
    assert p.center["date"].iloc[-1] == AS_OF + pd.DateOffset(years=5)


def test_band_shape_and_start_row():
    _, p = _project(n_sims=500)
    assert list(p.band.columns) == ["date", "p10", "p50", "p90"]
    assert len(p.band) == 6
    assert p.band["date"].iloc[0] == AS_OF
    assert p.band["date"].iloc[-1] == AS_OF + pd.DateOffset(years=5)
    first = p.band.iloc[0]
    assert first["p10"] == first["p50"] == first["p90"] == 10_000.0
    assert p.p10_end == p.band["p10"].iloc[-1]
    assert p.p90_end == p.band["p90"].iloc[-1]


def test_band_brackets_center_at_year_ends_and_monthly():
    _, p = _project(n_sims=3000, seed=7)
    for row, c in zip(p.band.itertuples(), p.center["value"].iloc[::12]):
        assert row.p10 <= c + 1e-9 <= row.p90 + 2e-9
    x = (p.band["date"] - AS_OF).dt.days.to_numpy(dtype=float)
    xm = (p.center["date"] - AS_OF).dt.days.to_numpy(dtype=float)
    lo = np.interp(xm, x, p.band["p10"])
    hi = np.interp(xm, x, p.band["p90"])
    cv = p.center["value"].to_numpy()
    assert np.all(lo <= cv + 1e-9)
    assert np.all(cv <= hi + 1e-9)


def test_band_always_contains_center_for_skewed_history():
    # Steady +1.5% months with one -70% crash: most 12-month windows have no crash, so the
    # bootstrap percentiles sit well above the CAGR center line unless the band is clamped.
    idx = pd.date_range(end="2026-11-30", periods=181, freq="ME")
    rets = np.full(len(idx), 0.015)
    rets[0] = 0.0
    rets[150] = -0.70
    px = pd.Series(100.0 * np.cumprod(1.0 + rets), index=idx)
    p = projection.project(10_000.0, px, AS_OF, n_sims=2000, seed=3)
    center = p.center["value"].to_numpy()[::12]
    assert np.all(p.band["p10"].to_numpy() <= center + 1e-9)
    assert np.all(p.band["p90"].to_numpy() >= center - 1e-9)
    assert p.p10_end <= p.center_end <= p.p90_end


def test_same_seed_gives_identical_band():
    px = _prices(12)
    a = projection.project(10_000.0, px, AS_OF, seed=5, n_sims=300)
    b = projection.project(10_000.0, px, AS_OF, seed=5, n_sims=300)
    pd.testing.assert_frame_equal(a.band, b.band)
    c = projection.project(10_000.0, px, AS_OF, seed=6, n_sims=300)
    assert not a.band.equals(c.band)


def test_short_history_flags_short():
    px, p = _project(_prices(4), n_sims=300)
    assert p.short
    assert p.years_used == pytest.approx(4, abs=0.02)
    assert p.center_end == pytest.approx(10_000.0 * (1 + p.cagr) ** 5)


def test_projection_is_frozen():
    _, p = _project(n_sims=200)
    with pytest.raises(Exception):
        p.cagr = 0.0  # type: ignore[misc]


def test_too_little_history_raises_plain_error():
    px = _prices(1.0)  # about 11 monthly returns
    with pytest.raises(ValueError, match="history"):
        projection.project(10_000.0, px, AS_OF, n_sims=100)
