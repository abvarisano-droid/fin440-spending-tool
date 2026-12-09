import altair as alt
import streamlit as st

from core import invest, montecarlo, tvm, ui
from core.edits import ordered_categories, unticked, want_categories
from core.prices import clean_ticker, fetch_history
from core.state import discretionary_monthly, get_transactions, manual_amount_links, spending_only
from core.suggest import first_year_over, monthly_from_share, starting_room, suggest_monthly

ui.page_header(
    "Roth IRA calculator",
    lede=(
        "Put part of what you spend on wants into a Roth IRA and see what it grows to by retirement. "
        "Growth is tax-free. The projection is in today's dollars at the real return you choose, and the "
        "\"Replay real fund months\" simulation shows nominal (future) dollars. Upload a file to fund it from "
        "your spending, or type your own numbers."
    ),
)

tx = get_transactions()
spend = spending_only(tx) if tx is not None and not tx.empty else None
has_data = spend is not None and not spend.empty
sugg = None
wants_monthly = None

if not has_data:
    # "My spending" is only offered below when there is spending to fund from; say so up front
    # so the default-input results are not mistaken for the user's own numbers.
    st.info("No spending loaded (no file, or nothing in it to count), so type your own amounts below: a "
            "one-time starting balance and a monthly amount. Until you do, the results use the example "
            "inputs. Load a file on Upload to fund the plan from your own wants instead.")
    manual_amount_links(skip="roth")

with ui.section("roth_inputs"):
    mode = "Enter my own"
    if has_data:
        mode = st.radio("Fund it from", ["My spending", "Enter my own"], horizontal=True, key="roth_mode",
                        help="My spending: the money you spent becomes your starting balance, and we suggest "
                             "a monthly amount from how much you spend. Enter my own: type any numbers.")
    if mode == "My spending":
        present = ordered_categories(spend)
        cats = st.multiselect("Spending to redirect", present, default=want_categories(spend),
                              key="roth_cats", help="Wants are picked by default, like on the Shadow page.")
        if not cats:
            st.warning("Pick at least one category to fund the Roth from.")
            st.stop()
        months = max(spend["date"].dt.to_period("M").nunique(), 1)
        picked_total = float(spend.loc[spend["category"].isin(cats) & ~unticked(spend), "amount"].sum())
        wants_monthly = picked_total / months
        sugg = suggest_monthly(wants_monthly)
        invest_mode = invest.mode_radio(
            st, "roth", help="Percent of wants: a share of what you spend on these each month, rounded "
                             "down to the \\$25 step. Exact $ per month: any amount. The Shadow page uses the "
                             "same choice.")
        invest.set_mode_note()

    c2, c1, c3 = st.columns(3)  # money column first: on a phone the amount sits right under "How much goes in"
    with c1:
        current_age = st.number_input("Current age", 16, 80, 21, key="roth_age")
        retirement_age = st.number_input("Retirement age", 17, 90, 65, key="roth_retire")
    with c2:
        if mode == "My spending":
            if invest_mode == invest.PERCENT:
                share_pct = st.slider("Share of monthly wants", 5, 100, int(round(sugg.share * 100)), 5,
                                      format="%d%%", key="roth_pct",
                                      help="We suggest a share from how much you spend: 50% if light, 35% "
                                           "if moderate, 25% if heavy. Minimum \\$25 a month.")
                monthly = monthly_from_share(wants_monthly, share_pct / 100)
            else:
                monthly = invest.dollars_input(st, "roth", sugg.monthly)
            start_room = starting_room(monthly)
            start_default = round(min(picked_total, start_room), 2)
            # refill the start when the categories or the monthly amount change, and when Streamlit
            # dropped its state (it does whenever the box wasn't drawn: the other mode, or another
            # page); edits stick otherwise
            sig = (tuple(cats), round(picked_total, 2), monthly)
            if st.session_state.get("_roth_sig") != sig or "roth_start_sp" not in st.session_state:
                st.session_state["_roth_sig"] = sig
                st.session_state["roth_start_sp"] = start_default
            starting = st.number_input("Starting amount ($)", 0.0, float(invest.MAX_ONCE), step=100.0, format="%.2f",
                                       key="roth_start_sp",
                                       help="Your wants over the file's months, as if you had invested them. "
                                            "It counts as this year's contribution, not money already in a "
                                            "Roth. Together with 12 monthly payments it "
                                            f"stays within the \\${tvm.IRA_LIMIT_2026:,.0f} yearly IRA limit.")
            tier_word = {"light": "light", "moderate": "moderate", "heavy": "on the heavy side"}[sugg.tier]
            st.caption(
                f":material/lightbulb: You spent \\${picked_total:,.2f} on these over {months} months "
                f"(\\${wants_monthly:,.2f}/month, {tier_word}). We suggest putting in "
                f"{sugg.share:.0%} of that, rounded down to the \\$25 step: **\\${sugg.monthly:,.0f}/month**."
                + (f" You're putting in **\\${monthly:,.0f}/month**." if monthly != sugg.monthly else "")
                + (f" The starting amount is trimmed to \\${start_room:,.2f} so this year's total stays "
                   f"within the \\${tvm.IRA_LIMIT_2026:,.0f} IRA limit." if picked_total > start_room else "")
            )
            if first_year_over(starting, monthly):
                st.warning(f"Starting amount plus 12 months of \\${monthly:,.0f} is "
                           f"\\${starting + 12 * monthly:,.2f}, over this year's \\${tvm.IRA_LIMIT_2026:,.0f} "
                           f"IRA limit. Lower one of them to stay within it.")
        else:
            # a typed amount (Playground, Roth) fills these; until then the Roth page's own defaults
            own_start, own_monthly, _ = invest.amounts(fallback_once=0.0, fallback_monthly=200.0)
            st.session_state["roth_start"] = float(min(round(own_start), invest.MAX_ONCE))
            st.session_state["roth_monthly"] = min(own_monthly, invest.MAX_MONTHLY)
            edited = dict(on_change=invest.write_back_amounts,
                          args=("roth_start", "roth_monthly", st.session_state["roth_monthly"]))
            starting = st.number_input("Current Roth balance ($)", 0.0, float(invest.MAX_ONCE), step=100.0,
                                       format="%.0f", key="roth_start", **edited)
            monthly = st.number_input("Per month ($)", 0.0, invest.MAX_MONTHLY, step=25.0, format="%.0f",
                                      key="roth_monthly", **edited)
    with c3:
        rate_pct = st.slider("Annual return", 6.0, 10.0, 7.0, 0.25, format="%.2f%%", key="roth_rate",
                             help="A Roth earns whatever it holds. 7% is the common long-run real (after-inflation) "
                                  "return for an S&P 500 fund, about 10% before inflation. Use 6% "
                                  "for a conservative mix with bonds or a bad decade.")
    st.caption(f"2026 IRA limit: \\${tvm.IRA_LIMIT_2026:,.0f} a year, "
               f"\\${tvm.IRA_LIMIT_2026 + tvm.IRA_CATCHUP_2026:,.0f} from age {tvm.CATCHUP_AGE} "
               f"({tvm.IRA_LIMIT_SOURCE}).")
    with st.expander("More settings (optional)", key="roth_more"):
        st.caption("The defaults match a standard calculator. Roth eligibility has income limits, which "
                   "this calculator doesn't check.")
        convention = st.radio(
            "Rate convention", ["apr", "effective"], key="roth_conv",
            format_func={"apr": "APR, monthly compounding (r/12)",
                         "effective": "Effective annual rate"}.get,
        )
        due = st.toggle("Contribute at the start of each month", value=False, key="roth_due",
                        help="Off = ordinary annuity (end of month). On = annuity due.")
        enforce = st.toggle("Cap at the IRA limit", value=True, key="roth_cap",
                            help=f"2026: \\${tvm.IRA_LIMIT_2026:,.0f}/yr, plus \\${tvm.IRA_CATCHUP_2026:,.0f} "
                                 f"from age {tvm.CATCHUP_AGE}. Held flat in today's dollars.")

if retirement_age <= current_age:
    st.error("Retirement age must be after current age.")
    st.stop()

proj = tvm.roth_projection(int(current_age), int(retirement_age), monthly, rate_pct / 100,
                           starting, convention, due, enforce)
final = proj.iloc[-1]
years = int(retirement_age - current_age)
pmts = tvm.monthly_payments_by_age(int(current_age), int(retirement_age), monthly, enforce)
capped = any(p < monthly for p in pmts)
put_in = final["total_contributed"] + starting

ui.kpi_row("roth_kpis", [
    dict(label=f"Balance at {int(retirement_age)}", value=f"${final['balance']:,.0f}"),
    dict(label="You put in", value=f"${put_in:,.0f}"),
    dict(label="Growth", value=f"${final['growth']:,.0f}",
         delta=f"+{final['growth'] / put_in:.0%} on contributions" if put_in > 0 else None,
         help="Growth divided by everything you put in (contributions plus starting balance)."),
])
if capped:
    capped_ages = [a for a, p in zip(range(int(current_age), int(retirement_age)), pmts) if p < monthly]
    st.info(f"\\${monthly:,.2f}/month is over the IRA limit at ages {capped_ages[0]} to {capped_ages[-1]}, "
            f"so those years use the cap: \\${tvm.IRA_LIMIT_2026 / 12:,.2f}/month before {tvm.CATCHUP_AGE}, "
            f"\\${tvm.annual_limit(tvm.CATCHUP_AGE) / 12:,.2f}/month from {tvm.CATCHUP_AGE} (catch-up).")

redirect_base = wants_monthly if mode == "My spending" else (discretionary_monthly(spend) if has_data else 0.0)
if redirect_base:
    def _balance(pmt: float) -> float:
        return float(tvm.roth_projection(int(current_age), int(retirement_age), pmt, rate_pct / 100, starting,
                                         convention, due, enforce).iloc[-1]["balance"])

    plan_label = ("Suggested plan" if sugg is not None and monthly == sugg.monthly else "Your plan above")
    rows = [{"Plan": label, f"Balance at {int(retirement_age)}": _balance(pmt), "Per month": pmt}
            for label, pmt in [(plan_label, monthly), ("25% of it", redirect_base * 0.25),
                               ("50% of it", redirect_base * 0.5), ("All of it", redirect_base)]]
    all_in = rows[-1][f"Balance at {int(retirement_age)}"]
    what = "the spending you picked" if mode == "My spending" else "wants (dining, coffee, entertainment, shopping, subscriptions, travel)"
    with ui.section("roth_redirect", "What your spending could become"):
        st.markdown(f"Your data averages **\\${redirect_base:,.2f}/month** of {what}. Put all of it in a "
                    f"Roth from {int(current_age)} to {int(retirement_age)} and it grows to **\\${all_in:,.0f}**.")
        st.dataframe(
            rows, hide_index=True, key="redirect_table",
            column_config={"Per month": st.column_config.NumberColumn(format="dollar"),
                           f"Balance at {int(retirement_age)}": st.column_config.NumberColumn(format="dollar")},
        )
        st.caption("Same age, return, starting balance and settings as above.")

chart_df = proj.assign(principal=proj["total_contributed"] + starting)[["age", "principal", "growth"]]
chart_df = chart_df.melt("age", var_name="part", value_name="dollars")
chart_df["part"] = chart_df["part"].map({"principal": "Contributions", "growth": "Growth"})
with ui.section("chart_roth", "Balance by age"):
    ui.chart(
        alt.Chart(chart_df)
        .mark_area()
        .encode(
            x=alt.X("age:Q", title="Age", scale=alt.Scale(zero=False)),
            y=alt.Y("dollars:Q", title="Dollars", stack=True),
            color=alt.Color("part:N", title=None, sort=["Contributions", "Growth"]),
            order=alt.Order("part:N", sort="ascending"),
            tooltip=[alt.Tooltip("age:Q", title="Age"), alt.Tooltip("part:N", title=""),
                     alt.Tooltip("dollars:Q", title="Dollars", format="$,.0f")],
        ),
    )

r = tvm.periodic_rate(rate_pct / 100, 12, convention)
n = years * 12


def _simulate(*args, **kwargs):
    """Memoized per browser session, not in st.cache_data: the inputs can be derived from the
    upload (redirected spending), and st.cache_data is shared by every visitor on the server."""
    key = repr((args, sorted((k, v.tobytes() if hasattr(v, "tobytes") else v) for k, v in kwargs.items())))
    memo = st.session_state.setdefault("_mc_memo", {})
    if key not in memo:
        if len(memo) >= 10:
            memo.clear()
        memo[key] = montecarlo.simulate_roth(*args, **kwargs)
    return memo[key]


with ui.section("roth_mc_controls", "With uncertain returns"):
    st.caption("The chart above earns the same return every month. Real markets don't. Here every "
               "month draws a random return with the same average, thousands of times.")
    sim_box = st.expander("Change the simulation (optional)", key="roth_sim_more")
    m1, m2, m3, m4 = sim_box.columns(4)
    method = m1.radio("Returns", ["normal", "bootstrap"], key="mc_method",
                      format_func={"normal": "Normal (pick the volatility)",
                                   "bootstrap": "Replay real fund months"}.get)
    if method == "normal":
        vol_pct = m2.slider("Yearly volatility", 0.0, 40.0, 15.0, 0.5, format="%.1f%%", key="mc_vol",
                            help="About 15% is typical for a broad US stock index.")
    else:
        mc_raw = m2.text_input("Fund for history", value="VOO", max_chars=10, key="mc_ticker")
    target_default = float(round(final["balance"], -3))
    if st.session_state.get("_mc_target_base") != target_default or "mc_target" not in st.session_state:
        st.session_state["_mc_target_base"] = target_default  # inputs above changed: reset to match
        st.session_state["mc_target"] = target_default
    target = m3.number_input("Target balance ($)", 0.0, 100_000_000.0, step=10_000.0, format="%.0f",
                             key="mc_target",
                             help="Defaults to the fixed-return balance above.")
    n_sims = m4.selectbox("Simulations", [1000, 5000, 10000], index=1, key="mc_sims")

mc_kwargs = dict(n_sims=n_sims, seed=0, due=due, enforce_limit=enforce)
history_note = ""
if method == "normal":
    # same average monthly rate as the fixed-return chart, so the mean lines up with it
    mc = _simulate(int(current_age), int(retirement_age), monthly, starting, method="normal",
                   annual_mean=r * 12, annual_vol=vol_pct / 100, **mc_kwargs)
else:
    mc_ticker = clean_ticker(mc_raw)
    if mc_ticker is None:
        st.error("That doesn't look like a ticker.")
        st.stop()
    try:
        with st.spinner(f"Getting 10 years of {mc_ticker}..."):
            hist = montecarlo.monthly_returns_from_prices(fetch_history(mc_ticker, years=10))
        mc = _simulate(int(current_age), int(retirement_age), monthly, starting, method="bootstrap",
                       history=hist.to_numpy(), **mc_kwargs)
    except (RuntimeError, ValueError) as exc:
        st.error(str(exc))
        st.stop()
    history_note = (f" Bootstrap draws from {len(hist)} real {mc_ticker} months "
                    f"(average {hist.mean():.2%}/month). Those are nominal returns, so this view is "
                    "in future dollars, not today's.")

pcts = mc["percentiles"]
with ui.section("chart_roth_fan", "Range of outcomes by age"):
    ui.chart_fan(pcts, key="roth_fan")
    st.caption("Outer band: 5th to 95th percentile. Inner band: 25th to 75th. Line: median.")

end = pcts.iloc[-1]
odds = montecarlo.prob_reaching(mc["final"], target)
ui.kpi_row("roth_mc_kpis", [
    dict(label=f"Median at {int(retirement_age)}", value=f"${end['p50']:,.0f}",
         help="Half the simulations end above this, half below. Replay real fund months gives nominal "
              "(future) dollars; Normal uses the same dollars as the chart above."),
    dict(label="Bad case (5th percentile)", value=f"${end['p5']:,.0f}",
         help="1 in 20 simulations ends below this."),
    dict(label=f"Odds of reaching \\${target:,.0f}", value=f"{odds:.0%}",
         help="Share of simulations at or above the target."),
])
closed = montecarlo.expected_fv_closed_form(int(current_age), int(retirement_age), monthly, starting,
                                            r * 12, due, enforce)
mc_check = (
    f"Check: the average of {mc['n_sims']:,} runs is \\${mc['mean_final']:,.0f}"
    + (f", vs \\${closed:,.0f} from the fixed-return formula. They should be close, since the "
       "average return is the same. The median sits below the average because losses compound: "
       "-50% then +50% leaves you at 75%, not 100% (volatility drag)." if method == "normal" else
       ".")
    + history_note
)
with st.expander("Show the math", key="roth_math"):
    st.caption(mc_check)
    fv, segments = tvm.fv_segments(starting, pmts, r, due)
    due_term = r"\cdot(1+r)" if due else ""
    if len(segments) == 1:
        st.latex(r"FV = PV(1+r)^n + PMT\cdot\frac{(1+r)^n - 1}{r}" + due_term)
    else:
        st.write("The payment changes partway (IRA cap and age-50 catch-up), so each run of equal "
                 "payments is its own annuity, grown to retirement for the months after it ends:")
        st.latex(r"FV = PV(1+r)^n + \sum_k PMT_k\cdot\frac{(1+r)^{n_k} - 1}{r}" + due_term
                 + r"\cdot(1+r)^{m_k}")
    lines = [f"r = {r:.6%} per month, n = {n} months, PV = \\${starting:,.2f}",
             f"FV of PV = \\${tvm.fv_lump(starting, r, n):,.2f}"]
    for pmt, months, after in segments:
        lines.append(f"PMT = \\${pmt:,.2f} for {months} months, then grows {after} months: "
                     f"\\${tvm.fv_annuity(pmt, r, months, due) * (1 + r) ** after:,.2f}")
    lines.append(f"**Total FV = \\${fv:,.2f}** (matches the balance above)")
    st.markdown("  \n".join(lines))
    st.dataframe(
        proj,
        hide_index=True,
        column_config={
            "age": "Age",
            "contributed_this_year": st.column_config.NumberColumn("Added that year", format="dollar"),
            "total_contributed": st.column_config.NumberColumn("Total added", format="dollar"),
            "balance": st.column_config.NumberColumn("Balance", format="dollar"),
            "growth": st.column_config.NumberColumn("Growth", format="dollar"),
        },
        key="roth_table",
    )
