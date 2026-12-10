"""The "Need help?" panel: one button on every page, four tabs, a search box. No network anywhere."""
import sys
from datetime import date

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from core import help as helpmod
from core import proof, tvm


def test_saved_entry_lists_the_fixed_app_map():
    entry = next(e for e in helpmod.all_entries({}) if e["title"] == helpmod.SAVED)
    assert "the fixed app map" in entry["text"]

PAGES = ["home", "guide", "faq", "upload", "spending", "shadow", "roth", "playground", "proof"]
TABS = ["How is this verified?", "When were prices last updated?", "How do I...?", "Explain a concept"]


def _boom(*_a, **_k):
    raise AssertionError("the help panel must never fetch prices")


@pytest.fixture
def no_network(monkeypatch):
    """Every price function and yfinance itself raise, so any fetch fails the test loudly."""
    from core import prices
    for name in ("fetch_adjusted_close", "fetch_many", "fetch_history", "fetch_risk_free"):
        monkeypatch.setattr(prices, name, _boom)
    monkeypatch.setitem(sys.modules, "yfinance", None)  # `import yfinance` raises ImportError


def _fake_series(ticker, start):
    return pd.Series(100.0 + pd.RangeIndex(0, 3000).to_numpy() * 0.01,
                     index=pd.bdate_range(start, periods=3000), dtype=float)


@pytest.fixture
def fake_prices(monkeypatch):
    """Some pages (the Playground) fetch prices on their own; give them made-up closes, no network."""
    from core import prices
    monkeypatch.setattr(prices, "fetch_adjusted_close", _fake_series)
    monkeypatch.setattr(prices, "fetch_many", lambda tickers, start: {t: _fake_series(t, start) for t in tickers})
    monkeypatch.setattr(prices, "fetch_history",
                        lambda ticker, years=10: _fake_series(ticker, pd.Timestamp.today() - pd.DateOffset(years=years)))
    monkeypatch.setitem(sys.modules, "yfinance", None)


@pytest.fixture(autouse=True)
def _clear_caches():
    st.cache_data.clear()
    yield
    st.cache_data.clear()


def _app(**state):
    at = AppTest.from_file("../streamlit_app.py", default_timeout=90)
    for k, v in state.items():
        at.session_state[k] = v
    return at.run()


def _panel(at):
    return at.get_by_key("need_help")


def _tab(at, label):
    """The four tabs now live on the FAQ page."""
    at.switch_page("app_pages/faq.py").run()
    assert not at.exception, at.exception
    return next(t for t in at.tabs if t.label == label)


def test_faq_page_has_search_and_four_tabs(no_network):
    at = _app()
    at.switch_page("app_pages/faq.py").run()
    assert not at.exception, at.exception
    assert at.text_input(key="faq_search")
    assert [t.label for t in at.tabs if t.label in TABS] == TABS
    at.text_input(key="faq_search").set_value("annuity due").run()
    assert not at.exception, at.exception
    assert any("Annuity due" in m.value for m in at.markdown)


def test_panel_links_to_faq_and_has_no_tabs(no_network):
    at = _app()
    assert not [t for t in at.tabs if t.label in TABS]
    assert at.get_by_key("need_help_faq_link")


def _text(block):
    return "\n".join(m.value for m in block.markdown) + "\n" + "\n".join(c.value for c in block.caption)


def test_button_is_on_every_page(fake_prices):
    at = _app()
    for page in PAGES:
        at.switch_page(f"app_pages/{page}.py").run()
        assert not at.exception, (page, at.exception)
        assert _panel(at).type == "popover", page
        assert at.get_by_key("need_help_faq_link"), page


def test_verified_tab_lists_every_check_with_its_how_text(no_network):
    at = _app()
    text = _text(_tab(at, TABS[0]))
    names = [c.name for c in proof.run_free_checks()]
    assert all(n.replace("$", "\\$") in text for n in names[:2])
    assert "Shadow: VOO value vs a brute-force loop" in text  # a check that needs a file
    assert "Open Proof to run the checks." in text
    assert "$" not in text.replace("\\$", "")  # every dollar sign is escaped


def test_verified_tab_shows_todays_proof_result_from_session(no_network):
    at = _app(_proof_last={"date": "2026-12-09", "passed": 8, "total": 8})
    text = _text(_tab(at, TABS[0]))
    assert "8 of 8" in text and "2026-12-09" in text
    assert "Open Proof to run the checks." not in text


def test_prices_tab_says_so_plainly_when_nothing_was_fetched(no_network):
    at = _app()
    text = _text(_tab(at, TABS[1]))
    assert "No prices fetched yet" in text
    assert "Yahoo Finance adjusted closes, cached for one hour." in text


def test_prices_tab_shows_ticker_and_latest_close_date(no_network):
    at = _app(_prices_seen={"VOO": "2026-12-08", "BND": "2026-12-07"})
    text = _text(_tab(at, TABS[1]))
    assert "VOO" in text and "2026-12-08" in text and "BND" in text and "2026-12-07" in text
    assert "No prices fetched yet" not in text


def test_how_do_i_tab_has_every_guide_step(no_network):
    at = _app()
    text = _text(_tab(at, TABS[2]))
    for head, body, _links in helpmod.STEPS:
        assert head in text and body.replace("$", "\\$") in text
    assert "app_pages/guide.py" in text  # the source


def test_guide_page_uses_the_shared_steps(no_network):
    at = _app()
    at.switch_page("app_pages/guide.py").run()
    assert not at.exception
    heads = [s.value for s in at.subheader]
    assert [h for h, _b, _l in helpmod.STEPS] == [h for h in heads if h in {s[0] for s in helpmod.STEPS}]


def test_concept_tab_covers_every_topic(no_network):
    at = _app()
    text = _text(_tab(at, TABS[3]))
    for topic in ("Time value of money", "Future value of an annuity", "Annuity due", "APR vs effective rate",
                  "Real vs nominal", "XIRR", "CAGR", "Diversification", "Volatility drag", "Monte Carlo",
                  "Roth IRA limit", "5-year projection"):
        assert topic in text, topic


def test_roth_entry_numbers_come_from_the_constants(no_network):
    text = _text(_tab(_app(), TABS[3]))
    assert f"{tvm.IRA_LIMIT_2026:,.0f}" == "7,500" and f"{tvm.IRA_CATCHUP_2026:,.0f}" == "1,100"
    assert "7,500" in text and "1,100" in text


def test_roth_entry_follows_a_changed_constant(monkeypatch):
    monkeypatch.setattr(tvm, "IRA_LIMIT_2026", 9_999.0)
    hits = helpmod.answer("roth ira limit", {})
    assert hits and "9,999" in hits[0][1]


def test_answer_finds_annuity_due_with_a_source():
    hits = helpmod.answer("annuity due", {})
    assert hits
    title, text, source = hits[0]
    assert "nnuity due" in title and source and "(1 + r)" in text


def test_answer_finds_verified_with_a_source():
    hits = helpmod.answer("Verified", {})
    assert hits and all(len(h) == 3 and h[2] for h in hits)
    assert any("verified" in h[0].lower() for h in hits)


@pytest.mark.parametrize("query", ["can I upload a pdf", "excel file upload"])
def test_pdf_and_excel_upload_questions_find_the_files_answer(query):
    hits = helpmod.answer(query, {})
    assert hits and hits[0][0] == helpmod.FILES, [h[0] for h in hits[:3]]


def test_files_answer_says_excel_is_not_accepted_and_has_no_xlsx_claim():
    text = next(t for title, t, _src in helpmod.answer("excel file upload", {}) if title == helpmod.FILES)
    assert "Excel files are not accepted" in text, text
    assert "(.xlsx)" not in text and "reads the first sheet" not in text, text


def test_answer_is_case_insensitive_and_empty_for_nothing():
    assert helpmod.answer("ANNUITY DUE", {}) == helpmod.answer("annuity due", {})
    assert helpmod.answer("", {}) == []
    assert helpmod.answer("   ", {}) == []
    assert helpmod.answer("zzzqqq", {}) == []


def test_answer_reads_session_context():
    ctx = {"proof": {"date": "2026-12-09", "passed": 3, "total": 3}, "prices_seen": {"VOO": "2026-12-08"}}
    prices_hit = helpmod.answer("prices updated", ctx)
    assert any("VOO" in t and "2026-12-08" in t for _title, t, _src in prices_hit)
    proof_hit = helpmod.answer("verified", ctx)
    assert any("3 of 3" in t for _title, t, _src in proof_hit)


def test_search_box_shows_answers_with_their_source(no_network):
    at = _app()
    at.switch_page("app_pages/faq.py").run()
    at.text_input(key="faq_search").set_value("annuity due").run()
    assert not at.exception
    text = _text(at.main)
    assert "Annuity due" in text and "core/tvm.py" in text


def test_search_with_no_match_says_so(no_network):
    at = _app()
    at.switch_page("app_pages/faq.py").run()
    at.text_input(key="faq_search").set_value("zzzqqq").run()
    assert not at.exception
    assert "Nothing found" in _text(at.main)


def test_help_never_fetches_even_with_everything_open(no_network):
    at = _app(_prices_seen={"VOO": "2026-12-08"}, _proof_last={"date": "2026-12-09", "passed": 8, "total": 8})
    at.switch_page("app_pages/faq.py").run()
    at.text_input(key="faq_search").set_value("prices").run()
    assert not at.exception


def test_proof_page_stores_a_summary_for_the_panel(monkeypatch):
    from core import prices

    def fake(ticker, start):
        return pd.Series(100.0 + pd.RangeIndex(0, 2000).to_numpy() * 0.01,
                         index=pd.bdate_range(start, periods=2000), dtype=float)

    monkeypatch.setattr(prices, "fetch_many", lambda tickers, start: {t: fake(t, start) for t in tickers})
    at = AppTest.from_file("../streamlit_app.py", default_timeout=90).run()
    at.switch_page("app_pages/upload.py").run()
    at.button(key="use_sample").click().run()
    at.switch_page("app_pages/proof.py").run()
    assert not at.exception
    last = at.session_state["_proof_last"]
    assert last["total"] == 8 and last["passed"] == 8 and last["date"] == date.today().isoformat()


def test_proof_without_a_file_stores_the_free_checks_summary(no_network):
    at = _app()
    at.switch_page("app_pages/proof.py").run()
    assert not at.exception
    last = at.session_state["_proof_last"]
    assert (last["passed"], last["total"]) == (3, 3)


def test_fetch_path_notes_the_last_close_even_on_a_cache_hit(monkeypatch):
    """Recorded outside the cached body: a second run is a cache hit and must still record."""
    import types

    calls = []
    idx = pd.to_datetime(["2026-12-04", "2026-12-07"])

    class FakeTicker:
        def __init__(self, t):
            calls.append(t)

        def history(self, **_k):
            return pd.DataFrame({"Close": [1.0, 2.0]}, index=idx)

    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=FakeTicker))

    def app():
        import pandas as pd
        import streamlit as st
        from core import prices
        prices.fetch_adjusted_close("VOO", pd.Timestamp("2026-12-01"))
        st.write(st.session_state["_prices_seen"])

    at = AppTest.from_function(app, default_timeout=30).run()
    assert not at.exception, at.exception
    assert at.session_state["_prices_seen"] == {"VOO": "2026-12-07"}
    at.session_state["_prices_seen"] = {}
    at.run()
    assert len(calls) == 1  # second run came from the cache
    assert at.session_state["_prices_seen"] == {"VOO": "2026-12-07"}


def test_ai_question_limit_constant():
    from core import help as h
    assert h.HELP_AI_QUESTION_LIMIT == 30
