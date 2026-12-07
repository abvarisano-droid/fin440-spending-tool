import altair as alt
import pandas as pd
import streamlit as st

from core import invest
from core import playground as pg
from core import tvm, ui
from core.portfolios import PRESETS
from core.prices import clean_ticker, fetch_adjusted_close, fetch_history

ui.page_header(
    "Playground",
    lede="Practice money, real prices. No file needed: test an amount in a few funds, race some ETFs, "
         "or see how a Roth could grow from here. Nothing here is advice, and past "
         "returns don't promise future ones.",
)

test_tab, etf_tab, roth_tab = st.tabs([":material/payments: Test an amount", ":material/show_chart: Race some ETFs",
                                       ":material/savings: Grow a Roth"])

# --- Test an amount: one amount in 2 or 3 picks, side by side -------------------------------------
with test_tab:
    with ui.section("play_test_controls"):
        t1, t2, t3 = st.columns(3)
        # same shared amount as the race tab: re-applied every run, written back on edit
        t_once, t_monthly, t_suggested = invest.amounts(use_suggestion=True)
        st.session_state["play_test_once"] = int(min(round(t_once), invest.MAX_ONCE))
        st.session_state["play_test_monthly"] = int(min(round(t_monthly), invest.MAX_MONTHLY))
        t_edited = dict(on_change=invest.write_back_amounts,
                        args=("play_test_once", "play_test_monthly", st.session_state["play_test_monthly"]))
        t_lump = t1.number_input("Put in once ($)", 0, invest.MAX_ONCE, step=100, key="play_test_once", **t_edited)
        t_month = t2.number_input("Plus each month ($)", 0, int(invest.MAX_MONTHLY), step=25,
                                  key="play_test_monthly", **t_edited)
        if t_suggested:
            t2.caption("Suggested from your file")
        t_period = t3.segmented_control("Over the last", list(pg.PERIODS), default="5 years",
                                        key="play_test_period",
                                        help="The one-time amount goes in on this day; the monthly amount goes in "
                                             "on the 1st of every month after it.")
        t_funds = st.pills("Pick 2 or 3 to compare", list(pg.FUNDS), selection_mode="multi",
                           default=["VOO", "QQQ"], format_func=lambda t: f"{t} · {pg.FUNDS[t]}",
                           key="play_test_funds")
        t_extra = st.text_input("Or type tickers (optional)", max_chars=40, key="play_test_extra",
                                placeholder="e.g. VTI, NVDA")

    picks, bad_typed, too_many = pg.compare_picks(t_funds, t_extra)
    if bad_typed:
        st.warning("Left out because they don't look like tickers: " + ", ".join(f"'{b}'".replace("$", "\\$") for b in bad_typed) + ".")
    if too_many:
        st.warning(f"Pick up to {pg.COMPARE_MAX} to compare side by side.")
    elif not picks:
        st.info("Pick 2 or 3 funds or type tickers above to compare them.")
    elif not t_period:
        st.info("Pick how far back to look.")
    else:
        t_start = pg.start_date(pg.PERIODS[t_period])
        try:
            t_buys = pg.practice_buys(t_start, pd.Timestamp.today().normalize(), t_lump, t_month)
            with st.spinner("Getting prices..."):
                t_since = t_start - pd.Timedelta(days=7)
                t_fetched = {t: fetch_adjusted_close(t, t_since)
                             for t in dict.fromkeys([t for t in picks if t != pg.MIX]
                                                    + (list(PRESETS[pg.MIX_NAME]) if pg.MIX in picks else []))}
            t_results, _ = pg.race(t_buys, {t: t_fetched[t] for t in picks if t != pg.MIX},
                                   {t: t_fetched[t] for t in PRESETS[pg.MIX_NAME]} if pg.MIX in picks else None)
        except (RuntimeError, ValueError) as exc:
            st.error(str(exc))
        else:
            top = max(picks, key=lambda t: t_results[t].value)    # first one on a tie, so one badge
            ui.compare_cards("play_test_results", [
                dict(name=t, label=pg.FUNDS.get(t, "your pick"), worth=f"${t_results[t].value:,.0f}",
                     gain=f"{'+' if t_results[t].gain >= 0 else '-'}${abs(t_results[t].gain):,.0f} "
                          f"({t_results[t].simple_return:+.1%})",
                     put_in=f"${t_results[t].invested:,.0f}", per_year=pg.xirr_cell(t_results[t].xirr),
                     best=len(picks) > 1 and t == top)
                for t in picks
            ])
            if len(picks) == 1:
                st.caption("Pick one more to see them side by side.")
            st.caption(f":material/info: A look-back, not a forecast: adjusted closes from Yahoo Finance, "
                       f"dividends reinvested, no fees or taxes. Priced as of "
                       f"{max(r.as_of for r in t_results.values()):%b %d, %Y}. Past returns don't promise "
                       f"future ones.")
            if pg.MIX in t_results:
                st.caption("60/40: each buy is split 60% VOO and 40% BND on the same day, never "
                           "rebalanced (the same rule as the Shadow page).")

# --- ETFs: the same buys in each fund, real Yahoo prices ------------------------------------
with etf_tab:
    with ui.section("play_controls"):
        c1, c2, c3 = st.columns(3)
        # a typed amount (Home, Roth or here) or the loaded file's suggestion fills the boxes; the
        # shared value is re-applied every run because widget state is dropped between pages
        once_now, monthly_now, suggested = invest.amounts(use_suggestion=True)
        st.session_state["play_lump"] = int(min(round(once_now), invest.MAX_ONCE))
        st.session_state["play_monthly"] = int(min(round(monthly_now), invest.MAX_MONTHLY))
        edited = dict(on_change=invest.write_back_amounts,
                      args=("play_lump", "play_monthly", st.session_state["play_monthly"]))
        lump = c1.number_input("Put in once ($)", 0, invest.MAX_ONCE, step=100, key="play_lump", **edited)
        monthly = c2.number_input("Plus each month ($)", 0, int(invest.MAX_MONTHLY), step=25, key="play_monthly", **edited)
        if suggested:
            c2.caption("Suggested from your file")
        period = c3.segmented_control("Starting", list(pg.PERIODS), default="5 years", key="play_period",
                                      help="The lump sum goes in on this day; the monthly amount goes in "
                                           "on the 1st of every month after it.")
        funds = st.pills("Funds to race (up to 4)", list(pg.FUNDS), selection_mode="multi",
                         default=["VOO", "QQQ", "BND"], format_func=lambda t: f"{t} · {pg.FUNDS[t]}",
                         key="play_funds")
        extra_raw = st.text_input("Add any ticker (optional)", max_chars=10, key="play_extra",
                                  placeholder="e.g. VTI, NVDA, ARKK")

    tickers = list(dict.fromkeys(list(funds or [])))
    if extra_raw.strip():
        extra = clean_ticker(extra_raw)
        if extra is None:
            st.warning(f"'{extra_raw}' doesn't look like a ticker, so it was left out.")
        elif extra not in tickers:
            tickers.append(extra)
    if not tickers:
        st.info("Pick at least one fund above to start the race.")
    elif len(tickers) > pg.MAX_FUNDS:
        st.warning(f"Up to {pg.MAX_FUNDS} funds at once keeps the graph readable. Unpick one.")
    elif not period:
        st.info("Pick when the money starts.")
    else:
        start = pg.start_date(pg.PERIODS[period])
        try:
            buys = pg.practice_buys(start, pd.Timestamp.today().normalize(), lump, monthly)
            with st.spinner("Getting prices..."):
                since = start - pd.Timedelta(days=7)
                fetched = {t: fetch_adjusted_close(t, since)
                           for t in dict.fromkeys([t for t in tickers if t != pg.MIX]
                                                  + (list(PRESETS[pg.MIX_NAME]) if pg.MIX in tickers else []))}
            prices = {t: fetched[t] for t in tickers if t != pg.MIX}
            mix_prices = {t: fetched[t] for t in PRESETS[pg.MIX_NAME]} if pg.MIX in tickers else None
            results, lines = pg.race(buys, prices, mix_prices)
        except (RuntimeError, ValueError) as exc:
            st.error(str(exc))
        else:
            put_in = max(r.invested for r in results.values())
            best = max(results, key=lambda t: results[t].value)
            b = results[best]
            st.success(f":material/emoji_events: **{best} wins.** \\${b.invested:,.0f} put in since "
                       f"{start:%b %Y} would be worth **\\${b.value:,.0f}** today "
                       f"({b.simple_return:+.1%}).")
            ui.kpi_row("play_kpis", [dict(label="You put in", value=f"${put_in:,.0f}",
                                          help=f"{len(buys)} buys from {start:%b %d, %Y}.")] + [
                dict(label=f"In {t}", value=f"${r.value:,.0f}",
                     delta=f"{'+' if r.gain >= 0 else '-'}${abs(r.gain):,.0f} ({r.simple_return:+.1%})")
                for t, r in results.items()
            ])
            with ui.section("play_chart", "How it grew"):
                ui.chart(
                    alt.Chart(lines).mark_line().encode(
                        x=alt.X("date:T", title=None, axis=alt.Axis(format="%b %Y", labelOverlap=True)),
                        y=alt.Y("value:Q", title="Worth ($)", axis=alt.Axis(format="$,.0f")),
                        color=alt.Color("name:N"),
                        strokeDash=alt.condition(alt.datum.name == pg.PUT_IN, alt.value([5, 4]), alt.value([1, 0])),
                        tooltip=[alt.Tooltip("date:T", title="Date", format="%b %d, %Y"),
                                 alt.Tooltip("name:N", title="Line"),
                                 alt.Tooltip("value:Q", title="Worth", format="$,.2f")],
                    ),
                    key="play_line",
                )
                table = pd.DataFrame([
                    {"Fund": f"{t} · {pg.FUNDS.get(t, 'your pick')}", "Worth now": r.value, "Gain": r.gain,
                     "Return": r.simple_return * 100, "Per year (XIRR)": pg.xirr_cell(r.xirr)}
                    for t, r in sorted(results.items(), key=lambda kv: -kv[1].value)
                ])
                st.dataframe(table, hide_index=True, key="play_table", column_config={
                    "Worth now": st.column_config.NumberColumn(format="dollar"),
                    "Gain": st.column_config.NumberColumn(format="dollar"),
                    "Return": st.column_config.NumberColumn(format="%.1f%%"),
                    "Per year (XIRR)": st.column_config.TextColumn(),
                })
                with st.container(key="swipe_hint_play"):
                    st.caption(":material/swipe: Swipe the table sideways for more columns.")
                st.caption(f":material/info: Adjusted closes from Yahoo Finance, dividends reinvested, no fees "
                           f"or taxes. Priced as of {b.as_of:%b %d, %Y}.")
                if pg.MIX in results:
                    st.caption("60/40: each buy is split 60% VOO and 40% BND on the same day, never "
                               "rebalanced (the same rule as the Shadow page).")

# --- Roth: the same monthly amount at a few returns --------------------------------------------
with roth_tab:
    with ui.section("play_roth_controls"):
        r1, r2, r3 = st.columns(3)
        r_monthly = r1.number_input("Per month ($)", 25, 625, 200, step=25, key="play_roth_monthly",
                                    help="Capped at $625/month, the $7,500 yearly IRA limit.")
        r_age = r2.number_input("Starting age", 16, 70, 21, key="play_roth_age")
        r_retire = r3.number_input("Retire at", 30, 90, 65, key="play_roth_retire")
        pace_fund = st.pills("Also try a fund's last-10-year pace", [t for t in pg.FUNDS if t != pg.MIX],
                             default="VOO",
                             format_func=lambda t: f"{t} · {pg.FUNDS[t]}", key="play_roth_fund")

    if r_retire <= r_age:
        st.error("Retire at must be after the starting age.")
    else:
        scenarios = {f"Cautious {pg.CAUTIOUS:.0%}": pg.CAUTIOUS, f"Typical {pg.TYPICAL:.0%}": pg.TYPICAL}
        if pace_fund:
            try:
                pace = pg.cagr(fetch_history(pace_fund, 10))
            except RuntimeError as exc:
                pace = None
                st.warning(str(exc))
            if pace is not None:
                scenarios[f"{pace_fund} pace {pace:.1%}"] = pace
        helps = {f"Cautious {pg.CAUTIOUS:.0%}": "A safer mix with more bonds.",
                 f"Typical {pg.TYPICAL:.0%}": "Close to the stock market's long-run average after inflation, "
                                              "the same default as the Roth page."}
        frames, kpis = [], []
        for name, rate in scenarios.items():
            proj = tvm.roth_projection(int(r_age), int(r_retire), float(r_monthly), rate)
            frames.append(proj.assign(name=name)[["age", "name", "balance"]])
            kpis.append(dict(label=name, value=f"${proj['balance'].iloc[-1]:,.0f}", help=helps.get(
                name, "What you'd have if this fund's last 10 years repeated every year until you retire. "
                      "A hot decade rarely repeats for 40 years, and this number isn't adjusted for inflation.")))
        put = float(proj["total_contributed"].iloc[-1])
        ui.kpi_row("play_roth_kpis", [dict(label="You put in", value=f"${put:,.0f}",
                                           help="Same for every line: only the return changes.")] + kpis)
        with ui.section("play_roth_chart", f"Balance by age, \\${r_monthly:,.0f} a month"):
            ui.chart(
                alt.Chart(pd.concat(frames, ignore_index=True)).mark_line().encode(
                    x=alt.X("age:Q", title="Age", scale=alt.Scale(zero=False)),
                    y=alt.Y("balance:Q", title="Balance ($)", axis=alt.Axis(format="$,.0f")),
                    color=alt.Color("name:N"),
                    tooltip=[alt.Tooltip("age:Q", title="Age"), alt.Tooltip("name:N", title="Return"),
                             alt.Tooltip("balance:Q", title="Balance", format="$,.0f")],
                ),
                key="play_roth_line",
            )
            st.caption(":material/info: Monthly deposits at the end of each month, APR compounding, no taxes "
                       "on growth (that's the Roth). A fund's 10-year pace is its past, not a promise, and the "
                       "pace line isn't adjusted for inflation.")
