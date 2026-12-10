"""Teammate feedback 2026-12-09: copy and page links on Home and How to use, and the Spending order."""
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import core.prices as prices

HOME = "app_pages/home.py"
GUIDE = "app_pages/guide.py"
SPENDING = "app_pages/spending.py"


@pytest.fixture(autouse=True)
def fake_prices(monkeypatch):
    def fake(ticker, start):
        return pd.Series(100.0 + pd.RangeIndex(0, 2000).to_numpy() * 0.05,
                         index=pd.bdate_range(start, periods=2000), dtype=float)

    monkeypatch.setattr(prices, "fetch_adjusted_close", fake)
    monkeypatch.setattr(prices, "fetch_history",
                        lambda t, years: fake(t, pd.Timestamp.today() - pd.DateOffset(years=years)))


def _app():
    return AppTest.from_file("../streamlit_app.py", default_timeout=90).run()


def _block(block, key):
    if getattr(block, "key", None) == key:
        return block
    for child in getattr(block, "children", {}).values():
        found = _block(child, key)
        if found is not None:
            return found
    return None


def _elements(block):
    """Every leaf element under a block, in page order."""
    out = []
    for child in getattr(block, "children", {}).values():
        if hasattr(child, "children"):
            out += _elements(child)
        else:
            out.append(child)
    return out


def _step(at, key):
    """(texts, [(label, page)]) for one step container, in page order."""
    box = _block(at.main, key)
    assert box is not None, key
    texts, links = [], []
    for el in _elements(box):
        if el.type == "page_link":
            links.append((el.proto.label, el.proto.page))
        elif hasattr(el, "value") and isinstance(el.value, str):
            texts.append(el.value)
    return texts, links


def _page_of(link_page):
    return link_page.rsplit("/", 1)[-1].removesuffix(".py")


def _targets(links):
    return [(label, _page_of(page)) for label, page in links]


def _guide():
    at = _app()
    at.switch_page(GUIDE).run()
    assert not at.exception
    return at


def _home():
    at = _app()
    assert not at.exception
    return at


# --- How to use ---------------------------------------------------------------------------------

def test_guide_step_1_text_names_upload_sample_and_playground():
    texts, links = _step(_guide(), "guide_step_1")
    assert "Upload a CSV or PDF file, generate a sample statement, or plug in numbers in the Playground." in texts
    assert not any("Try the Playground with practice money, or load your own bank file." in t for t in texts)
    assert _targets(links) == [("Go to Playground", "playground")]


def test_guide_step_2_starts_with_the_bank_file_condition():
    texts, links = _step(_guide(), "guide_step_2")
    want = ("If uploading a bank file, upload a CSV from your bank or card (a text PDF also works, CSV is best), "
            "check the columns the app guessed, then press Load transactions. Or press Use the sample statement to try "
            "a fictional one.")
    assert want in texts
    assert _targets(links) == [("Go to Upload", "upload")]


def test_guide_step_4_adds_the_playground_line_and_two_buttons_in_order():
    texts, links = _step(_guide(), "guide_step_4")
    assert any(t.endswith(" If using typed amounts, check out the Playground.") for t in texts)
    assert any(t.startswith("The Shadow portfolio shows what your wants would be worth in a fund.") for t in texts)
    assert _targets(links) == [("Go to Shadow", "shadow"), ("Go to Roth calculator", "roth"),
                               ("Go to Playground", "playground")]


# --- Home ---------------------------------------------------------------------------------------

def test_home_step_1_adds_the_spending_breakdown_line():
    texts, links = _step(_home(), "home_step_1")
    assert ("Load a bank file, or use the fictional sample statement. "
            "Double check and make edits on the Spending Breakdown page.") in texts
    assert _targets(links) == [("Go to Upload", "upload")]


def test_home_step_2_has_shadow_and_roth_links_then_playground_line_and_link():
    texts, links = _step(_home(), "home_step_2")
    assert "Watch it in index funds with real prices, or in a Roth IRA." in texts
    assert texts.index("Watch it in index funds with real prices, or in a Roth IRA.") < \
        texts.index("If using typed amounts, check out the Playground.")
    assert _targets(links) == [("Try the Shadow Portfolio", "shadow"), ("Try the Roth calculator", "roth"),
                               ("Try the Playground", "playground")]


def test_home_step_2_playground_line_sits_between_the_roth_and_playground_links():
    box = _block(_home().main, "home_step_2")
    order = []
    for el in _elements(box):
        if el.type == "page_link":
            order.append(el.proto.label)
        elif getattr(el, "value", None) == "If using typed amounts, check out the Playground.":
            order.append("LINE")
    assert order == ["Try the Shadow Portfolio", "Try the Roth calculator", "LINE", "Try the Playground"]


def test_home_step_3_says_proof_recomputes_and_offers_the_excel_file():
    texts, links = _step(_home(), "home_step_3")
    assert ("Proof recomputes formulas a second way. See the status of live checks or download an Excel file "
            "to check yourself.") in texts
    assert not any("Every number shows its formula" in t for t in texts)
    assert _targets(links) == [("See the Proof page", "proof")]


def test_home_hero_playground_link_is_kept():
    box = _block(_home().main, "home_playground")
    assert _targets(_step(_home(), "home_playground")[1]) == [("Try the Playground", "playground")]
    assert box is not None


# --- Spending -----------------------------------------------------------------------------------

def test_spending_shows_your_categories_above_cancel_a_subscription():
    at = _app()
    at.button(key="home_sample").click().run()
    assert not at.exception
    heads = [s.value for s in at.subheader]
    assert "Your categories" in heads and "Cancel a subscription" in heads
    assert heads.index("Your categories") < heads.index("Cancel a subscription")
    assert at.session_state["transactions"] is not None
