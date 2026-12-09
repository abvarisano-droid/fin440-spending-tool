"""Proof: live independent checks and an Excel cross-check workbook.

Every check compares an app engine's number with a second computation that does NOT call that
engine (a plain loop, numpy, a different engine, or a published Excel figure). Pure functions:
prices and transactions are passed in, nothing is fetched or written to disk here.
"""

from __future__ import annotations

import bisect
import csv
import io
import re
from dataclasses import dataclass

import numpy as np
import pandas as pd

from core import montecarlo, tvm
from core.portfolios import build_portfolio
from core.shadow import build_shadow
from core.suggest import starting_room, suggest_monthly

# Roth defaults and Excel's own answer: =FV(0.07/12, 528, -200) in Excel 365 = 705,070.79
ROTH_DEFAULTS = dict(current_age=21, retirement_age=65, monthly=200.0, rate=0.07)
ROTH_EXCEL_FV = 705_070.79


@dataclass
class Check:
    name: str
    app: float
    independent: float
    tolerance: float
    how: str
    unit: str = "$"  # "$", "x" (ratio) or "%"

    @property
    def diff(self) -> float:
        return self.app - self.independent

    @property
    def passed(self) -> bool:
        return bool(np.isfinite(self.diff) and abs(self.diff) <= self.tolerance)


# ---------- independent recomputes (no app engines inside) ----------

def raw_sample_spend_total(path) -> float:
    """Sum of every negative Amount in a Chase-style CSV, read with the csv module, not pandas."""
    total = 0.0
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            amt = float(row["Amount"])
            if amt < 0:
                total += -amt
    return round(total, 2)


def brute_force_shadow(dates, amounts, price_dates, prices) -> float:
    """Loop over purchases: buy at the first trading day on or after each date, value at the last price."""
    pd_list = list(price_dates)
    last = prices[-1]
    total = 0.0
    for d, a in zip(dates, amounts):
        i = bisect.bisect_left(pd_list, d)
        if i < len(pd_list):
            total += a / prices[i] * last
    return total


def fv_by_loop(monthly: float, rate_apr: float, months: int) -> float:
    """End-of-month deposits compounded one month at a time."""
    r, bal = rate_apr / 12, 0.0
    for _ in range(months):
        bal = bal * (1 + r) + monthly
    return bal


# ---------- the live checks ----------

def run_checks(tx_all: pd.DataFrame, spend: pd.DataFrame, voo: pd.Series, sample_path=None,
               bnd: pd.Series | None = None, disc_monthly: float | None = None,
               disc_total: float | None = None) -> list[Check]:
    """tx_all = every normalized row (transfers included); spend = spending only. The raw-CSV
    spending check runs only for the sample (an upload's raw file isn't kept); the 60/40 check
    runs when BND prices are given; the redirected-spending Roth check runs when the data has
    discretionary spending (disc_monthly = its monthly average)."""
    checks: list[Check] = []

    if sample_path is not None:
        checks.append(Check(
            "Spending: all purchase rows vs the raw CSV", float(tx_all["amount"].sum()),
            raw_sample_spend_total(sample_path), 0.005,
            "Sum of every negative Amount in the sample file, read line by line with Python's csv "
            "module (before transfers are excluded)."))
    voo = voo.dropna().sort_index()
    # the Shadow page invests only discretionary (wants) spending
    wants = spend[spend["discretionary"]] if "discretionary" in spend.columns else spend
    shadow = build_shadow(wants, voo)
    brute = brute_force_shadow(list(wants["date"]), list(wants["amount"]), list(voo.index),
                               list(voo.to_numpy(dtype=float)))
    checks.append(Check("Shadow: VOO value vs a brute-force loop", shadow.value, brute, 0.005,
                        "Plain Python loop: each purchase buys at the first close on or after its date."))

    if bnd is not None:
        bnd = bnd.dropna().sort_index()
        both = voo.index.intersection(bnd.index)
        mix = build_portfolio(wants, {"VOO": voo, "BND": bnd}, {"VOO": 0.6, "BND": 0.4})
        dates, amts = list(wants["date"]), wants["amount"].to_numpy(dtype=float)
        brute_mix = sum(brute_force_shadow(dates, list(amts * w), list(both), list(s.loc[both].to_numpy(dtype=float)))
                        for s, w in ((voo, 0.6), (bnd, 0.4)))
        checks.append(Check("Portfolio: 60/40 VOO/BND vs a brute-force loop", mix.value, brute_mix, 0.005,
                            "Plain loop: 60% of each purchase buys VOO and 40% buys BND on the first day "
                            "both traded, valued at the latest closes."))

    d = ROTH_DEFAULTS
    n = (d["retirement_age"] - d["current_age"]) * 12
    r = d["rate"] / 12
    span = f"{d['current_age']} to {d['retirement_age']} at {d['rate'] * 100:g}% APR"  # from the defaults
    free = run_free_checks()  # the Roth and Monte Carlo checks, which need no file
    checks.extend(free[:2])
    if disc_monthly:
        app_redirect = float(tvm.roth_projection(d["current_age"], d["retirement_age"], disc_monthly, d["rate"],
                                                 enforce_limit=False).iloc[-1]["balance"])
        checks.append(Check("Roth: redirected discretionary spending vs the annuity formula", app_redirect,
                            disc_monthly * ((1 + r) ** n - 1) / r, 0.005,
                            f"Your discretionary average (${disc_monthly:,.2f}/month) put into the Roth from "
                            f"{span}, closed form typed out here. Uncapped, so it matches the Roth "
                            f"page only while that amount is under the IRA limit (${tvm.IRA_LIMIT_2026 / 12:,.2f}/month). "
                            + _redirect_start_note(disc_monthly, disc_total, d)))

    if disc_monthly and disc_total:
        sg = suggest_monthly(disc_monthly)
        pv = min(disc_total, starting_room(sg.monthly))
        app_sugg = float(tvm.roth_projection(d["current_age"], d["retirement_age"], sg.monthly, d["rate"], pv,
                                             enforce_limit=False).iloc[-1]["balance"])
        checks.append(Check("Roth: suggested plan (your spending as the start, plus the suggestion) vs the formula",
                            app_sugg, pv * (1 + r) ** n + sg.monthly * ((1 + r) ** n - 1) / r, 0.005,
                            f"Start ${pv:,.2f} (your discretionary total) plus the suggested ${sg.monthly:,.0f}/month "
                            f"({sg.share:.0%} of ${disc_monthly:,.2f}, {sg.tier} tier), {span}: "
                            f"PV(1+r)^n + PMT((1+r)^n - 1)/r, typed out here."))

    checks.append(free[2])
    return checks


def _redirect_start_note(disc_monthly: float, disc_total: float | None, d: dict) -> str:
    """Why the Roth page's "all of your wants" row is higher than the redirect check: it adds a
    starting balance, trimmed to the room left under the IRA limit as the Roth page does."""
    why = ("The Roth page's \"all of your wants\" row is higher because it also adds your starting "
           "balance, while this check uses no start and no cap so it matches the bare annuity formula")
    if not disc_total:
        return why + "."
    start = min(disc_total, starting_room(suggest_monthly(disc_monthly).monthly))
    row = float(tvm.roth_projection(d["current_age"], d["retirement_age"], disc_monthly, d["rate"],
                                    start).iloc[-1]["balance"])
    return (why + f" (a starting balance of ${start:,.2f}, your discretionary total trimmed to the IRA "
            f"limit; with the cap that row comes to about ${row:,.2f}).")


def _fmt_value(v: float, unit: str) -> str:
    if unit == "$":
        return f"${v:,.2f}"
    if unit == "%":
        return f"{v:.4%}"
    return f"{v:.6f}"


def _fmt_diff(d: float, unit: str) -> str:
    """Differences a person can read: dollars to the cent, otherwise 6 decimals; a pure
    floating-point speck (well under the display precision) shows as an exact zero."""
    if unit == "$":
        return "$0.00" if abs(d) < 0.005 else f"{'-' if d < 0 else '+'}${abs(d):,.2f}"
    if unit == "%":
        return "0" if abs(d) < 5e-9 else f"{d * 100:+.4f} pts"
    return "0" if abs(d) < 5e-7 else f"{d:+.6f}"


def checks_frame(checks: list[Check]) -> pd.DataFrame:
    """The table on the Proof page. The method for each check is listed separately (how_list)."""
    return pd.DataFrame([{
        "Result": "✓ Pass" if c.passed else "✗ Fail", "Check": c.name,
        "App": _fmt_value(c.app, c.unit), "Independent": _fmt_value(c.independent, c.unit),
        "Difference": _fmt_diff(c.diff, c.unit),
    } for c in checks])


def how_list(checks: list[Check]) -> str:
    """Markdown list: how each check is computed. Dollar signs escaped for Streamlit markdown."""
    def esc(s: str) -> str:  # escape each "$" once; skip ones already escaped
        return re.sub(r"(?<!\\)\$", lambda _m: chr(92) + "$", s)
    return "\n".join(f"{i}. **{esc(c.name)}.** {esc(c.how)}" for i, c in enumerate(checks, 1))


# ---------- Excel workbook with live formulas ----------

def build_workbook(spend: pd.DataFrame, voo: pd.Series, app: dict) -> bytes:
    """Return .xlsx bytes. Every recomputed cell is an Excel formula; app values sit beside them
    with a difference cell, so a grader can audit the math in Excel. `app` holds the app's numbers:
    shadow_value, roth_fv. Built in memory, never saved to disk."""
    import datetime as _dt

    from openpyxl import Workbook
    from openpyxl.chart import LineChart, Reference
    from openpyxl.chart.axis import DateAxis
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.chart.text import RichText, Text
    from openpyxl.chart.title import Title
    from openpyxl.drawing.line import LineProperties
    from openpyxl.drawing.text import (CharacterProperties, Paragraph, ParagraphProperties,
                                       RegularTextRun, RichTextProperties)
    from openpyxl.drawing.text import Font as DrawingFont
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.worksheet.properties import PageSetupProperties
    from openpyxl.workbook.defined_name import DefinedName

    teal, ink, grey = "0A716C", "1F2933", "5B6770"
    money, pct, tol_fmt, date_fmt = '"$"#,##0.00', "0.00%", '"$"0.000', "yyyy-mm-dd"
    f_body = Font(name="Arial", size=10, color=ink)
    f_bold = Font(name="Arial", size=10, color=ink, bold=True)
    f_head = Font(name="Arial", size=10, color="FFFFFF", bold=True)
    f_title = Font(name="Arial", size=16, color=teal, bold=True)
    f_note = Font(name="Arial", size=10, color=grey, italic=True)
    fill_teal = PatternFill("solid", fgColor=teal)
    fill_inputs = PatternFill("solid", fgColor="E3F0EF")  # assumptions
    fill_app = PatternFill("solid", fgColor="F3EEE2")  # numbers exported by the app
    wrap = Alignment(wrap_text=True, vertical="top")
    today = _dt.date.today()

    voo = voo.dropna().sort_index()
    idx = voo.index
    latest, latest_date = float(voo.iloc[-1]), idx[-1].to_pydatetime()
    spend = spend.sort_values("date", kind="stable")
    for key in ("wants_total", "shadow_value", "roth_fv"):
        if app.get(key) is None:  # never guess an app number: a made-up value could show a false PASS
            raise ValueError(f"build_workbook needs the app's {key}; it is missing")
    redirect_ran = app.get("redirect") is not None  # None = that live check did not run
    wants_ran = not spend.empty  # no wants spending: $0 vs $0 would pass without checking anything
    if redirect_ran and app.get("wants_monthly") is None:
        raise ValueError("build_workbook needs the app's wants_monthly when it is given a redirect")
    rows_data = []  # (spent on, amount, bought on, close): dates and amounts only, never text
    for d_, amt in zip(spend["date"], spend["amount"]):
        i = idx.searchsorted(d_, side="left")
        if i < len(idx):
            rows_data.append((d_.to_pydatetime(), float(amt), idx[i].to_pydatetime(), float(voo.iloc[i])))
        else:  # dated after the last close: listed, but with no price, as the app leaves it out
            rows_data.append((d_.to_pydatetime(), float(amt), None, None))
    last = max(len(rows_data) + 1, 2)  # the last row of purchases, priced or not
    n_priced = sum(1 for r in rows_data if r[2] is not None)
    last_priced = max(n_priced + 1, 2)  # unpriced ones sort last, so priced rows are 2..last_priced
    d = ROTH_DEFAULTS
    n_months = (d["retirement_age"] - d["current_age"]) * 12
    na = "n/a"  # app-default assumptions have no date of their own
    app_vals = dict(
        wants_total=float(app["wants_total"]),
        shadow=float(app["shadow_value"]), roth=float(app["roth_fv"]),
        redirect=float(app["redirect"]) if redirect_ran else na,
        wants_monthly=float(app["wants_monthly"]) if redirect_ran else na)

    wb = Workbook()
    sums = wb.active
    sums.title = "Summary"
    ins, roth, shadow, chk, about = (wb.create_sheet(n) for n in ("Inputs", "Roth", "Shadow", "Checks", "About"))
    for ws in wb.worksheets:
        ws.sheet_view.showGridLines = False

    def put(ws, ref, value, fmt=None, font=f_body, fill=None, align=None):
        c = ws[ref]
        c.value = value
        c.font = font
        if fmt:
            c.number_format = fmt
        if fill:
            c.fill = fill
        if align:
            c.alignment = align
        return c

    def bar(ws, row, c1, c2):
        for col in range(c1, c2 + 1):
            c = ws.cell(row, col)
            c.font, c.fill = f_head, fill_teal
            c.alignment = Alignment(wrap_text=True, vertical="center")

    def widths(ws, spec):
        for col, w in spec.items():
            ws.column_dimensions[col].width = w

    def name(nm, ws, ref):
        col, row = "".join(ch for ch in ref if ch.isalpha()), "".join(ch for ch in ref if ch.isdigit())
        wb.defined_names[nm] = DefinedName(nm, attr_text=f"{ws.title}!${col}${row}")

    def style_line(series, color, dashed=False):
        series.smooth = False
        series.marker.symbol = "none"
        series.graphicalProperties.line.solidFill = color
        series.graphicalProperties.line.width = 28575
        if dashed:
            series.graphicalProperties.line.dashStyle = "dash"

    def _font(size, bold=False, rot=None):
        cp = CharacterProperties(latin=DrawingFont(typeface="Arial"), sz=size, b=bold, solidFill=ink)
        body = RichTextProperties(rot=rot, vert="horz") if rot is not None else None
        return cp, RichText(bodyPr=body, p=[Paragraph(pPr=ParagraphProperties(defRPr=cp), endParaRPr=cp)])

    def _title(text, size, bold):
        cp, _ = _font(size, bold)
        para = Paragraph(pPr=ParagraphProperties(defRPr=cp), r=[RegularTextRun(rPr=cp, t=text)])
        return Title(tx=Text(rich=RichText(p=[para])), overlay=False)

    def finish_chart(ch, title, x_title, y_title, width, height, x_rot=None):
        ch.title, ch.style, ch.roundedCorners = _title(title, 1200, True), 2, False
        ch.x_axis.title, ch.y_axis.title = _title(x_title, 900, False), _title(y_title, 900, False)
        ch.y_axis.number_format = '"$"#,##0'
        ch.x_axis.delete = ch.y_axis.delete = False
        ch.y_axis.majorGridlines.spPr = GraphicalProperties(ln=LineProperties(solidFill="D9DEE2", w=9525))
        ch.x_axis.txPr, ch.y_axis.txPr = _font(900, rot=x_rot)[1], _font(900)[1]
        ch.legend.position, ch.legend.overlay = "b", False
        ch.legend.txPr = _font(900)[1]
        ch.width, ch.height = width, height

    def roth_chart(width, height):
        rc = LineChart()
        rc.add_data(Reference(roth, min_col=11, max_col=12, min_row=4, max_row=5 + years), titles_from_data=True)
        rc.set_categories(Reference(roth, min_col=10, min_row=5, max_row=5 + years))
        style_line(rc.series[0], teal)
        style_line(rc.series[1], grey, dashed=True)
        finish_chart(rc, "Roth balance by age", "Age", "Dollars", width, height)
        rc.x_axis.tickLblSkip = 4  # 21, 25, ... 65: the last age shows
        rc.x_axis.tickMarkSkip = 4
        return rc

    def shadow_chart(width, height):
        sc = LineChart()
        sc.add_data(Reference(shadow, min_col=7, max_col=8, min_row=1, max_row=last_priced), titles_from_data=True)
        sc.set_categories(Reference(shadow, min_col=1, min_row=2, max_row=last_priced))
        style_line(sc.series[0], grey, dashed=True)
        style_line(sc.series[1], teal)
        # no data labels: the two end values are within a few dollars, so any label sat on a line end.
        # The Summary sheet states them in a note under the chart instead.
        sc.x_axis = DateAxis(crossAx=100)
        sc.x_axis.number_format = "mmm yy"
        sc.x_axis.majorTimeUnit = "months"
        sc.y_axis.crossAx = 500
        finish_chart(sc, "Money put in vs what it was worth (running total)", "Purchase date", "Dollars",
                     width, height)
        return sc

    def print_setup(ws, title_rows=None, area=None):
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        if title_rows:
            ws.print_title_rows = title_rows
        if area:
            ws.print_area = area

    def head_align(ws, row, cols, horizontal):
        for col in cols:
            ws.cell(row, col).alignment = Alignment(horizontal=horizontal, vertical="center", wrap_text=True)

    # ---------- Inputs ----------
    put(ins, "A1", "Inputs: every assumption in one place", font=f_title)
    put(ins, "A2", "Formulas on the other sheets read these cells by name. Change one and the workbook recalculates.",
        font=f_note)
    heads = ["Input", "Value", "Source", "Date", "Named range"]
    for j, h in enumerate(heads, 1):
        ins.cell(4, j, h)
    bar(ins, 4, 1, 5)
    head_align(ins, 4, (2,), "right")
    head_align(ins, 4, (4,), "left")
    assumptions = [
        ("Annual return (APR)", d["rate"], pct, "App default, same as the Roth page", na, "Rate"),
        ("Starting age", d["current_age"], "0", "App default, same as the Roth page", na, "StartAge"),
        ("Retirement age", d["retirement_age"], "0", "App default, same as the Roth page", na, "RetireAge"),
        ("Monthly Roth contribution", d["monthly"], money, "App default, same as the Roth page", na, "Monthly"),
        ("Starting Roth balance", 0.0, money, "App default, same as the Roth page", na, "StartBalance"),
        ("Latest VOO close", latest, money, "Yahoo Finance dividend-adjusted close (see PriceSource)", latest_date, "VOO_Latest"),
        ("Date of that close", latest_date, date_fmt, "Last trading day in the price file", latest_date, "VOO_Date"),
        ("Price source", "Yahoo Finance dividend-adjusted close", None, "Where the VOO prices come from", latest_date, "PriceSource"),
        ("IRA contribution limit, 2026", tvm.IRA_LIMIT_2026, money, "IRS Notice 2025-67", "2026 tax year", "IRA_Limit"),
        ("IRA catch-up (age 50+), 2026", tvm.IRA_CATCHUP_2026, money, "IRS Notice 2025-67", "2026 tax year", "IRA_Catchup"),
        ("Tolerance for a PASS", 0.005, tol_fmt, "Half a cent: the app rounds to the cent", na, "Tolerance"),
    ]
    for i, (lab, val, fmt, src, when, nm) in enumerate(assumptions, start=5):
        put(ins, f"A{i}", lab, fill=fill_inputs)
        is_text = isinstance(val, str)  # text values read left, numbers right
        put(ins, f"B{i}", val, fmt, fill=fill_inputs,
            align=Alignment(horizontal="left" if is_text else "right", vertical="top", wrap_text=is_text))
        put(ins, f"C{i}", src, fill=fill_inputs)
        put(ins, f"D{i}", when, date_fmt if not isinstance(when, str) else None, fill=fill_inputs,
            align=Alignment(horizontal="left"))
        put(ins, f"E{i}", nm, fill=fill_inputs)
        name(nm, ins, f"B{i}")
        if is_text:
            ins.row_dimensions[i].height = 28
    for j, h in enumerate(["From the app", "Value", "Source", "Date", "Named range"], 1):
        ins.cell(17, j, h)
    bar(ins, 17, 1, 5)
    head_align(ins, 17, (2,), "right")
    head_align(ins, 17, (4,), "left")
    from_app = [
        ("Wants spent, total", app_vals["wants_total"], money, "App: your discretionary purchases (amounts only)", "App_WantsTotal"),
        ("Shadow value in VOO", app_vals["shadow"], money, "App: Shadow page, wants invested in VOO", "App_Shadow"),
        ("Roth balance at retirement", app_vals["roth"], money, "App: Roth projection, default inputs", "App_RothFV"),
        ("Roth if wants went in instead", app_vals["redirect"], money,
         f"App: Proof check, redirected wants, {d['current_age']} to {d['retirement_age']}", "App_Redirect"),
        ("Wants per month (average)", app_vals["wants_monthly"], money, "App: discretionary monthly average", "WantsMonthly"),
    ]
    ran_note = "App: 1 = the app ran this check, 0 = it did not (the check then reads NOT RUN, never PASS)"
    ran_flags = [  # 1 = the app ran the check and gave its number; 0 = it did not
        ("Ran: wants total", 1 if wants_ran else 0, ran_note, "App_WantsTotal_Ran"),
        ("Ran: shadow value", 1 if wants_ran else 0, ran_note, "App_Shadow_Ran"),
        ("Ran: Roth balance", 1, ran_note, "App_RothFV_Ran"),
        ("Ran: Roth if wants went in instead", 1 if redirect_ran else 0, ran_note, "App_Redirect_Ran"),
    ]
    for i, (lab, val, fmt, src, nm) in enumerate(from_app, start=18):
        put(ins, f"A{i}", lab, fill=fill_app)
        put(ins, f"B{i}", val, fmt, fill=fill_app, align=Alignment(horizontal="right"))
        put(ins, f"C{i}", src, fill=fill_app)
        put(ins, f"D{i}", today, date_fmt, fill=fill_app, align=Alignment(horizontal="left"))
        put(ins, f"E{i}", nm, fill=fill_app)
        name(nm, ins, f"B{i}")
    for i, (lab, val, src, nm) in enumerate(ran_flags, start=18 + len(from_app)):
        put(ins, f"A{i}", lab, fill=fill_app)
        put(ins, f"B{i}", val, "0", fill=fill_app, align=Alignment(horizontal="right"))
        put(ins, f"C{i}", src, fill=fill_app)
        put(ins, f"D{i}", today, date_fmt, fill=fill_app, align=Alignment(horizontal="left"))
        put(ins, f"E{i}", nm, fill=fill_app)
        name(nm, ins, f"B{i}")
    widths(ins, {"A": 34, "B": 22, "C": 58, "D": 14, "E": 22})
    ins.freeze_panes = "A5"
    print_setup(ins, "4:4", f"A1:E{17 + len(from_app) + len(ran_flags)}")

    # ---------- Roth ----------
    put(roth, "A1", "Roth IRA: closed form and a month-by-month check", font=f_title)
    put(roth, "A2", "Deposits at the end of each month, like core/tvm.py: balance = previous x (1 + Rate/12) + Monthly.",
        font=f_note)
    for j, h in enumerate(["Month", "Age", "Contribution", "Balance", "Contributions so far"], 1):
        roth.cell(4, j, h)
    for j, h in enumerate(["Closed form vs month loop", "Value"], 7):
        roth.cell(4, j, h)
    for j, h in enumerate(["Age (year end)", "Roth balance", "Contributions so far"], 10):
        roth.cell(4, j, h)
    for a, b in ((1, 5), (7, 8), (10, 12)):
        bar(roth, 4, a, b)
    first, end = 5, 4 + n_months
    for m in range(1, n_months + 1):
        r = 4 + m
        put(roth, f"A{r}", m, "0")
        put(roth, f"B{r}", f"=StartAge+INT((A{r}-1)/12)", "0")
        put(roth, f"C{r}", "=Monthly", money)
        prev = "StartBalance" if m == 1 else f"D{r - 1}"
        put(roth, f"D{r}", f"={prev}*(1+Rate/12)+C{r}", money)
        put(roth, f"E{r}", f"=StartBalance+C{r}" if m == 1 else f"=E{r - 1}+C{r}", money)
        if m % 12 == 0:  # a thin rule under every year
            for col in "ABCDE":
                roth[f"{col}{r}"].border = Border(bottom=Side(style="thin", color="C5CCD1"))
    summary_rows = [
        ("Closed form: FV()", "=FV(Rate/12,(RetireAge-StartAge)*12,-Monthly,-StartBalance,0)", money),
        ("Month-by-month last balance", f"=D{end}", money),
        ("Difference", "=ROUND(H6-H5,6)", money),
        ("Months from the inputs", "=(RetireAge-StartAge)*12", "0"),
        ("Months in the schedule", f"=COUNT(A{first}:A{end})", "0"),
        ("Money put in by the end", f"=E{end}", money),
    ]
    for i, (lab, f, fmt) in enumerate(summary_rows, start=5):
        put(roth, f"G{i}", lab, font=f_bold)
        put(roth, f"H{i}", f, fmt)
    years = d["retirement_age"] - d["current_age"]
    # row 5 is the starting age (so the chart runs from the starting age to 65 and a label every
    # 4 years lands on both ends); row 5 + k is the balance after k years
    put(roth, "J5", "=StartAge", "0")
    put(roth, "K5", "=StartBalance", money)
    put(roth, "L5", "=StartBalance", money)
    for k in range(1, years + 1):
        r = 5 + k
        put(roth, f"J{r}", f"=J{r - 1}+1", "0")
        put(roth, f"K{r}", f"=D{4 + 12 * k}", money)
        put(roth, f"L{r}", f"=E{4 + 12 * k}", money)
    widths(roth, {"A": 8, "B": 7, "C": 14, "D": 17, "E": 21, "F": 3, "G": 34, "H": 17, "I": 3,
                  "J": 16, "K": 17, "L": 21})
    roth.freeze_panes = "A5"
    # the chart sits under the check cells, left of the year table, so it stays inside columns A to L
    roth.add_chart(roth_chart(10.2, 8.2), "G12")
    print_setup(roth, "4:4", f"A1:L{end}")

    # ---------- Shadow ----------
    sh_heads = ["Spent on", "Amount", "Bought on", "VOO close", "Shares", "Worth now",
                "Money put in to date", "Worth on that date"]
    for j, h in enumerate(sh_heads, 1):
        shadow.cell(1, j, h)
    bar(shadow, 1, 1, 8)
    for i, (spent, amt, bought, close) in enumerate(rows_data, start=2):
        put(shadow, f"A{i}", spent, date_fmt)
        put(shadow, f"B{i}", amt, money)
        put(shadow, f"G{i}", f"=SUM($B$2:B{i})", money)
        if bought is None:  # after the last close: no price, no shares, no worth
            put(shadow, f"C{i}", "no close yet", font=f_note, align=Alignment(horizontal="left"))
            continue
        put(shadow, f"C{i}", bought, date_fmt)
        put(shadow, f"D{i}", close, money)
        put(shadow, f"E{i}", f"=B{i}/D{i}", "0.000000")
        put(shadow, f"F{i}", f"=E{i}*VOO_Latest", money)
        put(shadow, f"H{i}", f"=SUM($E$2:E{i})*D{i}", money)
    unpriced_sum = f"=SUM(B{n_priced + 2}:B{last})" if n_priced + 1 < last else "=0"
    for i, (lab, f, fmt) in enumerate([
            ("Total spent", f"=SUM(B2:B{last})", money), ("Latest VOO close", "=VOO_Latest", money),
            ("Price date", "=VOO_Date", date_fmt), ("Worth now", f"=SUM(F2:F{last_priced})", money),
            ("Gain or loss", "=K4-(K1-K6)", money), ("Not priced yet (no close)", unpriced_sum, money)],
            start=1):
        put(shadow, f"J{i}", lab, font=f_bold)
        put(shadow, f"K{i}", f, fmt)
    widths(shadow, {"A": 13, "B": 13, "C": 13, "D": 13, "E": 13, "F": 15, "G": 22, "H": 21, "I": 3,
                    "J": 26, "K": 18, "L": 14, "M": 14})
    shadow.freeze_panes = "A2"
    if n_priced:
        # under the summary cells, left of column N: about 520px wide
        shadow.add_chart(shadow_chart(13.4, 8.2), "J7")
    print_setup(shadow, "1:1", f"A1:M{max(last, 24)}")

    # ---------- Checks ----------
    put(chk, "A1", "Checks: the app's number against this workbook's own formulas", font=f_title)
    put(chk, "A2", "A check passes when the difference is within the tolerance on the Inputs sheet.", font=f_note)
    for j, h in enumerate(["Check", "What it proves", "Compared against", "Value A", "Value B", "Tolerance",
                           "Difference", "Result", "If not run, why"], 1):
        chk.cell(3, j, h)
    bar(chk, 3, 1, 9)
    head_align(chk, 3, (4, 5, 6, 7), "right")
    head_align(chk, 3, (8,), "center")
    # (name, what it proves, compared against, value A, value B, the Ran flag or None, why it could be skipped)
    checks_rows = [
        ("Wants spent: total",
         "The app's wants total equals the sum of every purchase amount listed on the Shadow sheet, priced or not.",
         "App vs SUM of purchases", "=App_WantsTotal", f"=SUM(Shadow!B2:B{last})",
         "App_WantsTotal_Ran", "needs wants spending"),
        ("Shadow: value in VOO",
         "The app's shadow value equals each purchase's amount divided by its VOO close, times the latest close, "
         "added up here. Purchases dated after the last close have no price yet and are left out, as in the app.",
         "App vs VOO recompute", "=App_Shadow", f"=SUM(Shadow!F2:F{last_priced})",
         "App_Shadow_Ran", "needs wants spending"),
        ("Roth: app vs FV()",
         "The app's Roth balance at retirement equals Excel's FV() on the Roth sheet (cell H5).",
         "App vs FV()", "=App_RothFV", "=Roth!$H$5", "App_RothFV_Ran", "the app's Roth balance was not given"),
        ("Roth: month-by-month loop",
         f"The {n_months}-month schedule on the Roth sheet ends at the same balance as the closed-form FV().",
         f"FV() vs {n_months}-month loop", "=Roth!$H$5", f"=Roth!$D${end}", None, ""),
        ("Roth: wants redirected",
         "The app's Roth balance if the average wants spending went into a Roth from the starting to the retirement age equals FV() on that monthly amount.",
         "App vs FV() on wants", "=App_Redirect", "=FV(Rate/12,(RetireAge-StartAge)*12,-WantsMonthly,0,0)",
         "App_Redirect_Ran", "needs wants spending"),
    ]
    for i, (nm, why, vs, a_f, b_f, ran, reason) in enumerate(checks_rows, start=4):
        put(chk, f"A{i}", nm, font=f_bold, align=wrap)
        put(chk, f"B{i}", why, align=wrap)
        put(chk, f"C{i}", vs, align=wrap)
        top_r = Alignment(horizontal="right", vertical="top")
        if ran:  # a check the app did not run reads n/a and NOT RUN, never PASS
            skip = f"{ran}=0"
            put(chk, f"D{i}", f'=IF({skip},"n/a",{a_f[1:]})', money, align=top_r)
            put(chk, f"E{i}", f'=IF({skip},"n/a",{b_f[1:]})', money, align=top_r)
            put(chk, f"G{i}", f'=IF({skip},"n/a",ROUND(D{i}-E{i},6))', money, align=top_r)
            put(chk, f"H{i}", f'=IF({skip},"NOT RUN",IFERROR(IF(ABS(G{i})<=F{i},"PASS","MISMATCH"),"MISMATCH"))',
                font=f_bold, align=Alignment(horizontal="center", vertical="top"))
        else:
            put(chk, f"D{i}", a_f, money, align=top_r)
            put(chk, f"E{i}", b_f, money, align=top_r)
            put(chk, f"G{i}", f"=ROUND(D{i}-E{i},6)", money, align=top_r)
            put(chk, f"H{i}", f'=IFERROR(IF(ABS(G{i})<=F{i},"PASS","MISMATCH"),"MISMATCH")', font=f_bold,
                align=Alignment(horizontal="center", vertical="top"))
        put(chk, f"F{i}", "=Tolerance", tol_fmt, align=top_r)
        put(chk, f"I{i}", reason, font=f_note, align=wrap)
        chk.row_dimensions[i].height = 56 if i == 5 else 42
    n_checks = len(checks_rows)
    c_last = 3 + n_checks
    # the reasons of the checks that say NOT RUN, joined, each distinct reason once; the Summary banner
    # quotes this cell. A row skips its reason when an earlier NOT RUN row already gave the same one.
    parts = "&".join(
        f'IF(H{r}="NOT RUN",I{r}&", ","")' if r == 4 else
        f'IF(AND(H{r}="NOT RUN",COUNTIFS(H$4:H{r - 1},"NOT RUN",I$4:I{r - 1},I{r})=0),I{r}&", ","")'
        for r in range(4, c_last + 1))
    put(chk, f"A{c_last + 2}", "Checks not run", font=f_bold)
    put(chk, f"B{c_last + 2}", f'=IF(COUNTIF(H4:H{c_last},"NOT RUN")=0,"",LEFT({parts},LEN({parts})-2))', align=wrap)
    widths(chk, {"A": 28, "B": 58, "C": 24, "D": 18, "E": 18, "F": 12, "G": 14, "H": 13, "I": 26})
    chk.freeze_panes = "A4"
    print_setup(chk, "3:3", f"A1:I{c_last + 2}")

    # ---------- Summary ----------
    put(sums, "A1", "Spend Shadow cross-check (FIN 440)", font=f_title)
    put(sums, "A2", f'="Built from Spend Shadow on {today:%Y-%m-%d}. VOO prices as of "&TEXT(VOO_Date,"yyyy-mm-dd")&"."',
        font=f_note)
    rng = f"Checks!$H$4:$H${c_last}"
    sums.merge_cells("A4:G4")
    put(sums, "A4",
        f'=IF(COUNTIF({rng},"PASS")=ROWS({rng}),"ALL "&ROWS({rng})&" CHECKS PASS",'
        f'IF(AND(COUNTIF({rng},"PASS")>0,COUNTIF({rng},"PASS")+COUNTIF({rng},"NOT RUN")=ROWS({rng})),'
        f'"ALL "&COUNTIF({rng},"PASS")&" CHECKS RUN PASS ("&COUNTIF({rng},"NOT RUN")&" not run: "&Checks!$B${c_last + 2}&")",'
        f'"MISMATCH: see Checks"))',
        font=Font(name="Arial", size=14, color="FFFFFF", bold=True), fill=fill_teal,
        align=Alignment(horizontal="center", vertical="center"))
    sums.row_dimensions[4].height = 30
    for j, h in enumerate(["Check", "What this proves", "Compared against", "Value A", "Value B", "Difference",
                           "Result"], 1):
        sums.cell(6, j, h)
    bar(sums, 6, 1, 7)
    head_align(sums, 6, (4, 5, 6), "right")
    head_align(sums, 6, (7,), "center")
    for k in range(n_checks):
        r, src = 7 + k, 4 + k
        put(sums, f"A{r}", f"=Checks!A{src}", font=f_bold, align=wrap)
        put(sums, f"B{r}", f"=Checks!B{src}", align=wrap)
        put(sums, f"C{r}", f"=Checks!C{src}", align=wrap)
        put(sums, f"D{r}", f"=Checks!D{src}", money, align=Alignment(horizontal="right", vertical="top"))
        put(sums, f"E{r}", f"=Checks!E{src}", money, align=Alignment(horizontal="right", vertical="top"))
        put(sums, f"F{r}", f"=Checks!G{src}", money, align=Alignment(horizontal="right", vertical="top"))
        put(sums, f"G{r}", f"=Checks!H{src}", font=f_bold, align=Alignment(horizontal="center", vertical="top"))
        sums.row_dimensions[r].height = 56 if k == 1 else 32
    widths(sums, {"A": 28, "B": 62, "C": 24, "D": 16, "E": 16, "F": 14, "G": 13})
    # both charts below the table, side by side, about 1230px wide in all (column B ends near 640px)
    chart_row = 7 + n_checks + 1
    sums.add_chart(roth_chart(16.5, 9.0), f"A{chart_row}")
    if n_priced:
        sums.add_chart(shadow_chart(15.0, 9.0), f"C{chart_row}")
        # the end values, under the right-hand chart (a data label would sit on the lines). The chart ends on
        # the last priced purchase; the Shadow check above values the same shares at the latest close.
        put(sums, f"C{chart_row + 18}",
            f'="On the last purchase date ("&TEXT(Shadow!A{last_priced},"mmm d, yyyy")&"): money put in "'
            f'&TEXT(Shadow!G{last_priced},"$#,##0.00")&", worth "&TEXT(Shadow!H{last_priced},"$#,##0.00")'
            f'&". At the latest close: "&TEXT(Shadow!$K$4,"$#,##0.00")&" (Shadow check above)."',
            font=f_note, align=Alignment(wrap_text=True, vertical="top"))
        sums.merge_cells(f"C{chart_row + 18}:G{chart_row + 18}")
        sums.row_dimensions[chart_row + 18].height = 30
    print_setup(sums, "6:6", f"A1:G{chart_row + 19}")
    green = dict(fill=PatternFill("solid", bgColor="C6EFCE", fgColor="C6EFCE"), font=Font(color="006100", bold=True))
    red = dict(fill=PatternFill("solid", bgColor="FFC7CE", fgColor="FFC7CE"), font=Font(color="9C0006", bold=True))
    grey_cf = dict(fill=PatternFill("solid", bgColor="D9D9D9", fgColor="D9D9D9"), font=Font(color="595959", bold=True))
    for ws, ref in ((chk, f"H4:H{c_last}"), (sums, f"G7:G{6 + n_checks}")):
        ws.conditional_formatting.add(ref, CellIsRule(operator="equal", formula=['"PASS"'], **green))
        ws.conditional_formatting.add(ref, CellIsRule(operator="equal", formula=['"MISMATCH"'], **red))
        ws.conditional_formatting.add(ref, CellIsRule(operator="equal", formula=['"NOT RUN"'], **grey_cf))

    # ---------- About ----------
    put(about, "A1", "About this workbook", font=f_title)
    lines = [
        "What it is: a cross-check of the Spend Shadow app (FIN 440). Each number the app shows is recomputed here with live Excel formulas.",
        f"How to read it: open Summary. If the banner says ALL {n_checks} CHECKS PASS, every app number matches this workbook within half a cent. "
        "A check the app could not run reads NOT RUN (grey) and is never counted as a pass; the banner then says how many ran and why the rest did not.",
        "Recalculating: Excel recalculates when the file opens. Press F9 to force it, or change a cell on Inputs and watch the checks react.",
        "Where the numbers come from: the shaded From the app block on Inputs holds the app's own results. Everything else is a formula, or a date, amount or closing price copied from your file.",
        f"Built from Spend Shadow on {today:%Y-%m-%d}. VOO prices as of {latest_date:%Y-%m-%d}.",
        '="Prices: "&PriceSource&", latest close "&TEXT(VOO_Date,"yyyy-mm-dd")&"."',
        "Education only, not financial advice.",
        "Contains only dates and amounts from your file, never descriptions.",
    ]
    for i, t in enumerate(lines, start=3):
        put(about, f"A{i}", t, align=Alignment(wrap_text=True, vertical="top"))
        about.row_dimensions[i].height = 30 if len(t) < 200 else 44
    widths(about, {"A": 110})
    print_setup(about)

    wb.active = 0
    for ws in wb.worksheets:
        ws.sheet_view.tabSelected = ws.title == "Summary"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------- the checks that need no file ----------

def run_free_checks() -> list[Check]:
    """The checks that use only the Roth defaults, so they run with no file and no prices:
    the Roth balance against Excel's FV figure and the annuity formula, and the Monte Carlo mean.
    run_checks reuses this, so the numbers are the same with or without a file."""
    d = ROTH_DEFAULTS
    n = (d["retirement_age"] - d["current_age"]) * 12
    r = d["rate"] / 12
    proj = tvm.roth_projection(d["current_age"], d["retirement_age"], d["monthly"], d["rate"],
                               enforce_limit=False)
    app_fv = float(proj.iloc[-1]["balance"])
    closed = d["monthly"] * ((1 + r) ** n - 1) / r
    mc = montecarlo.simulate_roth(d["current_age"], d["retirement_age"], d["monthly"], method="normal",
                                  annual_mean=d["rate"], annual_vol=0.15, n_sims=5000, seed=0,
                                  enforce_limit=False)
    se = float(np.std(mc["final"], ddof=1) / np.sqrt(mc["n_sims"]))
    return [
        Check("Roth: app vs Excel FV(7%/12, 528, -200)", app_fv, ROTH_EXCEL_FV, 0.005,
              "Excel's published answer, rounded to the cent."),
        Check("Roth: app's month-by-month balance vs the annuity formula", app_fv, closed, 0.005,
              "Closed form PMT x ((1+r)^n - 1) / r, typed out here, not the app's TVM code."),
        Check(f"Monte Carlo average vs formula (allowed gap about ${round(3 * se, -3):,.0f})",
              mc["mean_final"], app_fv, 3 * se,
              f"Same average return, so the mean should land within 3 standard errors "
              f"(3 x ${se:,.0f}) of the formula. It uses a fixed seed (0) so the check is "
              f"deterministic and repeatable. Even with normal outcomes about 1 seed in 370 "
              f"lands outside 3 standard errors, and the right skew of the outcomes makes "
              f"that a little more common."),
    ]
