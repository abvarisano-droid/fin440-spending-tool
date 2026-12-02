"""Price download messages. Yahoo is replaced by a fake, so nothing touches the network."""
import pandas as pd
import pytest
import yfinance

from core import prices


class _EmptyTicker:
    def __init__(self, *args, **kwargs):
        pass

    def history(self, **kwargs):
        return pd.DataFrame()


class _NoCallTicker:
    def __init__(self, *args, **kwargs):
        raise AssertionError("yfinance must not be called")


def _fetch(ticker, start):
    # bypass the st.cache_data wrapper so each test runs the real body
    return prices.fetch_adjusted_close.__wrapped__(ticker, start)


def test_start_after_today_raises_without_a_download(monkeypatch):
    monkeypatch.setattr(yfinance, "Ticker", _NoCallTicker)
    with pytest.raises(RuntimeError, match="Every purchase is dated after today") as err:
        _fetch("VOO", pd.Timestamp("2030-01-15"))
    assert f"{pd.Timestamp.today().normalize():%b %d, %Y}" in str(err.value)
    assert "no price for VOO yet" in str(err.value)


def test_empty_result_with_recent_start_says_no_close_yet(monkeypatch):
    monkeypatch.setattr(yfinance, "Ticker", _EmptyTicker)
    start = pd.Timestamp.today().normalize() - pd.Timedelta(days=2)
    with pytest.raises(RuntimeError) as err:
        _fetch("VOO", start)
    assert str(err.value) == (
        f"No VOO close yet on or after {start:%b %d, %Y}. "
        "The newest purchases are more recent than the latest market close."
    )


def test_empty_result_with_old_start_keeps_ticker_message(monkeypatch):
    monkeypatch.setattr(yfinance, "Ticker", _EmptyTicker)
    with pytest.raises(RuntimeError, match="Check the ticker symbol"):
        _fetch("VOO", pd.Timestamp("2020-01-02"))
