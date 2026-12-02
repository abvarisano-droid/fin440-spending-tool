import pandas as pd
import streamlit as st

from core import ingest, invest, tvm, ui
from core import playground as pg
from core import state
from core.portfolios import PRESETS
from core.prices import fetch_adjusted_close
from core.suggest import first_year_over

# The amount card reuses the Playground's price path and the Roth page's own defaults.
FUND_YEARS = "5 years"                          # one of core.playground.PERIODS
FUND_CHOICES = ["VOO", "QQQ", "BND", pg.MIX]    # 60/40 comes last, like the Playground
ROTH_AGE, ROTH_RETIRE = 21, 65                  # the Roth page's default ages
ROTH_RATE = pg.TYPICAL                          # 7%, the Roth page's default return (assumed, not promised)

# st.video cannot set playsinline (an iPhone would open the loop full screen), so this small script sets it
# and keeps the loop muted and playing. It only touches the video inside the Home demo frame.
PLAYSINLINE_JS = """<script>
(function () {
  var still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  function fix() {
    var v = document.querySelector('.st-key-home_media video');
    if (!v || v.dataset.inline) return;
    v.dataset.inline = '1';
    v.setAttribute('playsinline', '');
    v.setAttribute('aria-label', 'Demo: entering an amount and watching it grow');
    v.playsInline = true; v.muted = true; v.loop = true;
    if (still) { v.autoplay = false; v.pause(); return; }   // reduced motion shows the still instead
    v.autoplay = true;
    var p = v.play(); if (p && p.catch) p.catch(function () {});
  }
  fix();
  if (window.__ssInline) return;      // one observer per tab, however often Home is visited
  window.__ssInline = true;
  new MutationObserver(fix).observe(document.body, {childList: true, subtree: true});
})();
</script>"""

TRUST_LINE =("Your file is kept in this session's memory on the server and is never saved. Only fund tickers "
              "and dates go to Yahoo Finance for prices. Fonts load from Google Fonts.")
DISCLAIMER = ("A FIN 440 class project, for learning only. Not financial advice. Past returns don't promise "
              "future ones.")


def _day(d: pd.Timestamp) -> str:
    """Dec 2, 2026 (no leading zero on the day)."""
    return f"{d:%b} {d.day}, {d:%Y}"


def _funds_result(once: float, monthly: float) -> None:
    """KPIs for the picked fund: the Playground's buys and prices over the last FUND_YEARS."""
    fund = st.pills("Fund", FUND_CHOICES, default="VOO", format_func=lambda t: f"{t} · {pg.FUNDS[t]}",
                    key="home_fund", label_visibility="collapsed")    # the picks are self-evident; saves a row
    if not fund:
        st.info("Pick a fund to see what the money would be worth.")
        return
    if once == 0 and monthly == 0:
        st.info("Put in a lump sum, a monthly amount, or both.")
        return
    start = pg.start_date(pg.PERIODS[FUND_YEARS])
    try:
        buys = pg.practice_buys(start, pd.Timestamp.today().normalize(), once, monthly)
        with st.spinner("Getting prices..."):
            since = start - pd.Timedelta(days=7)
            if fund == pg.MIX:
                results, _ = pg.race(buys, {}, {t: fetch_adjusted_close(t, since) for t in PRESETS[pg.MIX_NAME]})
            else:
                results, _ = pg.race(buys, {fund: fetch_adjusted_close(fund, since)})
    except (RuntimeError, ValueError) as exc:
        st.error(str(exc))
        return
    r = results[fund]
    ui.kpi_row("home_amount_kpis", [
        dict(label="You put in", value=f"${r.invested:,.0f}", help=f"{len(buys)} buys from {_day(start)}."),
        dict(label="Worth today", value=f"${r.value:,.0f}",
             delta=f"{'+' if r.gain >= 0 else '-'}${abs(r.gain):,.0f} ({r.simple_return:+.1%})",
             help=f"A look-back: what it would be worth now in {fund}, if the same buys had been made over "
                  f"the last {FUND_YEARS}."),
    ])
    st.caption(f":material/info: A look-back, not a forecast: real Yahoo Finance prices for the last "
               f"{FUND_YEARS}, dividends reinvested, no fees or taxes. Priced as of {_day(r.as_of)}. "
               "Past returns don't promise future ones.")
    if fund == pg.MIX:
        st.caption("60/40: each buy is split 60% VOO and 40% BND on the same day, never rebalanced.")
    st.page_link("app_pages/playground.py", label="Race more funds in the Playground", icon=":material/show_chart:")


def _roth_result(once: float, monthly: float) -> None:
    """KPIs for a Roth: the Roth page's engine and defaults, the IRA cap applied."""
    proj = tvm.roth_projection(ROTH_AGE, ROTH_RETIRE, float(monthly), ROTH_RATE, float(once))
    final = proj.iloc[-1]
    ui.kpi_row("home_amount_kpis", [
        dict(label="You put in", value=f"${final['total_contributed'] + once:,.0f}",
             help=f"Your one-time amount plus the monthly amount for {ROTH_RETIRE - ROTH_AGE} years."),
        dict(label=f"At {ROTH_RETIRE}", value=f"${final['balance']:,.0f}",
             help="In today's dollars, at the assumed return."),
    ])
    cap = tvm.annual_limit(ROTH_AGE) / 12
    st.caption(f":material/info: Assumed {ROTH_RATE:.0%} a year after inflation, age {ROTH_AGE} to {ROTH_RETIRE}, "
               f"no taxes on growth. 2026 IRA limit: \\${tvm.IRA_LIMIT_2026:,.0f} a year, "
               f"\\${tvm.IRA_LIMIT_2026 + tvm.IRA_CATCHUP_2026:,.0f} from age {tvm.CATCHUP_AGE} "
               f"({tvm.IRA_LIMIT_SOURCE}).")
    if monthly > cap:
        st.caption(f":material/info: \\${monthly:,.0f}/month is over the limit, so it counts as \\${cap:,.2f}/month.")
    if first_year_over(once, min(monthly, cap)):
        st.caption(f":material/info: The first year is over the \\${tvm.IRA_LIMIT_2026:,.0f} limit. A real Roth "
                   "stops at the limit.")
    st.page_link("app_pages/roth.py", label="More in the Roth calculator", icon=":material/savings:")


@st.fragment
def amount_card() -> None:
    """Only this card reruns when an amount, the target or the fund changes."""
    with ui.section("home_amount"):
        st.subheader("Just enter an amount")
        once, monthly, suggested = invest.amounts(use_suggestion=True)
        # the shared amount fills the boxes on every run (widget state alone is dropped between pages)
        st.session_state["home_once"] = int(min(round(once), invest.MAX_ONCE))
        st.session_state["home_monthly"] = int(min(round(monthly), invest.MAX_MONTHLY))
        shown = (st.session_state["home_once"], st.session_state["home_monthly"])
        edited = dict(on_change=invest.write_back_amounts, args=("home_once", "home_monthly", shown[1]))
        c1, c2 = st.columns(2)
        once_in = c1.number_input("Put in once ($)", 0, invest.MAX_ONCE, step=100, key="home_once", **edited)
        monthly_in = c2.number_input("Plus each month ($)", 0, int(invest.MAX_MONTHLY), step=25,
                                     key="home_monthly", **edited)
        if suggested:
            st.caption("Suggested from your file")
        into = st.segmented_control("Into", ["Funds", "Roth"], default="Funds", key="home_into")
        if into == "Roth":
            _roth_result(float(once_in), float(monthly_in))
        else:
            _funds_result(float(once_in), float(monthly_in))


with st.container(key="home_hero"):
    with st.container(key="home_copy"):
        st.title("See what your money could grow into")
        st.write("Type an amount or load your bank file. Spend Shadow shows what it would be worth in an "
                 "index fund or a Roth IRA, and the math to check it.")
        with st.container(horizontal=True, key="home_cta"):
            st.page_link("app_pages/upload.py", label="Load my bank file", icon=":material/upload:")
            st.page_link("app_pages/guide.py", label="How to use", icon=":material/menu_book:")
    amount_card()
    # the optional demo: a short muted loop, else a still, else nothing (never the long tutorial)
    # The right column (1000px and up) holds the demo frame with the three steps under it; on a phone
    # the order is copy, amount, demo, steps. A caption becomes the img alt text (CSS hides it).
    with st.container(key="home_side"):
        if state.DEMO_VIDEO.exists():
            with st.container(key="home_media"):
                st.video(str(state.DEMO_VIDEO), autoplay=True, muted=True, loop=True)
                if state.LANDING_POSTER.exists():    # the still, shown by CSS only under reduced motion
                    st.image(str(state.LANDING_POSTER), caption="Still from the demo loop")
        elif state.LANDING_POSTER.exists():
            with st.container(key="home_media"):
                st.image(str(state.LANDING_POSTER), caption="Still from the demo loop")
        with st.container(key="home_steps"):
            cols = st.columns(3)
            steps = [("1. Load or type", "Load a bank file, or just type an amount you'd put in."),
                     ("2. See it grow", "Watch it in index funds with real prices, or in a Roth IRA."),
                     ("3. Check the math", "Every number shows its formula, and Proof recomputes the key ones "
                                           "a second way.")]
            for col, (head, body) in zip(cols, steps):
                with col:
                    st.markdown(f"**{head}**")
                    st.caption(body)

with st.container(key="home_paths"):
    with ui.section("home_file"):
        st.subheader("Load my bank file (optional)")
        st.caption("Your own purchases show what the wants would be worth if invested. Any bank or card CSV works.")
        tx = state.get_transactions()
        if tx is not None:
            st.caption(f"Loaded: {ingest.cell_preview(st.session_state.get(state.SOURCE_KEY, 'your file'))}")
        with st.container(horizontal=True, key="home_file_actions"):
            if tx is None:
                st.page_link("app_pages/upload.py", label="Go to Upload", icon=":material/upload:")
                st.button("Use sample data", icon=":material/science:", key="home_sample",
                          on_click=state.load_sample)
            else:
                st.page_link("app_pages/spending.py", label="See spending breakdown", icon=":material/pie_chart:")
                st.page_link("app_pages/shadow.py", label="See the shadow portfolio", icon=":material/trending_up:")

with st.container(key="home_trust"):
    st.caption(f":material/lock: {TRUST_LINE}")
with st.container(key="home_disclaimer"):
    st.caption(DISCLAIMER)
if state.DEMO_VIDEO.exists():
    st.html(PLAYSINLINE_JS, unsafe_allow_javascript=True)    # outside the 16:10 frame, so it takes no room in it
if state.LANDING_POSTER.exists():
    st.html(state.ALT_FROM_CAPTION_JS, unsafe_allow_javascript=True)
