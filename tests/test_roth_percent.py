"""Roth page, "My spending" + "Percent of wants": the monthly amount is the chosen share of the
sample file's average monthly wants (rounded down to the $25 step, at least $25) and never above the
2026 IRA limit spread over 12 months. Hand numbers for the bundled fictional sample:
$3,684.72 of wants over 6 months = $614.12/month, heavy tier, suggested 25%."""
import pytest
from streamlit.testing.v1 import AppTest

from core import edits, tvm
from core.state import spending_only
from core.suggest import first_year_over, monthly_from_share, starting_room, suggest_monthly

SAMPLE_WANTS_TOTAL = 3684.72
SAMPLE_MONTHS = 6
SAMPLE_AVG = SAMPLE_WANTS_TOTAL / SAMPLE_MONTHS   # 614.12
CAP = tvm.IRA_LIMIT_2026 / 12                      # 625.00


# --- the limit the page states --------------------------------------------------------------

def test_ira_limit_and_source_as_stated_in_code():
    assert tvm.IRA_LIMIT_2026 == 7_500.0
    assert tvm.IRA_CATCHUP_2026 == 1_100.0
    assert tvm.CATCHUP_AGE == 50
    assert tvm.IRA_LIMIT_SOURCE == "IRS Notice 2025-67"
    assert CAP == 625.0


# --- monthly_from_share, directly -----------------------------------------------------------

@pytest.mark.parametrize("share, expected", [
    (0.05, 25),    # 30.71 -> 25
    (0.25, 150),   # 153.53 -> 150
    (0.35, 200),   # 214.94 -> 200
    (0.50, 300),   # 307.06 -> 300
    (1.00, 600),   # 614.12 -> 600, never more than the real wants
])
def test_share_of_sample_wants(share, expected):
    assert monthly_from_share(SAMPLE_AVG, share) == expected


def test_zero_percent_keeps_the_documented_25_dollar_floor():
    # The slider's minimum is 5%, so 0% is unreachable on the page. The module's documented contract
    # ("at least $25") and tests/test_suggest.py both keep the floor, so 0% and zero wants give $25.
    assert monthly_from_share(SAMPLE_AVG, 0.0) == 25
    assert monthly_from_share(0.0, 0.5) == 25


def test_cap_hit_equals_the_base_limit_over_12():
    # 100% of $6,000/month is far over the limit, so the result is exactly limit / 12
    assert monthly_from_share(6000.0, 1.0) == CAP
    assert monthly_from_share(6000.0, 0.5) == CAP
    assert monthly_from_share(CAP * 2, 0.5) == CAP          # exactly at the cap before rounding
    assert monthly_from_share(CAP * 2 + 100, 0.5) == CAP    # just over it, still the cap


def test_first_year_total_at_each_share_stays_within_the_limit():
    for share in (0.05, 0.25, 0.50, 1.00):
        monthly = monthly_from_share(SAMPLE_AVG, share)
        start = round(min(SAMPLE_WANTS_TOTAL, starting_room(monthly)), 2)
        assert not first_year_over(start, monthly)
    assert starting_room(monthly_from_share(SAMPLE_AVG, 1.0)) == 300   # 7,500 - 12 x 600


# --- the real page, on the sample -----------------------------------------------------------

def _roth_on_sample():
    at = AppTest.from_file("../streamlit_app.py", default_timeout=60).run()
    at.switch_page("app_pages/upload.py").run()
    at.button(key="use_sample").click().run()
    assert not at.exception
    at.switch_page("app_pages/roth.py").run()
    assert not at.exception and not at.error
    return at


def _balance(start, monthly, years=44, rate=0.07):
    """Closed form, ordinary annuity, APR monthly compounding (age 21 to 65 defaults)."""
    r, n = rate / 12, years * 12
    return start * (1 + r) ** n + monthly * ((1 + r) ** n - 1) / r


def _kpis(at):
    return {m.label: m.value for m in at.metric}


def _text(at):
    return " ".join([c.value for c in at.caption] + [m.value for m in at.markdown]).replace("\\$", "$")


def _expect_page(at, monthly, start):
    put_in = monthly * 12 * 44 + start
    kpis = _kpis(at)
    assert kpis["Balance at 65"] == f"${_balance(start, monthly):,.0f}"
    assert kpis["You put in"] == f"${put_in:,.0f}"
    assert at.number_input(key="roth_start_sp").value == start
    assert f"${monthly:,.0f}/month" in _text(at)
    text = _text(at)
    assert "$7,500 a year" in text and "$8,600 from age 50" in text and "IRS Notice 2025-67" in text
    assert not at.info and not at.warning            # no cap notice, no over-the-limit warning


def test_my_spending_start_box_is_a_starting_amount_not_a_roth_balance():
    at = _roth_on_sample()
    box = at.number_input(key="roth_start_sp")
    assert box.label == "Starting amount ($)"
    assert box.help.startswith("Your wants over the file's months, as if you had invested them.")
    assert "IRA limit" in box.help
    assert "Starting balance" not in _text(at)


def test_page_at_the_suggested_share_matches_the_hand_numbers():
    at = _roth_on_sample()
    sugg = suggest_monthly(SAMPLE_AVG)
    assert (sugg.tier, sugg.share, sugg.monthly) == ("heavy", 0.25, 150)
    assert at.slider(key="roth_pct").value == 25
    assert at.radio(key="roth_invest_mode").value == "Percent of wants"
    text = _text(at)
    assert "$3,684.72 on these over 6 months" in text and "$614.12/month" in text
    _expect_page(at, 150, 3684.72)                    # first year 3,684.72 + 1,800 = 5,484.72


@pytest.mark.parametrize("pct, monthly, start", [
    (5, 25, 3684.72),      # first year 3,984.72
    (50, 300, 3684.72),    # first year 7,284.72
    (100, 600, 300.0),     # first year 7,500, the full limit; start trimmed to 7,500 - 7,200
])
def test_page_at_other_shares_matches_the_hand_numbers(pct, monthly, start):
    at = _roth_on_sample()
    at.slider(key="roth_pct").set_value(pct).run()
    assert not at.exception and not at.error
    _expect_page(at, monthly, start)
    if pct == 100:
        assert "trimmed to $300.00" in _text(at)        # the start is cut to what the limit leaves


def test_percent_slider_help_states_the_minimum():
    at = _roth_on_sample()
    assert "Minimum \\$25 a month." in at.slider(key="roth_pct").help


# --- cap hit and no-wants files on the real page --------------------------------------------

def test_page_caps_at_the_limit_when_wants_are_huge():
    at = _roth_on_sample()
    tx = at.session_state["transactions"]
    at.session_state["transactions"] = tx.assign(amount=tx["amount"] * 10)   # $6,141.20/month of wants
    at.switch_page("app_pages/spending.py").run()
    at.switch_page("app_pages/roth.py").run()
    assert not at.exception and not at.error
    assert at.slider(key="roth_pct").value == 25      # heavy tier: 25% of 6,141.20 = 1,535 raw
    _expect_page(at, 625, 0.0)                        # capped at 7,500 / 12, first year 7,500
    at.slider(key="roth_pct").set_value(5).run()      # 5% of 6,141.20 = 307 -> 300, under the cap
    _expect_page(at, 300, 3900.0)                     # start trimmed to 7,500 - 3,600


def test_page_with_no_wants_does_not_crash_and_says_to_pick_a_category():
    at = _roth_on_sample()
    tx = at.session_state["transactions"]
    at.session_state["transactions"] = tx.assign(category="Other", discretionary=False)
    at.switch_page("app_pages/spending.py").run()
    at.switch_page("app_pages/roth.py").run()
    assert not at.exception and not at.error
    assert edits.want_categories(at.session_state["transactions"]) == []
    assert at.multiselect(key="roth_cats").value == []
    assert any("Pick at least one category" in w.value for w in at.warning)
    # picking the one category there is (all of it, $6,963.81 over 6 months) funds the plan from it
    at.multiselect(key="roth_cats").set_value(["Other"]).run()
    assert not at.exception and not at.error
    spend = spending_only(at.session_state["transactions"])
    avg = float(spend["amount"].sum()) / spend["date"].dt.to_period("M").nunique()
    assert avg > 0
    assert f"${monthly_from_share(avg, suggest_monthly(avg).share):,.0f}/month" in _text(at)
