"""How much goes in: a percent of wants, or an exact dollar amount every month.

The choice is shared by the Shadow and Roth pages, so picking "Exact $ per month" on one page
runs the other page's math off the same dollars.

- Percent of wants (the default): the Shadow invests that share of every want purchase, on its
  own date (100% = every want, the original what-if). The Roth contributes that share of the
  average monthly wants, rounded down to the $25 step (see core/suggest.py).
- Exact $ per month: the Shadow buys that amount on the 1st of every calendar month from the
  first to the last month of spending (dollar-cost averaging); the Roth contributes it monthly.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

PERCENT = "Percent of wants"
DOLLARS = "Exact $ per month"
MODES = [PERCENT, DOLLARS]
MODE_KEY = "invest_mode"  # shared, not a widget key (Streamlit drops widget state between pages)
DOLLARS_KEY = "invest_dollars"


def scale_purchases(spend: pd.DataFrame, share: float) -> pd.DataFrame:
    """Each purchase invests `share` (0 to 1) of its amount, on its own date."""
    if not 0 < share <= 1:
        raise ValueError("Share must be above 0% and at most 100%.")
    return spend.assign(amount=spend["amount"] * share)


def monthly_buys(spend: pd.DataFrame, dollars: float) -> pd.DataFrame:
    """One buy of `dollars` on the 1st of each calendar month the spending spans."""
    if dollars <= 0:
        raise ValueError("Enter an amount above $0.")
    if spend.empty:
        return pd.DataFrame(columns=["date", "description", "amount"])
    months = pd.period_range(spend["date"].min().to_period("M"), spend["date"].max().to_period("M"), freq="M")
    return pd.DataFrame({"date": months.to_timestamp(), "description": "Monthly investment",
                         "amount": float(dollars)})


# Amount-first state: what the visitor typed on the Playground or the Roth page ---------------
# Plain session values, not widget keys (Streamlit drops widget state between pages). The pages
# write them when the visitor edits an amount and read them to pre-fill their own inputs, so a
# typed amount follows the visitor around. `amount_touched` is False until the first edit: until
# then a loaded file's suggestion (core/suggest.py) is shown, and a typed number is never replaced.

ONCE_KEY = "amount_once"
MONTHLY_KEY = "amount_monthly"
TOUCHED_KEY = "amount_touched"
DEFAULT_ONCE = 1_000
DEFAULT_MONTHLY = 100
MAX_ONCE = 10_000_000   # the one shared ceiling for every one-time amount box (Playground, Roth)
MAX_MONTHLY = 10_000.0  # and for every monthly amount box
SET_MODE_KEY = "amount_set_mode"   # True while "Exact $ per month" was set by an amount typed on the Playground or the Roth page
SET_MODE_NOTE = "Set from the amount you typed. Switch back to Percent of wants anytime."


def amounts(fallback_once: float = DEFAULT_ONCE, fallback_monthly: float = DEFAULT_MONTHLY,
            use_suggestion: bool = False) -> tuple[float, float, bool]:
    """(once, monthly, monthly_is_a_suggestion) to pre-fill an input pair.

    Typed amounts win. Before any edit: the file's suggested monthly if `use_suggestion` and a file
    is loaded, else the page's own fallbacks."""
    ss = st.session_state
    if ss.get(TOUCHED_KEY):
        return float(ss.get(ONCE_KEY, fallback_once)), float(ss.get(MONTHLY_KEY, fallback_monthly)), False
    if use_suggestion:
        from core.state import suggested_monthly

        suggested = suggested_monthly()
        if suggested is not None:
            return float(fallback_once), float(suggested), True
    return float(fallback_once), float(fallback_monthly), False


def remember(once: float, monthly: float, monthly_before: float | None = None) -> None:
    """Keep a typed amount. A changed monthly of $1 or more also puts Shadow and Roth on "Exact $
    per month" at that amount; changing only the one-time amount leaves their choice alone."""
    ss = st.session_state
    ss[ONCE_KEY], ss[MONTHLY_KEY], ss[TOUCHED_KEY] = float(once), float(monthly), True
    if monthly >= 1 and monthly != monthly_before:
        ss[MODE_KEY] = DOLLARS
        ss[DOLLARS_KEY] = min(float(monthly), MAX_MONTHLY)
        ss[SET_MODE_KEY] = True


def write_back_amounts(once_key: str, monthly_key: str, monthly_before: float) -> None:
    """on_change for a page's amount inputs: both widgets' current values become the shared amount."""
    remember(st.session_state[once_key], st.session_state[monthly_key], monthly_before)


def _typed_monthly() -> float | None:
    """The typed monthly amount ($1 or more), or None."""
    ss = st.session_state
    if ss.get(TOUCHED_KEY) and ss.get(MONTHLY_KEY, 0) >= 1:
        return min(float(ss[MONTHLY_KEY]), MAX_MONTHLY)
    return None


# Streamlit glue: one shared value, a widget per page that reads and writes it -----------------

def _write_back(widget_key: str, shared_key: str) -> None:
    st.session_state[shared_key] = st.session_state[widget_key]
    st.session_state.pop(SET_MODE_KEY, None)  # the visitor chose this themselves, so the note no longer applies


def set_mode_note(where=st) -> None:
    """Say so when "Exact $ per month" was switched on by an amount typed on the Playground or the Roth page."""
    ss = st.session_state
    if ss.get(SET_MODE_KEY) and ss.get(MODE_KEY) == DOLLARS:
        where.caption(SET_MODE_NOTE)


def mode_radio(where, page: str, help: str | None = None) -> str:
    """The percent / dollars switch. `where` is st or a column; `page` makes the widget key unique."""
    wkey = f"{page}_invest_mode"
    st.session_state.setdefault(MODE_KEY, DOLLARS if _typed_monthly() else PERCENT)
    st.session_state[wkey] = st.session_state[MODE_KEY]
    return where.radio("How much goes in", MODES, horizontal=True, key=wkey, help=help,
                       on_change=_write_back, args=(wkey, MODE_KEY))


def dollars_input(where, page: str, default: float) -> float:
    """The shared monthly dollar amount, first filled with `default`."""
    wkey = f"{page}_invest_dollars"
    st.session_state.setdefault(DOLLARS_KEY, _typed_monthly() or float(default))
    st.session_state[wkey] = st.session_state[DOLLARS_KEY]
    return where.number_input("Per month ($)", 1.0, MAX_MONTHLY, step=25.0, format="%.0f", key=wkey,
                              help="The same amount every month. It carries over between the Shadow "
                                   "and Roth pages.",
                              on_change=_write_back, args=(wkey, DOLLARS_KEY))


def clear() -> None:
    for k in (MODE_KEY, DOLLARS_KEY, SET_MODE_KEY):
        st.session_state.pop(k, None)
