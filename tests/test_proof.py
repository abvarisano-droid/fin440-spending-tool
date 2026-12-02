"""core/proof.py: the independent recomputes by hand, every live check on synthetic data, and
the workbook's formulas (no network)."""

import io

import numpy as np
import pandas as pd
import pytest
from openpyxl import load_workbook

from core import proof
from core.state import SAMPLE_CSV


def _prices(seed, n=200, drift=0.0004, vol=0.01):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2026-01-02", periods=n)
    return pd.Series(100 * np.cumprod(1 + rng.normal(drift, vol, n)), index=idx)


def _spend():
    dates = pd.to_datetime(["2026-01-03", "2026-02-10", "2026-03-15", "2026-05-01", "2026-06-20"])
    return pd.DataFrame({"date": dates, "description": list("abcde"),
                         "amount": [10.0, 25.5, 40.0, 7.25, 100.0], "category": "Dining"})


def test_brute_force_shadow_hand():
    # buy 100 at 50 (2 shares) on day 1, 30 at 60 (0.5 share) on day 3 (Saturday rolls forward); last 80
    dates = pd.to_datetime(["2026-01-01", "2026-01-03"])
    px_dates = list(pd.to_datetime(["2026-01-01", "2026-01-02", "2026-01-05"]))
    assert proof.brute_force_shadow(dates, [100, 30], px_dates, [50, 55, 60]) == pytest.approx(2.5 * 60)


def test_fv_loop_matches_excel_figure():
    assert proof.fv_by_loop(200, 0.07, 528) == pytest.approx(proof.ROTH_EXCEL_FV, abs=0.005)


def test_raw_sample_total():
    assert proof.raw_sample_spend_total(SAMPLE_CSV) == pytest.approx(6963.81)


def test_monte_carlo_note_gives_the_one_in_370_reason():
    spend = _spend()
    checks = proof.run_checks(spend, spend, _prices(1), bnd=_prices(3, vol=0.003), disc_monthly=150.0, disc_total=900.0)
    mc = next(c for c in checks if c.name.startswith("Monte Carlo"))
    assert ("Even with normal outcomes about 1 seed in 370 lands outside 3 standard errors, "
            "and the right skew of the outcomes makes that a little more common.") in mc.how
    assert "very right-skewed" not in mc.how


def test_every_check_passes_on_synthetic_data():
    spend = _spend()
    checks = proof.run_checks(spend, spend, _prices(1), bnd=_prices(3, vol=0.003), disc_monthly=150.0, disc_total=900.0)
    assert len(checks) == 7  # 8 on the sample, which adds the raw-CSV spending check
    assert all(c.passed for c in checks), [(c.name, c.app, c.independent) for c in checks if not c.passed]


def test_a_wrong_number_fails():
    c = proof.Check("x", 100.0, 100.02, 0.005, "")
    assert not c.passed


SECRET_WORDS = ["ZEBRAMART", "QUUXCAFE", "NEBULAPIZZA", "OKAPIGYM", "TAPIRTAXI"]


def _spend_with_descriptions():
    s = _spend()
    s["description"] = SECRET_WORDS
    return s


def _recompute(spend, voo):
    """The five checks' numbers, worked by plain loops and closed forms here in the test."""
    voo = voo.dropna().sort_index()
    dates, closes = list(voo.index), [float(x) for x in voo.to_numpy()]
    last = closes[-1]
    wants_total = sum(float(a) for a in spend["amount"])
    shadow = 0.0
    for dt, a in zip(spend["date"], spend["amount"]):
        i = next(k for k, d in enumerate(dates) if d >= dt)
        shadow += float(a) / closes[i] * last
    r, n = 0.07 / 12, 528
    closed = 200 * ((1 + r) ** n - 1) / r
    bal = 0.0
    for _ in range(n):
        bal = bal * (1 + r) + 200
    wants_monthly = 150.0
    redirect = wants_monthly * ((1 + r) ** n - 1) / r
    return dict(wants_total=wants_total, shadow=shadow, closed=closed, loop=bal,
                wants_monthly=wants_monthly, redirect=redirect)


def _build(spend=None, voo=None):
    spend = _spend_with_descriptions() if spend is None else spend
    voo = _prices(1) if voo is None else voo
    n = _recompute(spend, voo)
    app = dict(shadow_value=n["shadow"], roth_fv=n["closed"], wants_total=n["wants_total"],
               redirect=n["redirect"], wants_monthly=n["wants_monthly"])
    raw = proof.build_workbook(spend, voo, app)
    return raw, load_workbook(io.BytesIO(raw)), n


def _named_cell(wb, name):
    from openpyxl.utils import range_boundaries
    sheet, ref = wb.defined_names[name].attr_text.split("!")
    c1, r1, _, _ = range_boundaries(ref.replace("$", ""))
    return wb[sheet.strip("'")].cell(r1, c1)


NAMES = ["Rate", "StartAge", "RetireAge", "Monthly", "StartBalance", "VOO_Latest", "VOO_Date",
         "PriceSource", "IRA_Limit", "IRA_Catchup", "Tolerance", "App_WantsTotal", "App_Shadow",
         "App_RothFV", "App_Redirect", "WantsMonthly"]


def test_workbook_sheet_order_and_summary_first():
    _, wb, _ = _build()
    assert wb.sheetnames == ["Summary", "Inputs", "Roth", "Shadow", "Checks", "About"]
    assert wb.active.title == "Summary"


def test_workbook_named_ranges_exist_with_the_right_inputs():
    _, wb, _ = _build()
    for name in NAMES:
        assert name in wb.defined_names, name
    assert _named_cell(wb, "Rate").value == 0.07
    assert (_named_cell(wb, "StartAge").value, _named_cell(wb, "RetireAge").value) == (21, 65)
    assert _named_cell(wb, "Monthly").value == 200 and _named_cell(wb, "StartBalance").value == 0
    assert _named_cell(wb, "Tolerance").value == 0.005
    assert _named_cell(wb, "IRA_Limit").value == proof.tvm.IRA_LIMIT_2026
    assert _named_cell(wb, "IRA_Catchup").value == proof.tvm.IRA_CATCHUP_2026
    assert _named_cell(wb, "PriceSource").value == "Yahoo Finance dividend-adjusted close"
    assert _named_cell(wb, "VOO_Latest").value == pytest.approx(float(_prices(1).iloc[-1]))


def test_summary_banner_and_results_are_formulas_never_literal_pass():
    _, wb, _ = _build()
    banner = [c.value for row in wb["Summary"].iter_rows() for c in row
              if isinstance(c.value, str) and "CHECKS PASS" in c.value]
    assert len(banner) == 1 and banner[0].startswith("=IF(COUNTIF(Checks!")
    assert "MISMATCH: see Checks" in banner[0]
    ch = wb["Checks"]
    results = [ch.cell(r, 7) for r in range(4, 9)]
    for c in results:
        assert str(c.value).startswith("=IF") and "ABS(F" in c.value and "<=E" in c.value
    assert all(ch.cell(r, 5).value == "=Tolerance" for r in range(4, 9))
    for r in range(4, 9):
        assert str(ch.cell(r, 4).value).startswith("=")  # workbook value is a formula
        assert str(ch.cell(r, 6).value).startswith("=")  # difference is a formula
    summ = wb["Summary"]
    for r in range(7, 12):  # one Summary row per check, every value cell a formula
        for col in range(1, 7):
            assert str(summ.cell(r, col).value).startswith("="), (r, col)
    # no cell anywhere holds the literal text PASS or MISMATCH as a value
    for sh in wb.worksheets:
        for row in sh.iter_rows():
            for c in row:
                assert c.value not in ("PASS", "MISMATCH")


def test_checks_reference_the_named_inputs():
    _, wb, _ = _build()
    ch = wb["Checks"]
    assert [ch.cell(r, 3).value for r in (4, 5, 6)] == ["=App_WantsTotal", "=App_Shadow", "=App_RothFV"]
    assert ch["C8"].value == "=App_Redirect"
    assert ch["D8"].value == "=FV(Rate/12,(RetireAge-StartAge)*12,-WantsMonthly,0,0)"
    assert "SUM(Shadow!" in ch["D4"].value and "SUM(Shadow!" in ch["D5"].value
    assert wb["Roth"]["H5"].value == "=FV(Rate/12,(RetireAge-StartAge)*12,-Monthly,-StartBalance,0)"


def test_roth_schedule_has_528_months_and_one_chart():
    _, wb, _ = _build()
    r = wb["Roth"]
    assert r["A5"].value == 1 and r["A532"].value == 528 and r["A533"].value is None
    assert r["D5"].value == "=StartBalance*(1+Rate/12)+C5"
    assert r["D6"].value == "=D5*(1+Rate/12)+C6"
    assert len(r._charts) == 1 and len(wb["Shadow"]._charts) == 1
    assert len(wb["Summary"]._charts) == 0


def test_shadow_columns_and_running_totals():
    _, wb, _ = _build()
    sh = wb["Shadow"]
    heads = [sh.cell(1, j).value for j in range(1, 9)]
    assert heads == ["Spent on", "Amount", "Bought on", "VOO close", "Shares", "Worth now",
                     "Money put in to date", "Worth on that date"]
    assert sh["E2"].value == "=B2/D2" and sh["F2"].value == "=E2*VOO_Latest"
    assert sh["G3"].value == "=SUM($B$2:B3)"
    assert sh["H3"].value == "=SUM($E$2:E3)*D3"


def test_no_description_text_anywhere_in_the_file():
    raw, wb, _ = _build()
    for sh in wb.worksheets:
        for row in sh.iter_rows():
            for c in row:
                if isinstance(c.value, str):
                    assert not any(w in c.value.upper() for w in SECRET_WORDS)
    import zipfile
    z = zipfile.ZipFile(io.BytesIO(raw))
    blob = b"".join(z.read(n) for n in z.namelist()).upper()
    for w in SECRET_WORDS:
        assert w.encode() not in blob


def test_conditional_formatting_on_checks_and_summary_results():
    _, wb, _ = _build()
    for sheet, rng in (("Checks", "G4:G8"), ("Summary", "F7:F11")):
        cf = wb[sheet].conditional_formatting
        spans = {str(r.sqref): [x.formula for x in r.rules] for r in cf}
        assert rng in spans, spans
        flat = [f for fs in spans[rng] for f in fs]
        assert '"PASS"' in flat and '"MISMATCH"' in flat


def test_gridlines_off_and_headers_frozen():
    _, wb, _ = _build()
    for sh in wb.worksheets:
        assert sh.sheet_view.showGridLines is False, sh.title
    assert wb["Shadow"].freeze_panes == "A2" and wb["Roth"].freeze_panes == "A5"
    assert wb["Checks"].freeze_panes == "A4"


def test_five_checks_recompute_to_pass_within_tolerance():
    spend, voo = _spend_with_descriptions(), _prices(1)
    _, wb, n = _build(spend, voo)
    tol = _named_cell(wb, "Tolerance").value
    # the workbook's own data, read back, reproduces the app numbers
    sh = wb["Shadow"]
    rows = range(2, 2 + len(spend))
    amounts = [sh.cell(r, 2).value for r in rows]
    closes = [sh.cell(r, 4).value for r in rows]
    latest = _named_cell(wb, "VOO_Latest").value
    wb_shadow = sum(a / c for a, c in zip(amounts, closes)) * latest
    r, months = _named_cell(wb, "Rate").value / 12, 528
    wb_closed = _named_cell(wb, "Monthly").value * ((1 + r) ** months - 1) / r
    bal = _named_cell(wb, "StartBalance").value
    for _ in range(months):
        bal = bal * (1 + r) + _named_cell(wb, "Monthly").value
    wb_redirect = _named_cell(wb, "WantsMonthly").value * ((1 + r) ** months - 1) / r
    pairs = [
        (_named_cell(wb, "App_WantsTotal").value, sum(amounts)),
        (_named_cell(wb, "App_Shadow").value, wb_shadow),
        (_named_cell(wb, "App_RothFV").value, wb_closed),
        (wb_closed, bal),
        (_named_cell(wb, "App_Redirect").value, wb_redirect),
    ]
    for app_v, wb_v in pairs:
        assert abs(app_v - wb_v) <= tol, (app_v, wb_v)
    assert n["loop"] == pytest.approx(n["closed"], abs=tol)


def test_workbook_has_live_formulas():
    # updated for the redesign: new sheet names and cell positions, same idea (formulas, not values)
    _, wb, _ = _build()
    assert wb["Roth"]["H5"].value.startswith("=FV(")
    sh = wb["Shadow"]
    assert sh["E2"].value == "=B2/D2" and sh["F2"].value == "=E2*VOO_Latest"
    assert wb["Checks"]["F4"].value.startswith("=ROUND(C4-D4")


def test_sixty_forty_check_catches_a_wrong_engine(monkeypatch):
    # if the portfolio engine were off by a cent, the independent loop must flag it
    import core.proof as P
    real = P.build_portfolio

    def off_by_a_cent(spend, prices, weights, name=""):
        res = real(spend, prices, weights, name)
        if len(weights) > 1:
            res.value += 0.01
        return res

    monkeypatch.setattr(P, "build_portfolio", off_by_a_cent)
    spend = _spend()
    checks = P.run_checks(spend, spend, _prices(1), bnd=_prices(3, vol=0.003))
    failed = [c.name for c in checks if not c.passed]
    assert failed == ["Portfolio: 60/40 VOO/BND vs a brute-force loop"]


def test_bootstrap_drops_a_partial_final_month():
    from core.montecarlo import monthly_returns_from_prices
    full = pd.Series(1.0, index=pd.bdate_range("2026-01-02", "2026-04-30"))
    part = pd.Series(1.0, index=pd.bdate_range("2026-01-02", "2026-05-18"))
    assert len(monthly_returns_from_prices(full)) == 3  # Feb, Mar, Apr
    assert len(monthly_returns_from_prices(part)) == 3  # May (partial) dropped


def test_redirect_check_uses_the_discretionary_average():
    spend = _spend()
    checks = proof.run_checks(spend, spend, _prices(1), disc_monthly=614.12)
    c = [c for c in checks if c.name.startswith("Roth: redirected")][0]
    r = 0.07 / 12
    assert abs(c.independent - 614.12 * ((1 + r) ** 528 - 1) / r) < 1e-6
    assert c.passed


def test_suggested_plan_check_adds_start_and_suggestion():
    spend = _spend()
    checks = proof.run_checks(spend, spend, _prices(1), disc_monthly=614.12, disc_total=3684.72)
    c = [c for c in checks if c.name.startswith("Roth: suggested")][0]
    r = 0.07 / 12
    assert abs(c.independent - (3684.72 * (1 + r) ** 528 + 150 * ((1 + r) ** 528 - 1) / r)) < 1e-6
    assert c.passed
