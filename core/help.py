"""Content and search for the "Need help?" panel.

Everything here is plain data and pure functions: no network, no price fetch, no keys. The one
search function is `answer(query, context)`: a deterministic keyword match, no AI. The panel
(`render_panel`) is a thin layer over it and is placed once, in streamlit_app.py.

Numbers in the text come from code constants and functions (core/tvm.py, core/proof.py,
core/portfolios.py, core/montecarlo.py), never typed here, so the help cannot drift from the app.
"""

from __future__ import annotations

import html
import inspect
import re
from datetime import date
from functools import lru_cache

import numpy as np
import pandas as pd

from core import montecarlo, portfolios, proof, tvm

# ---------- how-to steps (data only; app_pages/guide.py draws them, the panel lists them) ----------

# (heading, text, [page links]). The screenshots are optional files in assets/guide/.
STEPS = [
    ("Pick a start", "Upload a CSV or PDF file, generate a sample statement, or plug in numbers in the Playground.",
     [("app_pages/playground.py", "Go to Playground", ":material/show_chart:")]),
    ("Load a bank file", "If uploading a bank file, upload a CSV from your bank or card (a text PDF also "
     "works, CSV is best), check the columns the app guessed, then press Load transactions. Or press Use the "
     "sample statement to try a fictional one.",
     [("app_pages/upload.py", "Go to Upload", ":material/upload:")]),
    ("Read the spending", "See totals, categories, months and top merchants. Fix a category, split a merchant "
     "or ignore a purchase, and every page follows.",
     [("app_pages/spending.py", "Go to Spending", ":material/pie_chart:")]),
    ("See what it could be", "The Shadow portfolio shows what your wants would be worth in a fund. The Roth page "
     "shows what part of them could grow to by retirement. If using typed amounts, check out the Playground.",
     [("app_pages/shadow.py", "Go to Shadow", ":material/trending_up:"),
      ("app_pages/roth.py", "Go to Roth calculator", ":material/savings:"),
      ("app_pages/playground.py", "Go to Playground", ":material/show_chart:")]),
    ("Check the math", "Proof recomputes the key numbers a second way and lets you download an Excel workbook "
     "with real formulas.",
     [("app_pages/proof.py", "Go to Proof", ":material/verified:")]),
]

PRICE_SOURCE = "Prices come from Yahoo Finance adjusted closes, cached for one hour."
PROOF_NUDGE = "Open Proof to run the checks."
NO_PRICES = "No prices fetched yet this session. Open a page that shows prices, such as Shadow portfolio."
EXAMPLE_NOTE = "Figures inside the check descriptions are from a made-up example, not your data."
# Questions allowed per visitor session in the AI layer (core/help_ai.py take_question).
HELP_AI_QUESTION_LIMIT = 30


def esc(s: str) -> str:
    """Escape each "$" once so Streamlit markdown does not read a pair as LaTeX."""
    return re.sub(r"(?<!\\)\$", lambda _m: chr(92) + "$", s)


# ---------- entries: one dict per answer (title, text, source, keys) ----------

def _entry(title: str, text: str, source: str, keys: str = "", howto: bool = False) -> dict:
    return {"title": title, "text": text, "source": source, "keys": keys, "howto": howto}


@lru_cache(maxsize=1)
def _proof_checks() -> tuple:
    """Every Proof check, built once on made-up prices so each name and how-text is the real one from
    core/proof.py. No network: the prices are random numbers with a fixed seed."""
    from core.state import SAMPLE_CSV

    def prices(seed: int, vol: float) -> pd.Series:
        rng = np.random.default_rng(seed)
        idx = pd.bdate_range("2026-01-02", periods=200)
        return pd.Series(100 * np.cumprod(1 + rng.normal(0.0004, vol, len(idx))), index=idx)

    spend = pd.DataFrame({
        "date": pd.to_datetime(["2026-01-03", "2026-02-10", "2026-03-15", "2026-05-01", "2026-06-20"]),
        "description": list("abcde"), "amount": [10.0, 25.5, 40.0, 7.25, 100.0], "category": "Dining",
    })
    return tuple(proof.run_checks(spend, spend, prices(1, 0.01), sample_path=SAMPLE_CSV,
                                  bnd=prices(3, 0.003), disc_monthly=150.0, disc_total=900.0))


def verify_entries(ctx: dict) -> list[dict]:
    last = ctx.get("proof")
    if last:
        status = f"Last Proof run: {last['passed']} of {last['total']} checks passed on {last['date']}."
    else:
        status = PROOF_NUDGE
    how = next(h for head, h, _l in STEPS if head == "Check the math")
    out = [_entry("How is this verified?", f"{how} {status}", "app_pages/proof.py",
                  "verified verify verification proof check checks independent recompute excel workbook")]
    out += [_entry(c.name, c.how, "core/proof.py", "verified verify check proof") for c in _proof_checks()]
    return out


def prices_entries(ctx: dict) -> list[dict]:
    seen = ctx.get("prices_seen") or {}
    if seen:
        lines = "\n".join(f"- {t}: latest close {pd.Timestamp(d).date().isoformat()}" for t, d in sorted(seen.items()))
        body = f"{lines}\n\n{PRICE_SOURCE}"
    else:
        body = f"{NO_PRICES}\n\n{PRICE_SOURCE}"
    return [_entry("When were prices last updated?", body, "core/prices.py",
                   "prices price updated latest close date yahoo finance ticker cache hourly fresh")]


def step_entries() -> list[dict]:
    return [_entry(head, body, "app_pages/guide.py", "how do i step guide use", howto=True)
            for head, body, _links in STEPS]


def concept_entries() -> list[dict]:
    d = proof.ROTH_DEFAULTS
    n = (d["retirement_age"] - d["current_age"]) * 12
    r = tvm.periodic_rate(d["rate"])
    fv = tvm.fv_annuity(d["monthly"], r, n)
    due = tvm.fv_annuity(d["monthly"], r, n, due=True)
    eff = tvm.fv_annuity(d["monthly"], tvm.periodic_rate(d["rate"], convention="effective"), n)
    base, catch = tvm.IRA_LIMIT_2026, tvm.IRA_CATCHUP_2026
    older = tvm.annual_limit(tvm.CATCHUP_AGE)
    mix = portfolios.PRESETS["60/40 VOO/BND"]
    sig = inspect.signature(montecarlo.simulate_roth).parameters
    ex = f"${d['monthly']:,.0f} a month at {d['rate']:.0%} for {n} months"
    return [
        _entry("Time value of money",
               "Money now is worth more than the same money later, because it can earn a return. A single "
               "sum grows as FV = PV (1 + r)^n, where r is the rate per period and n is the number of periods.",
               "core/tvm.py (fv_lump)", "tvm compounding compound interest future value lump sum pv"),
        _entry("Future value of an annuity",
               f"Level deposits at the end of each period: FV = PMT [((1 + r)^n - 1) / r]. For {ex}, "
               f"that is ${fv:,.2f}.",
               "core/tvm.py (fv_annuity)", "fv ordinary annuity deposits payments pmt"),
        _entry("Annuity due",
               f"Deposits at the start of each period, so each one earns one more period: FV due = FV x (1 + r). "
               f"Same example: ${due:,.2f}.",
               "core/tvm.py (fv_annuity, due)", "annuity due start of month beginning toggle"),
        _entry("APR vs effective rate",
               f"APR mode uses r = APR / 12. Effective mode uses r = (1 + EAR)^(1/12) - 1. Same example "
               f"gives ${fv:,.0f} with APR and ${eff:,.0f} with an effective rate.",
               "core/tvm.py (periodic_rate)", "apr ear effective annual rate convention nominal rate"),
        _entry("Real vs nominal returns",
               "A real return has inflation taken out, so results are in today's dollars: (1 + real) = "
               "(1 + nominal) / (1 + inflation). The Roth page treats its rate as real. Fund history "
               "(Replay real fund months, CAGR) is nominal.",
               "core/tvm.py (module notes)", "real nominal inflation today's dollars"),
        _entry("XIRR",
               "The yearly return that makes every dated cash flow add to zero: "
               "sum of CF / (1 + r)^(days / 365) = 0. It weights each deposit by how long it was invested. "
               "It shows \"can't compute\" when the span is under 7 days.",
               "core/shadow.py (xirr)", "xirr money-weighted irr annual return cash flows"),
        _entry("CAGR",
               "Compound annual growth rate, the smooth yearly rate between two prices: "
               "(P_end / P_start)^(365 / days) - 1. It is nominal and looks backward.",
               "core/playground.py (cagr)", "cagr geometric average growth rate"),
        _entry("Diversification and 60/40",
               f"Spreading money across assets that do not move together lowers risk. The 60/40 mix puts "
               f"{mix['VOO']:.0%} in VOO (stocks) and {mix['BND']:.0%} in BND (bonds), bought together and "
               f"never rebalanced.",
               "core/portfolios.py (PRESETS)", "diversification 60/40 stock bond mix portfolio risk"),
        _entry("Volatility drag",
               "Bumpy returns grow slower than their average: geometric growth is about the arithmetic "
               "average minus sigma^2 / 2. That is why the Monte Carlo median sits below its mean.",
               "core/montecarlo.py", "volatility drag sigma risk median mean geometric"),
        _entry("Monte Carlo",
               f"The same deposits, but each month's return is random: r ~ Normal(R / 12, sigma / sqrt(12)). "
               f"Defaults: sigma {sig['annual_vol'].default:.0%}, {sig['n_sims'].default:,} runs, fixed seed. "
               f"The fan shows the {', '.join(str(p) for p in montecarlo.PERCENTILES)}th percentiles.",
               "core/montecarlo.py (simulate_roth)", "monte carlo simulation random percentile fan odds"),
        _entry("How is the 5-year projection made?",
               "The Shadow chart extends the fund value 5 years. The center line is value x (1 + CAGR)^5, "
               "where CAGR is the fund's trailing 10-year growth rate from Yahoo adjusted closes (the full "
               "history if it is under 10 years). The shaded band is the 10th to 90th percentile of a "
               "12-month block bootstrap of the fund's real monthly returns, with a fixed seed. It grows only "
               "the money already in: no new deposits, even in Exact $ per month mode. Not a promise.",
               "core/projection.py, core/montecarlo.py",
               "5-year projection forecast future shadow chart dashed line band bootstrap cagr range"),
        _entry("Roth IRA limit",
               f"The 2026 limit is ${tvm.IRA_LIMIT_2026:,.0f}, plus ${catch:,.0f} catch-up at age "
               f"{tvm.CATCHUP_AGE} and older ({tvm.IRA_LIMIT_SOURCE}). The monthly payment is capped at "
               f"limit / 12: ${base / 12:,.2f} before {tvm.CATCHUP_AGE}, ${older / 12:,.2f} from "
               f"{tvm.CATCHUP_AGE}. The limit stays flat in today's dollars. Income eligibility is not modeled.",
               "core/tvm.py (IRA_LIMIT_2026, annual_limit)", "roth ira limit cap catch-up contribution max 50"),
    ]


# ---------- the page map and the how-to entries (text taken from the pages, never invented) ----------

HOW_CANCEL = "How do I cancel a subscription?"
PLAYGROUND = "How do I use the Playground with no file?"
FILES = "Which bank files work?"
NOT_RUN = "What does NOT RUN mean?"
WANT_NEED = "What is a want vs a need?"
SHADOW = "What is the Shadow portfolio?"
SAVED = "Is my data saved?"
START = "Where do I start?"
ALL_WANTS = "What is the \"all of your wants\" number?"
FUNDS = "What are VOO and BND?"
EXCEL = "How do I download the Excel workbook?"
CATEGORY = "How do I change a category?"

# (menu section, page title, what it does). The sections and titles are the ones in streamlit_app.py
# (tests/test_help_chat.py checks they match); the descriptions come from the page ledes and README.
NAV = [
    ("Start", "Home", "the landing page: upload your bank file, or use the sample statement."),
    ("Start", "How to use", "five steps, which bank files work, and a short FAQ."),
    ("Start", "Upload", "load a bank or card CSV or text PDF file, check the columns, press Load transactions."),
    ("Your money", "Spending breakdown", "totals, categories, months and top merchants; fix categories; "
     "Cancel a subscription."),
    ("Your money", "Shadow portfolio", "what your wants would be worth in a fund."),
    ("Your money", "Roth calculator", "what part of your wants could grow to by retirement."),
    ("Explore", "Playground", "no file needed: practice money in funds, and a Roth by age."),
    ("Explore", "Proof", "rechecks the key numbers a second way; download the Excel workbook."),
    ("", "FAQ", "search the help, or browse how numbers are checked, when prices were updated, how to do things and what terms mean."),
]


def page_path(title: str) -> str:
    """"Section > Page" exactly as the top menu shows it."""
    section = next(s for s, t, _d in NAV if t == title)
    return f"{section} > {title}" if section else title


def _wants_list() -> str:
    from core.categorize import DISCRETIONARY
    return ", ".join(c.lower() for c in sorted(DISCRETIONARY))


def _fund(t: str) -> str:
    from core import playground
    return playground.FUNDS[t]


def _mix(t: str) -> str:
    return f"{portfolios.PRESETS['60/40 VOO/BND'][t]:.0%}"


def _task_lines() -> list[tuple[str, str]]:
    """(entry title, step text) for the main tasks. Page paths come from NAV."""
    sp, up, pg_, sh = (page_path(t) for t in ("Spending breakdown", "Upload", "Playground", "Shadow portfolio"))
    pr, ro = page_path("Proof"), page_path("Roth calculator")
    return [
        (HOW_CANCEL, f"1. Load a bank file or the sample statement on {up}. 2. Open {sp}. 3. Scroll to the "
         "Cancel a subscription section and pick the subscription in Subscription to cancel. 4. Copy the email "
         "shown (top-right icon) if you can't find a cancel button; the app sends nothing. The section appears "
         f"only when your file has a subscription. To see what that money could have grown to, open {sh}: "
         "subscriptions count as wants."),
        (PLAYGROUND, f"No file needed. Open {pg_}. Type Put in once ($) and Plus each month ($). The amount "
         "follows you to the other pages. Race some ETFs runs practice money through up to 4 funds; Grow a "
         "Roth runs one monthly amount from a starting age to retirement. The Roth calculator also works "
         "with typed amounts (Enter my own)."),
        (FILES, f"Open {up}. Any CSV from a bank or card site works, and so do text-based PDF statements "
         "(up to 50 pages). CSV is the most reliable. Excel files are not accepted: save them as CSV. "
         "PDFs must have selectable text: scanned, image-only or password-protected "
         "PDFs, and PDFs with no readable table, are refused, and there is no OCR. Screenshots are not accepted. "
         "A PDF is converted to CSV in your session, and the Download as CSV button saves that copy. "
         "Every type goes through the same Check the columns step: the app finds the date, description and "
         "amount columns (or separate debit and credit columns) and lets you fix them. "
         "Both number styles work (1,234.56 and 1.234,56), decided once per column. Dates can be day-first or "
         "month-first, decided once per file. Bank of America files with a summary block and Wells Fargo files "
         "with no header row work. Rows that can't be used are skipped and counted by reason. Only purchases "
         "count as spending; refunds and deposits are left out. Uploads are capped at 10 MB each."),
        (NOT_RUN, f"The Excel workbook on {pr} marks a check NOT RUN when the app had nothing to check, for "
         "example when a file has no wants spending. It never shows PASS for a check that did not run."),
        (WANT_NEED, f"Wants are the discretionary categories: {_wants_list()}. Needs, like groceries, gas and "
         f"bills, stay out. The Shadow portfolio and the Roth calculator use only wants. To change one purchase, "
         f"open All transactions on {sp} and untick Want (it still counts as spending). To turn a need into a "
         "want, split it into a want category in Your categories."),
        (SHADOW, "The Shadow portfolio shows what your wants would be worth in a fund. Each want buys "
         "fractional shares of a ticker (VOO by default) at the first trading day's adjusted close on or after "
         "the purchase, and the page shows value now, gain and XIRR. The app does not use the phrase "
         "opportunity cost; this page is its version of the idea: what the money would be worth if invested "
         f"instead of spent. Open {sh}."),
        (SAVED, "A CSV or PDF file, and the CSV converted from a PDF, is kept only in this session's memory on the "
         "server and is never saved or sent anywhere. Only fund "
         "tickers and dates go to Yahoo Finance for prices; no amounts or merchants. The Excel workbook is "
         "built in memory and holds dates and amounts only, never descriptions. The cancel email is text you "
         "copy; nothing is sent. The optional help chat is sent only your typed question, the fixed app map, the top help "
         "entries, the latest price dates and the Proof summary, never your transactions."),
        (START, f"Open Start > How to use for five steps. Step one is to pick a start: upload a CSV or PDF file on {up}, "
         f"press Use the sample statement, or type amounts in the {pg_} with no file."),
        (ALL_WANTS, f"On the {ro}, the \"What your spending could become\" section shows your plan plus 25%, "
         "50% and all of the monthly average of your wants redirected into the Roth. The \"all of your wants\" "
         "row is higher than the redirect check on Proof because it also adds your starting balance, trimmed to "
         "the room left under the IRA limit; the check uses no start and no cap."),
        (FUNDS, f"VOO is the default fund in the Shadow portfolio ({_fund('VOO')}). BND is the {_fund('BND')} fund. "
         f"The 60/40 mix puts {_mix('VOO')} in VOO and {_mix('BND')} in BND, bought together and never "
         "rebalanced. Your shadow value depends on when each want was bought: each purchase buys at the "
         "first trading day's adjusted close on or after its date."),
        (EXCEL, f"1. Open {pr}. 2. Press Download the cross-check workbook (it needs a file or the sample "
         "statement loaded). It is built in memory, has six sheets with live formulas, and holds dates and "
         "amounts only, never descriptions."),
        (CATEGORY, f"Open {sp}. For one purchase, expand All transactions and change its Category (tick "
         "Ignore to leave it out of every total). For a whole category, use Your categories: Rename a "
         "category (renaming onto an existing name merges them), or Split a category to move some "
         "merchants into a new one."),
    ]


_HOWTO_KEYS = {
    HOW_CANCEL: "cancel unsubscribe subscription subscriptions netflix spotify stop paying email grown",
    PLAYGROUND: "playground no file without file typed amount enter an amount practice money",
    FILES: "bank file files csv upload statement types format accepted number styles date order pdf excel xlsx",
    NOT_RUN: "not run workbook excel check pass",
    WANT_NEED: "want wants need needs discretionary vs difference",
    SHADOW: "shadow portfolio opportunity cost invest instead fund grown grow value",
    SAVED: "saved save data privacy private stored store session file safe sent yahoo",
    START: "start begin beginning first started where get going",
    ALL_WANTS: "all of your wants number row roth redirect higher",
    FUNDS: "voo bnd fund etf index bond bonds stock s&p different number",
    EXCEL: "excel workbook download spreadsheet xlsx cross-check proof",
    CATEGORY: "change category categories rename split recategorize wrong ignore",
}


def howto_entries() -> list[dict]:
    return [_entry(title, text, "app_pages/*.py, README.md", _HOWTO_KEYS[title], howto=True)
            for title, text in _task_lines()]


def app_map() -> str:
    """A short fixed map of the app for the AI prompt, built from NAV and the same page paths."""
    pages = "\n".join(f"- {s} > {t}: {d}" for s, t, d in NAV)
    tasks = "\n".join([
        f"- Cancel a subscription: load a file on {page_path('Upload')}, open {page_path('Spending breakdown')}, "
        f"scroll to Cancel a subscription. Growth: {page_path('Shadow portfolio')}.",
        f"- No file: {page_path('Playground')}, type Put in once and Plus each month.",
        "- Files: a bank or card CSV or text-based PDF (Excel files are not accepted), both number styles, either date order, up to 10 MB each.",
        f"- NOT RUN: a workbook check with nothing to check ({page_path('Proof')}).",
        f"- Wants vs needs: wants ({_wants_list()}) feed the Shadow portfolio and Roth.",
        "- Privacy: your file stays in the session and is never saved.",
    ])
    return f"Pages (menu > page):\n{pages}\nMain tasks:\n{tasks}"


def all_entries(ctx: dict) -> list[dict]:
    return verify_entries(ctx) + prices_entries(ctx) + howto_entries() + step_entries() + concept_entries()


# ---------- search ----------

_STOP = {"a", "an", "the", "is", "are", "do", "does", "i", "how", "what", "of", "to", "and", "in", "it",
         "my", "me", "for", "this", "that", "on", "with", "or", "when", "were", "was", "your", "you", "did",
         "can", "why", "where", "should", "would", "could"}


def _stem(w: str) -> str:
    """A crude, deterministic stem so verified, verify and verification-ish words meet."""
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    elif w.endswith("ied") and len(w) > 4:
        w = w[:-3] + "y"
    elif w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        w = w[:-1]
    elif w.endswith("ing") and len(w) > 5:
        w = w[:-3]
    if w.endswith("ed") and len(w) > 4:
        w = w[:-2]
    if w.endswith("e") and len(w) > 3:
        w = w[:-1]
    return w


def _tokens(s: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[a-z0-9]+", s.lower().replace("'", ""))]


# Words a visitor may use for something the app words differently. Each one also searches for the app's words.
_SYNONYMS = {
    "unsubscribe": "cancel subscription", "cancel": "subscription", "statement": "bank file csv pdf excel",
    "import": "upload file", "upload": "file csv bank", "export": "download", "spreadsheet": "excel workbook",
    "xlsx": "excel workbook", "excel": "workbook download", "private": "privacy saved",
    "privacy": "saved data session", "store": "saved", "save": "saved data session",
    "opportunity": "shadow portfolio invest", "begin": "start", "beginning": "start", "started": "start",
    "recategorize": "change category", "rename": "category", "categorize": "category", "label": "category",
    "format": "file csv pdf excel", "type": "file csv pdf excel", "etf": "fund voo bnd", "bond": "bnd", "stock": "voo",
    "practice": "playground", "invest": "shadow portfolio",
}
_SYNONYMS_STEMMED = {_stem(k): v for k, v in _SYNONYMS.items()}
_HOW_INTENT = re.compile(r"\b(how (do|can|should|would|to)|where|can i|could i)\b")
_PROOF_INTENT = re.compile(r"\b(verif\w*|check\w*|proof|prove\w*|test\w*)\b")
_HOWTO_BONUS, _PROOF_ROW_PENALTY = 4, 4


def answer(query: str, context: dict) -> list[tuple[str, str, str]]:
    """Keyword search over every help entry. Returns (title, text, source), best match first.

    `context` carries session info: {"proof": {"date", "passed", "total"} or None,
    "prices_seen": {ticker: last close date}}. Case-insensitive, deterministic, no network."""
    stop = set(_tokens(" ".join(_STOP)))
    words = set(_tokens(query)) - stop
    if not words:
        return []
    words |= {t for w in list(words) for t in _tokens(_SYNONYMS_STEMMED.get(w, ""))} - stop
    how_intent = bool(_HOW_INTENT.search(query.lower().replace("'", "")))
    wants_proof = bool(_PROOF_INTENT.search(query.lower()))
    scored = []
    for i, e in enumerate(all_entries(context or {})):
        head = set(_tokens(e["title"] + " " + e["keys"]))
        body = set(_tokens(e["text"]))
        score = sum(3 * (w in head) + (w in body) for w in words)
        if score:
            if how_intent and e.get("howto"):
                score += _HOWTO_BONUS
            elif e["source"] == "core/proof.py" and not wants_proof:  # a Proof check row: below real entries
                score = max(score - _PROOF_ROW_PENALTY, 0.5)
        if score:
            scored.append((-score, i, e))
    scored.sort(key=lambda t: (t[0], t[1]))
    return [(e["title"], e["text"], e["source"]) for _s, _i, e in scored]


# ---------- the panel (called once from streamlit_app.py) ----------

def session_context() -> dict:
    import streamlit as st
    return {"proof": st.session_state.get("_proof_last"),
            "prices_seen": dict(st.session_state.get("_prices_seen") or {})}


def _show(entry: dict) -> None:
    import streamlit as st
    st.markdown(f"**{esc(entry['title'])}**\n\n{esc(entry['text'])}")
    st.caption(f"Source: `{entry['source']}`")


def _numbered_lines(s: str) -> str:
    """Put each "1. ", "2. " step on its own line so Markdown draws a real numbered list."""
    return re.sub(r"(?<=\S) (?=\d{1,2}\. )", "\n", s)


AI_HISTORY_KEY = "_help_ai_history"
AI_LIMIT_HIT_KEY = "_help_ai_limit_hit"
AI_STARTERS = ("How do I cancel a subscription?", "Can I try it without a file?", "Is my data saved?")
AI_LIMIT_MESSAGE = (f"You have used all {HELP_AI_QUESTION_LIMIT} questions for this session. "
                    "The FAQ still works.")


THREAD_HEIGHT = 380  # px; styles.css makes it fill the panel
TYPING_HTML = ('<div class="ss-typing" role="status" aria-label="Thinking">'
               '<span></span><span></span><span></span></div>')


def _bubble_text(s: str) -> str:
    """Model and user text for a bubble: HTML-escaped first, then the $ escape."""
    return esc(html.escape(s, quote=False))


def _bubble(kind: str, n, text: str, raw: bool = False) -> None:
    """One message bubble in its own keyed container; kind is "user" or "answer"."""
    import streamlit as st
    with st.container(key=f"need_help_msg_{kind}_{n}"):
        st.markdown(text if raw else _bubble_text(text))


def _open_thread(slot):
    """Open the scroll area in slot and return its flow container; draw into it with `with flow:`."""
    import streamlit as st

    # A fixed-height scroll area, oldest at the top and newest at the bottom (styles.css starts it scrolled down).
    # The inner "flow" is the thread's only child, so a column-reverse scroll area keeps the newest in view.
    # Each key is used once per run, so the flow is opened once and written to before and after the model call.
    with slot.container(height=THREAD_HEIGHT, border=False, key="need_help_thread"):
        return st.container(key="need_help_thread_flow")


def _draw_items(items: list, start: int = 0) -> None:
    """The bubbles for items, numbered from start. Call inside `with flow:`."""
    import streamlit as st

    for n, item in enumerate(items, start):
        _bubble("user", n, item["question"])
        _bubble("answer", n, _numbered_lines(_bubble_text(item["text"])), raw=True)
        sources = (not item["fallback"] and item["sources"]
                   and not re.search(r"(?im)^\s*sources?:", item["text"]))
        if item["fallback"] or sources or item.get("builtin"):
            with st.container(key=f"need_help_msg_meta_{n}"):
                if item["fallback"]:
                    for title, text, source in item["hits"][:3]:
                        _show(_entry(title, text, source))
                elif sources:
                    st.caption("Sources: " + esc(", ".join(item["sources"])))
                if item.get("builtin"):
                    st.caption("From the built-in help, not AI.")


def _ask_block(ctx: dict) -> None:
    """The optional "Ask a question" box. Drawn only when an API key is configured; otherwise nothing."""
    import streamlit as st

    from core import help_ai
    has_key = bool(help_ai.get_api_key())
    asked = ""
    flow = None  # the thread's flow container, once opened for a question
    thread_slot = st.empty()  # the scrolling message thread
    if has_key:
        with st.form("need_help_ai_form", clear_on_submit=True):
            question = st.text_area("Ask a question", key="need_help_ai_question",
                                    max_chars=help_ai.MAX_QUESTION_CHARS, height=110,
                                    placeholder="Ask how something in Spend Shadow works")
            submitted = st.form_submit_button("Ask", key="need_help_ai_submit",
                                              type="primary", width="stretch")
        asked = question.strip() if submitted else ""
    slot = st.empty()  # the starters, below the form
    with slot.container():
        st.caption("Try one:")
        for i, starter in enumerate(AI_STARTERS):
            if st.button(starter, key=f"need_help_ai_starter_{i}", width="stretch"):
                asked = starter
    if asked and not has_key:
        # No key: the starter answers from the built-in help entries, no model, no question budget.
        hits = answer(asked, ctx)
        history = st.session_state.setdefault(AI_HISTORY_KEY, [])
        text = hits[0][1] if hits else "No built-in answer for that. Browse the FAQ."
        history.append({"question": asked, "text": text, "fallback": False,
                        "hits": [], "sources": [], "builtin": True})
    elif asked:
        if not help_ai.take_question(st.session_state):
            st.session_state[AI_LIMIT_HIT_KEY] = True
        else:
            earlier = st.session_state.get(AI_HISTORY_KEY, [])[-HELP_AI_QUESTION_LIMIT:]
            flow = _open_thread(thread_slot)
            with flow:  # earlier exchanges stay visible while the model thinks
                _draw_items(earlier)
                pending_slot = st.empty()
                with pending_slot.container(key="need_help_pending"):
                    _bubble("user", "pending", asked)
                    st.markdown(TYPING_HTML, unsafe_allow_html=True)  # static markup, no user text
            result = help_ai.ask(asked, ctx)
            history = st.session_state.setdefault(AI_HISTORY_KEY, [])
            history.append({"question": asked, **result})
            with flow:
                _draw_items([history[-1]], len(earlier))
            pending_slot.empty()
    items = st.session_state.get(AI_HISTORY_KEY, [])[-HELP_AI_QUESTION_LIMIT:]
    if has_key and items:
        slot.empty()  # with an API key the starters go away once there is a conversation
    if items and flow is None:
        with _open_thread(thread_slot):
            _draw_items(items)
    if has_key:
        left = HELP_AI_QUESTION_LIMIT - st.session_state.get(help_ai.QUESTION_COUNT_KEY, 0)
        st.caption(f"{left} of {HELP_AI_QUESTION_LIMIT} questions left")
    if st.session_state.get(AI_LIMIT_HIT_KEY):
        st.caption(AI_LIMIT_MESSAGE)


def render_panel() -> None:
    """The Ask box, the starters, the history and a link to the FAQ. Never fetches prices."""
    import streamlit as st

    ctx = session_context()
    _ask_block(ctx)
    with st.container(key="need_help_faq_link"):
        st.page_link("app_pages/faq.py", label="Browse the FAQ", icon=":material/quiz:")


def render_faq() -> None:
    """The FAQ page body: the search box and the four tabs. Reads session state only; never fetches prices."""
    import streamlit as st

    ctx = session_context()
    query = st.text_input("Search help", key="faq_search", placeholder="Try annuity due or verified")
    if query.strip():
        hits = answer(query, ctx)
        if not hits:
            st.caption("Nothing found. Try another word, or browse the tabs.")
        for title, text, source in hits[:6]:
            _show(_entry(title, text, source))
        st.divider()

    verify, prices, how, concept = st.tabs(
        ["How is this verified?", "When were prices last updated?", "How do I...?", "Explain a concept"])
    with verify:
        head, *checks = verify_entries(ctx)
        st.markdown(esc(head["text"]))
        st.markdown(proof.how_list(list(_proof_checks())))
        st.caption(f"{EXAMPLE_NOTE} Source: `core/proof.py`")
    with prices:
        _show(prices_entries(ctx)[0])
    with how:
        for entry, (_h, _b, links) in zip(step_entries(), STEPS):
            _show(entry)
            for page, label, icon in links:
                st.page_link(page, label=label, icon=icon)
    with concept:
        for entry in concept_entries():
            _show(entry)
