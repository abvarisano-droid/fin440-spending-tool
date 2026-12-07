"""Playground: invest practice money (no spending file needed) and watch it grow.

ETFs: a lump sum on the start date plus an optional amount on the 1st of every month after it,
priced with the same rules as the shadow portfolio (core/shadow.py): each buy fills at the first
close on or after its date, adjusted closes (dividends reinvested), fractional shares, no fees.

Roth: the same TVM engine as the Roth page (core/tvm.py), run at a few annual returns so the
graph shows how much the rate matters. One of them is a fund's own 10-year pace (CAGR).
"""

from __future__ import annotations

import math

import pandas as pd

from core.portfolios import PRESETS, build_portfolio
from core.prices import clean_ticker
from core.shadow import ShadowResult, build_shadow

PERIODS = {"1 year": 1, "3 years": 3, "5 years": 5, "10 years": 10}
# The 60/40 mix goes LAST: the pill colours in styles.css follow this order by position.
MIX = "60/40"
MIX_NAME = "60/40 VOO/BND"  # the shadow-portfolio preset and chart-colour name (core/portfolios, core/ui)
FUNDS = {"VOO": "S&P 500", "SCHD": "Dividend", "QQQ": "Nasdaq 100", "BND": "Bonds", "XLV": "Health care",
         "GLD": "Gold", MIX: "VOO/BND"}
MAX_FUNDS = 4
COMPARE_MAX = 3  # "Test an amount" shows up to three picks side by side
PUT_IN = "Money put in"
CAUTIOUS, TYPICAL = 0.05, 0.07


def start_date(years: int, today: pd.Timestamp | None = None) -> pd.Timestamp:
    """The day `years` ago from today (the lump sum's date)."""
    today = (today or pd.Timestamp.today()).normalize()
    return today - pd.DateOffset(years=years)


def practice_buys(start: pd.Timestamp, end: pd.Timestamp, lump: float, monthly: float) -> pd.DataFrame:
    """Lump sum on `start`, then `monthly` on the 1st of each month after `start` through `end`.

    Returns the frame build_shadow expects: date, description, amount."""
    if lump < 0 or monthly < 0:
        raise ValueError("Amounts can't be negative.")
    if lump == 0 and monthly == 0:
        raise ValueError("Put in a lump sum, a monthly amount, or both.")
    rows = []
    if lump > 0:
        rows.append((start, "Lump sum", float(lump)))
    if monthly > 0:
        first = (start + pd.offsets.MonthBegin(1)).normalize()  # the next 1st after the start
        for d in pd.date_range(first, end, freq="MS"):
            rows.append((d, "Monthly", float(monthly)))
    if not rows:
        raise ValueError("No buys fall inside that window.")
    return pd.DataFrame(rows, columns=["date", "description", "amount"])


def race(buys: pd.DataFrame, prices: dict[str, pd.Series],
         mix_prices: dict[str, pd.Series] | None = None) -> tuple[dict, pd.DataFrame]:
    """Run the same buys through each fund. Returns results by fund and a long frame
    (date, name, value) with one line per fund plus the running money put in.

    `mix_prices` (VOO and BND closes) adds the 60/40 mix under the key MIX, priced by the
    shadow-portfolio engine (core/portfolios.py) on the same buys."""
    results: dict = {t: build_shadow(buys, p) for t, p in prices.items()}
    frames = []
    for t, r in results.items():
        frames.append(r.timeline.assign(name=f"100% {t}")[["date", "name", "value"]])
    if mix_prices is not None:
        mix = build_portfolio(buys, mix_prices, PRESETS[MIX_NAME], name=MIX_NAME)
        results[MIX] = mix
        frames.append(mix.timeline.assign(name=MIX_NAME)[["date", "name", "value"]])
    if results:
        longest = max(results.values(), key=lambda r: len(r.timeline)).timeline
        frames.append(longest.assign(name=PUT_IN, value=longest["invested"])[["date", "name", "value"]])
    return results, pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=["date", "name", "value"])


def cagr(prices: pd.Series) -> float | None:
    """Compound annual growth from the first to the last close: (last/first)^(365/days) - 1."""
    p = prices.dropna().sort_index()
    if len(p) < 2:
        return None
    days = (p.index[-1] - p.index[0]).days
    if days < 365:
        return None
    return float((p.iloc[-1] / p.iloc[0]) ** (365.0 / days) - 1)


def compare_picks(funds, typed_raw: str) -> tuple[list[str], list[str], bool]:
    """Merge the picked chips and the typed tickers (commas or spaces) for "Test an amount".

    Returns (tickers, rejected, over): the picks in order with duplicates dropped, the typed
    entries that are not tickers, and whether there are more than COMPARE_MAX picks. Nothing is
    dropped for being over the cap, so the page can ask the visitor to unpick instead."""
    tickers = list(dict.fromkeys(funds or []))
    rejected: list[str] = []
    for token in (typed_raw or "").replace(",", " ").split():
        t = clean_ticker(token)
        if t is None:
            rejected.append(token)
        elif t not in tickers:
            tickers.append(t)
    return tickers, rejected, len(tickers) > COMPARE_MAX


def xirr_cell(xirr: float | None) -> str:
    """Table text for a per-year XIRR: "can't compute" when it is None, NaN or infinite, else one
    decimal percent. Rounding happens first, and adding 0.0 turns a negative zero into 0.0, so a
    tiny negative that rounds to zero (-0.0004) shows "0.0%", never "-0.0%"."""
    if xirr is None or not math.isfinite(xirr):
        return "can't compute"
    pct = round(xirr * 100, 1) + 0.0
    return f"{pct:.1f}%"
