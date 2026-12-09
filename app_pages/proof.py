from datetime import date

import streamlit as st

from core import proof, ui
from core.prices import fetch_many
from core.state import (SAMPLE_CSV, SAMPLE_FLAG, discretionary_monthly, get_transactions,
                        manual_amount_links, require_transactions, spending_only)

ui.page_header(
    "Proof",
    lede=(
        "The key numbers are checked live against a second computation that doesn't use the app's own "
        "code (the Monte Carlo row instead confirms that two of the app's engines agree), "
        "and the workbook below "
        "lets you redo the math in Excel with real formulas."
    ),
)


def show_checks(checks, verdict, after, caption):
    """The verdict line, the table (and its phone list) and the method list for a set of checks."""
    passed = sum(c.passed for c in checks)
    st.session_state["_proof_last"] = {"date": date.today().isoformat(), "passed": passed, "total": len(checks)}
    with ui.section("proof_checks", "Live checks"):
        ok = passed == len(checks)
        st.markdown(f":{'green' if ok else 'red'}-badge[:material/{'check_circle' if ok else 'error'}: {'All clear' if ok else 'Check failed'}] **{passed} of {len(checks)} {verdict}**{after}")
        st.dataframe(proof.checks_frame(checks), hide_index=True, key="proof_table",
                     column_order=["Result", "App", "Check", "Difference", "Independent"],
                     column_config={"Result": st.column_config.TextColumn("Result", width="small"),
                                    "Check": st.column_config.TextColumn("Check", width="large")})
        mc = next((c for c in checks if c.name.startswith("Monte Carlo")), None)
        if mc is not None:
            st.caption(f"The Monte Carlo row is a simulation, so it passes when its gap is within 3 "
                       f"standard errors (about \\${round(mc.tolerance, -3):,.0f}, computed from the "
                       f"same run); every other row must match to the cent.")
        # Phones only (CSS hides the table there and this list on desktop): the same rows, the check
        # name first, so it is never cut off.
        with st.container(key="proof_list"):
            for row in proof.checks_frame(checks).to_dict("records"):
                st.markdown(
                    f"**{row['Check']}**  \n{row['Result']}. App {row['App']}, independent "
                    f"{row['Independent']}, difference {row['Difference']}.".replace("$", "\\$")
                )
        with st.container(key="swipe_hint_proof"):
            st.caption(":material/swipe: Swipe the table sideways for more columns.")
        with st.expander("How each check is computed", key="proof_how"):
            st.markdown(proof.how_list(checks))
        st.caption(caption)


existing = get_transactions()
if existing is None or existing.empty:
    # No file and no sample: run only the checks that need none, and say what the rest need.
    d = proof.ROTH_DEFAULTS
    show_checks(proof.run_free_checks(), "checks that need no file pass", ".",
                f"These use the example Roth inputs (\\${d['monthly']:,.0f} a month, ages "
                f"{d['current_age']} to {d['retirement_age']}, {d['rate'] * 100:g}%), so they need no "
                "file and no prices.")
    st.info("The spending, shadow and redirected-wants checks and the Excel workbook need a file or the "
            "sample data.")
    st.page_link("app_pages/upload.py", label="Go to Upload to use the sample statement", icon=":material/science:")
    manual_amount_links()
    st.stop()

tx = require_transactions()
spend = spending_only(tx)
is_sample = bool(st.session_state.get(SAMPLE_FLAG))
if spend.empty:  # e.g. every purchase marked Ignore on the Spending page
    st.warning("No purchases left to check: every row is a transfer or marked Ignore. Untick some rows "
               "under All transactions on the Spending page.")
    st.stop()

try:
    with st.spinner("Getting prices and running checks..."):
        prices = fetch_many(["VOO", "BND"], spend["date"].min())
        checks = proof.run_checks(tx, spend, prices["VOO"], sample_path=SAMPLE_CSV if is_sample else None,
                                  bnd=prices["BND"], disc_monthly=discretionary_monthly(spend),
                                  disc_total=float(spend.loc[spend["discretionary"], "amount"].sum()))
except (RuntimeError, ValueError) as exc:
    st.error(str(exc))
    st.stop()

show_checks(
    checks, "checks pass", " on your data and today's prices.",
    ("" if is_sample else "The spending-total check runs on the sample only, because your raw file "
     "isn't kept. ")
    + "Not live-checked here, but recomputed by hand in the final audit: XIRR, the BND and SCHD "
    "portfolios and the Monte Carlo percentiles.",
)

by_name = {c.name: c for c in checks}
workbook = proof.build_workbook(
    spend[spend["discretionary"]], prices["VOO"],
    app=dict(
        shadow_value=by_name["Shadow: VOO value vs a brute-force loop"].app,
        roth_fv=by_name["Roth: app vs Excel FV(7%/12, 528, -200)"].app,
        wants_total=float(spend.loc[spend["discretionary"], "amount"].sum()),
        # None when that live check did not run (no wants spending): the workbook then says NOT RUN
        redirect=getattr(by_name.get("Roth: redirected discretionary spending vs the annuity formula"), "app", None),
        wants_monthly=discretionary_monthly(spend) or None,
    ),
)
with ui.section("proof_download", border=False):
    st.download_button(
        "Download the cross-check workbook", workbook, file_name="spend-shadow-cross-check.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary",
        icon=":material/download:", key="proof_xlsx",
    )
    st.caption("Built in memory from your session; nothing is saved on the server. Sheets: Summary (all "
               "checks and a PASS banner), Inputs, Roth (FV and a 528-month schedule), Shadow (every purchase), "
               "Checks and About, all live formulas. Dates and amounts only, never descriptions.")

with st.expander("How AI built this, and how we kept it honest", key="proof_process"):
    st.markdown(
        """
**Who did what.** AI agents with separate jobs and separate files, coordinated by a written
rulebook (`AGENTS.md`) and an append-only log (`HANDOFF.md`):
- **Builder (Claude Code):** app logic, math engines and tests.
- **Designer:** Grok designed the first versions (the look: design system, theme, CSS and chart
  helpers). Claude Code covered the designer role while Grok was out, from 18 November, and did
  most of the later design.
- **Auditors:** separate, read-only reviews of each phase that don't fix anything, so nobody grades
  their own work. Grok also audited some of the builder's earlier phases.
- **December:** an agent team (a lead, a project manager agent, worker agents, and a read-only
  strategist that audits plans and finished work) did the QA fixes, upload robustness,
  categorisation work and the finish.
- **People:** Ashton and the group made the scope and ship calls.

**How the numbers are checked.** Every engine has tests with expected values worked by hand outside
the code (Excel `FV`, hand formulas, brute-force loops). Audits re-check the math by hand, and this
page re-runs the key checks live on your data.

**What the audits caught** (all fixed before shipping):
- The Roth cap ignored the age-50 catch-up contribution.
- A loss on the shadow portfolio displayed green, because of how the sign was formatted.
- Dollar signs in text were being rendered as math formulas.
- The chart palette had fewer colors than spending categories, so two categories shared a color.
- One Proof check compared an engine with itself; it was replaced with an independent recompute.

**What AI did not decide.** The scope, the class topics, every "fix or document" call and
what ships were human decisions. The AI wrote code and checks; people read the results.
"""
    )

with st.expander("FIN 440 links, page by page", key="proof_course"):
    st.markdown(
        """
Bodie, Kane & Marcus, *Investments*, 13e:
- **Spending breakdown:** Ch 1 (saving vs. consumption), Ch 12 (behavioral finance: impulse
  spending, mental accounting).
- **Shadow portfolio:** Ch 2 (asset classes, stock and bond indexes), Ch 5 (holding-period
  returns, compounding), Ch 7 (stock-bond diversification).
- **Roth calculator:** Ch 5 (compounding, APR vs. EAR, real vs. nominal returns, arithmetic vs.
  geometric averages).
"""
    )
