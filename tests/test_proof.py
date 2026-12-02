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


def test_free_checks_are_the_no_file_checks_and_run_checks_reuses_them():
    free = proof.run_free_checks()
    assert [c.name for c in free] == [
        "Roth: app vs Excel FV(7%/12, 528, -200)",
        "Roth: app's month-by-month balance vs the annuity formula",
        "Monte Carlo: mean of 5,000 runs vs closed form",
    ]
    assert all(c.passed for c in free)
    full = {c.name: c for c in proof.run_checks(_spend(), _spend(), _prices(1))}
    for c in free:
        assert (full[c.name].app, full[c.name].independent, full[c.name].tolerance) == (c.app, c.independent, c.tolerance)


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
    results = [ch.cell(r, 8) for r in range(4, 9)]
    for c in results:
        assert str(c.value).startswith("=IF") and "ABS(G" in c.value and "<=F" in c.value
    assert all(ch.cell(r, 6).value == "=Tolerance" for r in range(4, 9))
    for r in range(4, 9):
        assert str(ch.cell(r, 5).value).startswith("=")  # value B is a formula
        assert str(ch.cell(r, 7).value).startswith("=")  # difference is a formula
    summ = wb["Summary"]
    for r in range(7, 12):  # one Summary row per check, every cell a formula
        for col in range(1, 8):
            assert str(summ.cell(r, col).value).startswith("="), (r, col)
    # no cell anywhere holds the literal text PASS or MISMATCH as a value
    for sh in wb.worksheets:
        for row in sh.iter_rows():
            for c in row:
                assert c.value not in ("PASS", "MISMATCH")


def test_checks_reference_the_named_inputs():
    _, wb, _ = _build()
    ch = wb["Checks"]
    assert [ch.cell(r, 4).value for r in (4, 5, 6)] == ["=App_WantsTotal", "=App_Shadow", "=App_RothFV"]
    assert ch["D8"].value == "=App_Redirect"
    assert ch["E8"].value == "=FV(Rate/12,(RetireAge-StartAge)*12,-WantsMonthly,0,0)"
    assert "SUM(Shadow!" in ch["E4"].value and "SUM(Shadow!" in ch["E5"].value
    assert wb["Roth"]["H5"].value == "=FV(Rate/12,(RetireAge-StartAge)*12,-Monthly,-StartBalance,0)"


def test_roth_schedule_has_528_months_and_one_chart():
    _, wb, _ = _build()
    r = wb["Roth"]
    assert r["A5"].value == 1 and r["A532"].value == 528 and r["A533"].value is None
    assert r["D5"].value == "=StartBalance*(1+Rate/12)+C5"
    assert r["D6"].value == "=D5*(1+Rate/12)+C6"
    # one copy beside its data, one copy on the Summary
    assert len(r._charts) == 1 and len(wb["Shadow"]._charts) == 1
    assert len(wb["Summary"]._charts) == 2


def test_summary_shadow_note_separates_last_purchase_date_from_latest_close():
    _, wb, _ = _build()
    sh, summ = wb["Shadow"], wb["Summary"]
    last = max(r for r in range(2, sh.max_row + 1) if sh.cell(r, 1).value is not None and sh.cell(r, 2).value is not None
               and isinstance(sh.cell(r, 2).value, (int, float)))
    notes = [c.value for row in summ.iter_rows() for c in row
             if isinstance(c.value, str) and "On the last purchase date" in c.value]
    assert len(notes) == 1
    f = notes[0]
    assert f.startswith("=")
    assert f"Shadow!A{last}" in f  # the date column the chart's x axis uses
    assert f"Shadow!G{last}" in f and f"Shadow!H{last}" in f
    assert "Shadow!$K$4" in f  # worth at the latest close, the Shadow check's value
    assert "At the latest close" in f and "(Shadow check above)" in f
    assert "Ends at" not in f
    # the longer note must wrap inside the print area instead of running off the page
    cell = next(c for row in summ.iter_rows() for c in row if c.value == f)
    assert cell.alignment.wrap_text
    assert any(cell.coordinate in rg for rg in summ.merged_cells.ranges)
    assert summ.row_dimensions[cell.row].height >= 30
    assert sh["K4"].value == f"=SUM(F2:F{last})"
    # the referenced date cell is the last purchase row (dates ascend)
    dates = [sh.cell(r, 1).value for r in range(2, last + 1)]
    assert dates == sorted(dates)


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
    for sheet, rng in (("Checks", "H4:H8"), ("Summary", "G7:G11")):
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


def test_checks_and_summary_say_what_each_check_compares():
    _, wb, _ = _build()
    expected = ["App vs SUM of purchases", "App vs VOO recompute", "App vs FV()",
                "FV() vs 528-month loop", "App vs FV() on wants"]
    ch, summ = wb["Checks"], wb["Summary"]
    assert [ch.cell(3, j).value for j in range(1, 9)] == [
        "Check", "What it proves", "Compared against", "Value A", "Value B", "Tolerance", "Difference", "Result"]
    assert [ch.cell(r, 3).value for r in range(4, 9)] == expected
    assert [summ.cell(6, j).value for j in range(1, 8)] == [
        "Check", "What this proves", "Compared against", "Value A", "Value B", "Difference", "Result"]
    assert [summ.cell(r, 3).value for r in range(7, 12)] == [f"=Checks!C{r - 3}" for r in range(7, 12)]
    why = [ch.cell(r, 2).value for r in range(4, 9)]
    assert not any("shown in the app column" in w for w in why)
    assert "Roth sheet (cell H5)" in why[2] and "Inputs sheet" not in why[2]


def test_charts_sit_on_summary_below_the_table_and_none_pass_column_m():
    _, wb, _ = _build()
    charts = wb["Summary"]._charts
    assert len(charts) == 2
    for c in charts:
        assert c.anchor._from.row >= 12  # below the 5 check rows (table ends on row 11)
        assert c.anchor._from.col <= 12
    for name in ("Roth", "Shadow"):
        for c in wb[name]._charts:
            assert c.anchor._from.col <= 12, (name, c.anchor._from.col)
    # both charts fit about 1280px wide (1 cm is about 37.8 px)
    assert sum(c.width for c in charts) * 37.8 <= 1280


def test_every_sheet_prints_landscape_one_page_wide_with_title_rows():
    _, wb, _ = _build()
    titles = {"Summary": "$6:$6", "Inputs": "$4:$4", "Roth": "$4:$4", "Shadow": "$1:$1", "Checks": "$3:$3",
              "About": None}
    for sh in wb.worksheets:
        assert sh.page_setup.orientation == "landscape", sh.title
        assert sh.page_setup.fitToWidth == 1 and sh.page_setup.fitToHeight == 0, sh.title
        assert sh.sheet_properties.pageSetUpPr.fitToPage is True, sh.title
        assert sh.print_title_rows == titles[sh.title], sh.title
    assert wb["Roth"].print_area and wb["Shadow"].print_area and wb["Summary"].print_area


def _chart_xml(raw):
    import zipfile
    z = zipfile.ZipFile(io.BytesIO(raw))
    return [z.read(n).decode("utf8") for n in sorted(z.namelist()) if n.startswith("xl/charts/chart")]


def test_chart_polish_titles_gridlines_font_and_last_labels():
    raw, wb, _ = _build()
    xmls = _chart_xml(raw)
    assert len(xmls) == 4
    for x in xmls:
        assert "D9DEE2" in x  # light grey major gridlines
        assert 'typeface="Arial"' in x
        assert "Roth balance  by age" not in x
    roth = [x for x in xmls if "Roth balance by age" in x]
    shadow = [x for x in xmls if "(running total)" in x]
    assert len(roth) == 2 and len(shadow) == 2
    for x in roth:
        assert '<tickLblSkip val="4"' in x  # labels 21, 25, ... 65, so the last age shows
    r = wb["Roth"]
    assert r["J5"].value == "=StartAge" and r["J49"].value == "=J48+1" and r["J50"].value is None
    assert r["K49"].value == "=D532" and r["K5"].value == "=StartBalance"
    for x in shadow:
        # the two end values are too close to label on the lines (a label always sat on a line end),
        # so the chart has no data labels and the Summary sheet carries a note under it instead
        assert "<dLbl>" not in x and "<dLbls>" not in x
    note = [c.value for row in wb["Summary"].iter_rows(min_row=20) for c in row
            if isinstance(c.value, str) and c.value.startswith("=") and "Shadow!G" in c.value]
    assert len(note) == 1 and "Shadow!H" in note[0] and "TEXT(" in note[0]


def test_alignment_widths_and_inputs_dates():
    _, wb, _ = _build()
    right = lambda c: c.alignment.horizontal == "right"  # noqa: E731
    assert all(right(wb["Summary"].cell(6, j)) for j in (4, 5, 6))
    assert all(right(wb["Checks"].cell(3, j)) for j in (4, 5, 6, 7))
    ins = wb["Inputs"]
    assert right(ins["B4"]) and right(ins["B5"])
    assert ins.column_dimensions["B"].width == 22
    assert ins["B12"].alignment.horizontal == "left"  # Price source text
    assert ins["D4"].alignment.horizontal == "left" and ins["D5"].alignment.horizontal == "left"
    assert ins["D5"].value == "n/a"  # app-default assumptions carry no date
    assert wb["Summary"].row_dimensions[7].height == 32
    assert wb["Summary"].freeze_panes is None
    roth = wb["Roth"]
    assert roth["A16"].border.bottom.style == "thin" and roth["A15"].border.bottom.style is None


def test_about_does_not_overclaim_and_uses_the_check_count():
    _, wb, _ = _build()
    text = [c.value for row in wb["About"].iter_rows() for c in row if c.value]
    assert any("Everything else is a formula, or a date, amount or closing price copied from your file" in t
               for t in text)
    assert any("ALL 5 CHECKS PASS" in t for t in text)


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
    assert wb["Checks"]["G4"].value.startswith("=ROUND(D4-E4")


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
