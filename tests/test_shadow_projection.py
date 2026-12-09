"""The Shadow page extends the fund value line five years past the latest close."""
import pandas as pd
from streamlit.testing.v1 import AppTest

CAPTION = "Projection from each fund's history (up to 10 years). Range = 10th to 90th percentile of simulated outcomes. Not a promise; past returns don't predict future ones."


def _fake_prices(ticker, start=None):
    # about 11.5 years of business days ending today, with a steady rise and some wobble
    idx = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=3000)
    n = pd.RangeIndex(len(idx)).to_numpy()
    return pd.Series(100.0 * (1.0004 ** n) * (1 + 0.02 * ((n % 21) - 10) / 10), index=idx, dtype=float)


def _open_shadow(monkeypatch, history=None):
    import core.prices as prices

    monkeypatch.setattr(prices, "fetch_adjusted_close", _fake_prices)
    monkeypatch.setattr(prices, "fetch_history", history or (lambda ticker, years=10: _fake_prices(ticker)))
    at = AppTest.from_file("../streamlit_app.py", default_timeout=90).run()
    at.switch_page("app_pages/upload.py").run()
    at.button(key="use_sample").click().run()
    at.switch_page("app_pages/shadow.py").run()
    return at


def _captions(at):
    return [c.value for c in at.caption]


def test_shadow_page_shows_the_five_year_projection(monkeypatch):
    at = _open_shadow(monkeypatch)
    assert not at.exception, at.exception
    assert not at.error, [e.value for e in at.error]
    caps = _captions(at)
    assert CAPTION in caps
    assert any("in 5 yrs:" in c and "no new deposits" in c for c in caps), caps


def test_projection_chart_stacks_legend_and_splits_end_label(monkeypatch):
    import json

    at = _open_shadow(monkeypatch)
    specs = [json.loads(e.proto.spec) for e in at.get("vega_lite_chart")]
    assert specs, "no vega chart found"
    spec = next(s for s in specs if "layer" in s and any(
        "text" in json.dumps(layer.get("mark", {})) for layer in s["layer"]))
    color = next(layer["encoding"]["color"] for layer in spec["layer"] if "color" in layer.get("encoding", {}))
    assert color["legend"]["columns"] == 1 and color["legend"]["labelLimit"] >= 300
    text = next(layer for layer in spec["layer"] if layer["mark"]["type"] == "text")
    assert text["mark"].get("lineBreak") == "\n"
    assert text["mark"]["align"] == "right"


def test_shadow_page_without_enough_history_keeps_the_old_chart_and_says_why(monkeypatch):
    short = lambda ticker, years=10: _fake_prices(ticker).iloc[-100:]
    at = _open_shadow(monkeypatch, history=short)
    assert not at.exception, at.exception
    caps = _captions(at)
    assert CAPTION not in caps
    assert not any("in 5 yrs:" in c for c in caps)
    assert any("No 5-year projection" in c for c in caps), caps
