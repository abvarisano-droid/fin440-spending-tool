"""Five-year projection of the Shadow portfolio value.

Grows only the money already invested (no new deposits). The center line compounds at the
trailing CAGR of the index; the band is the 10th to 90th percentile of a block bootstrap of
the index's own monthly returns, run through core.montecarlo.simulate_roth.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from core import montecarlo

DAYS_PER_YEAR = 365.25
SLACK_DAYS = 10
MIN_RETURNS = 13


@dataclass(frozen=True)
class Projection:
    cagr: float
    years_used: float
    short: bool
    center: pd.DataFrame  # date, value at monthly steps
    band: pd.DataFrame  # date, p10, p50, p90 at the start and each year end
    center_end: float
    p10_end: float
    p90_end: float


def trailing_cagr(prices: pd.Series, years: int = 10) -> tuple[float, float, bool]:
    """CAGR over the last `years` of an adjusted-close series with a DatetimeIndex.

    Returns (cagr, years_used, short). years_used is calendar days / 365.25. If the series
    starts more than 10 days after the window start, the whole series is used and short is True.
    """
    prices = prices.dropna()
    if len(prices) < 2:
        raise ValueError("Need at least two prices to compute a growth rate.")
    cutoff = prices.index[-1] - pd.DateOffset(years=years)
    short = prices.index[0] > cutoff + pd.Timedelta(days=SLACK_DAYS)
    window = prices if short else prices[prices.index >= cutoff]
    days = (window.index[-1] - window.index[0]).days
    if days <= 0:
        raise ValueError("Price history is too short to compute a growth rate.")
    years_used = days / DAYS_PER_YEAR
    cagr = float((window.iloc[-1] / window.iloc[0]) ** (1.0 / years_used) - 1.0)
    return cagr, float(years_used), bool(short)


def project(
    value: float,
    history: pd.Series,
    as_of: pd.Timestamp,
    years: int = 5,
    seed: int = 0,
    n_sims: int = 5000,
    block: int = 12,
) -> Projection:
    """Project `value` forward `years` years from `as_of` using the index price `history`."""
    rets = montecarlo.monthly_returns_from_prices(history)
    if len(rets) < max(MIN_RETURNS, block):
        raise ValueError(
            f"Not enough price history to project: need at least {max(MIN_RETURNS, block)} "
            f"monthly returns, have {len(rets)}."
        )
    cagr, years_used, short = trailing_cagr(history)

    steps = range(years * 12 + 1)
    center = pd.DataFrame(
        {
            "date": [as_of + pd.DateOffset(months=k) for k in steps],
            "value": [value * (1.0 + cagr) ** (k / 12.0) for k in steps],
        }
    )

    res = montecarlo.simulate_roth(
        current_age=0,
        retirement_age=years,
        monthly_contribution=0.0,
        starting_balance=value,
        method="bootstrap",
        history=rets,
        block=block,
        percentiles=(10, 50, 90),
        enforce_limit=False,
        seed=seed,
        n_sims=n_sims,
    )
    pct = res["percentiles"]
    band = pd.DataFrame(
        {
            "date": [as_of + pd.DateOffset(years=y) for y in range(years + 1)],
            "p10": [float(value)] + pct["p10"].tolist(),
            "p50": [float(value)] + pct["p50"].tolist(),
            "p90": [float(value)] + pct["p90"].tolist(),
        }
    )
    # Keep the center line inside the band: band date k is center step 12*k.
    center_at_band = center["value"].iloc[::12].to_numpy()[: len(band)]
    band["p10"] = np.minimum(band["p10"].to_numpy(), center_at_band)
    band["p90"] = np.maximum(band["p90"].to_numpy(), center_at_band)
    return Projection(
        cagr=cagr,
        years_used=years_used,
        short=short,
        center=center,
        band=band,
        center_end=float(center["value"].iloc[-1]),
        p10_end=float(band["p10"].iloc[-1]),
        p90_end=float(band["p90"].iloc[-1]),
    )
