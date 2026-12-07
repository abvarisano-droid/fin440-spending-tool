"""Playground "Test an amount" tab: pick 2 or 3 funds, one amount, results side by side.

Prices are faked, so none of this needs the network. Expected numbers are worked by hand.
"""
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import core.prices as prices
from core import invest
from core import playground as pg

PLAYGROUND = "app_pages/playground.py"
TAB_LABEL = ":material/payments: Test an amount"


# --- compare_picks: pure ------------------------------------------------------------------------
def test_compare_max_is_three():
    assert pg.COMPARE_MAX == 3


def test_compare_picks_pills_then_typed_in_order():
    assert pg.compare_picks(["VOO", "QQQ"], "vti") == (["VOO", "QQQ", "VTI"], [], False)


def test_compare_picks_splits_typed_on_commas_and_spaces():
    tickers, rejected, over = pg.compare_picks([], "vti, nvda  arkk")
    assert tickers == ["VTI", "NVDA", "ARKK"] and rejected == [] and over is False


def test_compare_picks_drops_duplicates_keeping_first_place():
    assert pg.compare_picks(["VOO", "QQQ"], "qqq, VOO, vti")[0] == ["VOO", "QQQ", "VTI"]


def test_compare_picks_lists_invalid_typed_entries_and_keeps_the_valid_ones():
    tickers, rejected, over = pg.compare_picks(["VOO"], "vti, $$$, bad!")
    assert tickers == ["VOO", "VTI"]
    assert rejected == ["$$$", "bad!"]
    assert over is False


def test_compare_picks_flags_more_than_three_without_dropping_any():
    tickers, rejected, over = pg.compare_picks(["VOO", "QQQ", "BND"], "vti")
    assert tickers == ["VOO", "QQQ", "BND", "VTI"] and over is True
    assert pg.compare_picks(["VOO", "QQQ", "BND"], "")[2] is False      # exactly three is fine


def test_compare_picks_empty_and_none_inputs():
    assert pg.compare_picks([], "") == ([], [], False)
    assert pg.compare_picks(None, "   ") == ([], [], False)


# --- the tab, headless ---------------------------------------------------------------------------
@pytest.fixture
def fetched(monkeypatch):
    """Every ticker is flat at its base price until the last close, then moves by its factor.
    So a lump of $1,000 with no monthly buys is worth exactly 1,000 x factor, by hand."""
    calls = []
    base = {"VOO": (100.0, 2.0), "QQQ": (50.0, 1.5), "BND": (70.0, 0.9), "VTI": (200.0, 3.0)}

    def fake(ticker, start):
        calls.append(ticker)
        p0, factor = base.get(ticker, (10.0, 1.0))
        s = pd.Series(p0, index=pd.bdate_range(start, periods=2000), dtype=float)
        s.iloc[-1] = p0 * factor
        return s

    monkeypatch.setattr(prices, "fetch_adjusted_close", fake)
    monkeypatch.setattr(prices, "fetch_history",
                        lambda t, years: fake(t, pd.Timestamp.today() - pd.DateOffset(years=years)))
    return calls


def _open():
    at = AppTest.from_file("../streamlit_app.py", default_timeout=90).run()
    at.switch_page(PLAYGROUND).run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _lump_only(at, once=1000):
    at.number_input(key="play_test_once").set_value(once).run()
    at.number_input(key="play_test_monthly").set_value(0).run()
    return at


def _worth(at):
    return [m.value for m in at.metric if m.label == "Worth today"]


def test_test_an_amount_is_the_first_tab(fetched):
    at = _open()
    assert [t.label for t in at.tabs][:3] == [TAB_LABEL, ":material/show_chart: Race some ETFs",
                                              ":material/savings: Grow a Roth"]


def test_defaults_are_voo_and_qqq_five_years_with_the_shared_amounts(fetched):
    at = _open()
    assert at.number_input(key="play_test_once").value == invest.DEFAULT_ONCE
    assert at.number_input(key="play_test_monthly").value == invest.DEFAULT_MONTHLY
    assert at.session_state["play_test_period"] == "5 years"
    assert at.session_state["play_test_funds"] == ["VOO", "QQQ"]
    assert at.text_input(key="play_test_extra").placeholder == "e.g. VTI, NVDA"
    assert len(_worth(at)) == 2


def test_cards_show_each_pick_worth_by_hand(fetched):
    at = _lump_only(_open())
    assert not at.error, [e.value for e in at.error]
    # $1,000 once: VOO bought at 100 -> 10 shares, last close 200 = $2,000; QQQ 20 shares x 75 = $1,500
    assert _worth(at) == ["$2,000", "$1,500"]
    deltas = [m.delta for m in at.metric if m.label == "Worth today"]
    assert deltas[0].startswith("+$1,000") and "+100.0%" in deltas[0]
    assert deltas[1].startswith("+$500") and "+50.0%" in deltas[1]


def test_cards_match_pg_race_on_the_same_buys_with_monthly_money(fetched):
    at = _open()                                    # defaults: $1,000 once + $100 a month, 5 years
    start = pg.start_date(pg.PERIODS["5 years"])
    buys = pg.practice_buys(start, pd.Timestamp.today().normalize(), 1000, 100)
    since = start - pd.Timedelta(days=7)
    want, _ = pg.race(buys, {t: prices.fetch_adjusted_close(t, since) for t in ("VOO", "QQQ")})
    assert _worth(at) == [f"${want[t].value:,.0f}" for t in ("VOO", "QQQ")]
    put_in = f"${want['VOO'].invested:,.0f}"
    assert sum(put_in in c.value for c in at.caption) >= 2             # "You put in" on both cards


def test_highest_is_marked_once_with_two_picks(fetched):
    at = _lump_only(_open())
    assert [c.value for c in at.caption].count("Highest") == 1


def test_a_tie_marks_only_one_highest_and_does_not_crash(fetched):
    at = _lump_only(_open())
    at.session_state["play_test_funds"] = []
    at.text_input(key="play_test_extra").input("aaa, bbb").run()      # both flat: equal value
    assert not at.exception, [e.value for e in at.exception]
    assert _worth(at) == ["$1,000", "$1,000"]
    assert [c.value for c in at.caption].count("Highest") == 1


def test_one_pick_shows_its_result_and_nudges_for_one_more(fetched):
    at = _lump_only(_open())
    at.session_state["play_test_funds"] = ["VOO"]
    at.run()
    assert _worth(at) == ["$2,000"]
    assert any("one more" in c.value for c in at.caption)
    assert "Highest" not in [c.value for c in at.caption]


def test_no_picks_asks_for_two_or_three(fetched):
    at = _open()
    at.session_state["play_test_funds"] = []
    at.run()
    assert _worth(at) == []
    assert any("Pick 2 or 3" in i.value for i in at.info)


def test_four_picks_warn_and_fetch_nothing(fetched):
    at = _open()
    fetched.clear()
    at.session_state["play_test_funds"] = ["VOO", "QQQ", "SCHD", "XLV"]
    at.run()
    assert any("Pick up to 3 to compare side by side." in w.value for w in at.warning)
    assert _worth(at) == []
    assert "SCHD" not in fetched and "XLV" not in fetched     # the race tab never asks for these


def test_typed_ticker_joins_the_pills_and_a_bad_one_is_named(fetched):
    at = _lump_only(_open())
    at.text_input(key="play_test_extra").input("vti, bad!").run()
    assert any("'bad!'" in w.value for w in at.warning)
    assert _worth(at) == ["$2,000", "$1,500", "$3,000"]          # VTI: 5 shares x 600


def test_amount_typed_here_is_shared_with_the_race_tab(fetched):
    at = _open()
    at.number_input(key="play_test_once").set_value(2500).run()
    at.number_input(key="play_test_monthly").set_value(75).run()
    assert at.session_state[invest.ONCE_KEY] == 2500
    assert at.session_state[invest.MONTHLY_KEY] == 75
    assert at.number_input(key="play_lump").value == 2500
    assert at.number_input(key="play_monthly").value == 75


def test_amount_boxes_use_the_shared_caps(fetched):
    at = _open()
    assert at.number_input(key="play_test_once").max == invest.MAX_ONCE
    assert at.number_input(key="play_test_monthly").max == invest.MAX_MONTHLY


def test_mix_pick_shows_its_rule_caption_and_its_value(fetched):
    at = _lump_only(_open())
    at.session_state["play_test_funds"] = ["VOO", "60/40"]
    at.run()
    assert not at.error, [e.value for e in at.error]
    # $1,000: 60% VOO ($600 -> 6 sh x 200 = 1,200) + 40% BND ($400 -> 5.714.. sh x 63 = 360) = $1,560
    assert _worth(at) == ["$2,000", "$1,560"]
    assert any(c.value.startswith("60/40: each buy is split 60% VOO and 40% BND") for c in at.caption)


def test_caption_says_look_back_source_and_date(fetched):
    at = _lump_only(_open())
    text = " ".join(c.value for c in at.caption)
    assert "A look-back, not a forecast" in text
    assert "Yahoo Finance" in text and "Priced as of" in text
    assert "don't promise future ones" in text


def test_fetch_error_shows_st_error_not_a_crash(monkeypatch, fetched):
    def boom(ticker, start):
        raise RuntimeError("Couldn't get prices for XYZ.")

    at = _open()
    monkeypatch.setattr(prices, "fetch_adjusted_close", boom)
    at.session_state["play_test_funds"] = ["VOO", "QQQ"]
    at.run()
    assert not at.exception
    assert any("Couldn't get prices" in e.value for e in at.error)
