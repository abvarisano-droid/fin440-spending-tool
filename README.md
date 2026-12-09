# Spend Shadow (FIN 440)

**Live:** https://fin440-spending-to-uaoynqbehwjlulmegnfrpf.streamlit.app/

Type an amount, or upload a bank or card CSV, and see where the money went, what it would be worth if every purchase
had bought an index fund instead, and what redirecting some of it into a Roth IRA could grow to.

```
pip install -r requirements.txt
streamlit run streamlit_app.py
python -m pytest            # 822 passed, 0 failed on 2026-12-03, commit 23ab711 (with the old-parser worktree present; without it, 821 passed and 1 skipped) [ASHTON: recheck the count on the final commit]: math, ingest, categoriser, edits, Proof and headless page tests (some need network for Yahoo prices)
```

## Pages
Eight pages, in the order of the top navigation (`streamlit_app.py`). The bar has three menus so it stays on one row: Start (Home, How to use, Upload), Your money (Spending breakdown, Shadow portfolio, Roth calculator) and Explore (Playground, Proof). Home is the default page.

| Page | What it does |
|---|---|
| Home | The landing page (`app_pages/home.py`). A hero (`home_hero`) with the title "Welcome to Spend Shadow", a lede that names the Playground, the one primary button "Upload your bank file", "Use the sample statement" (loads the fictional sample and opens Spending), a trust line (your file is held only for the session and never saved) and a quiet "Try the Playground" link (`home_playground`). Below the fold, the short how-to video next to three numbered steps with links: step 1 ends "Double check and make edits on the Spending Breakdown page."; step 2 links "Try the Shadow Portfolio" and "Try the Roth calculator", then the line "If using typed amounts, check out the Playground." and a "Try the Playground" link; step 3 reads "Proof recomputes formulas a second way. See the status of live checks or download an Excel file to check yourself." The amounts are typed on the Playground, Roth and Shadow pages, not on Home. **Amount-first state** (`core/invest.py`): `amount_once` and `amount_monthly` are plain session values, written when the visitor edits an amount on the Playground or the Roth page's "Enter my own"; `amount_touched` flips on the first edit. A typed monthly of $1 or more also puts the Shadow and Roth pages on "Exact $ per month" at that amount (`invest_mode`, `invest_dollars`). With a file loaded and nothing typed yet, the monthly box on the Playground starts at the suggestion from `core/suggest.py` with a caption "Suggested from your file"; a typed number is never overwritten. Below: the three steps, the privacy note (your file lives in the server session's memory and is never saved; only tickers and dates go to Yahoo Finance) and the disclaimer. Optional media: `assets/landing-howto.mp4` (the under-a-minute how-to: the sample, Spending, the Playground, the Roth percent of wants; captions burned in, muted, no loop, plays once when half in view, a tap unmutes; the poster only under reduced motion) or, without it, `assets/landing-howto-poster.png`. |
| How to use | `app_pages/guide.py`: five numbered steps (an optional screenshot each from `assets/guide/step-N.png`; step 1 reads "Upload a CSV file, generate a sample statement, or plug in numbers in the Playground.", step 2 starts "If uploading a bank file", and step 4 adds "If using typed amounts, check out the Playground." with links Go to Shadow, Go to Roth calculator and Go to Playground), which bank files work (both number styles, day-first or month-first dates, Bank of America summary blocks, headerless Wells Fargo files, the skipped-rows report), a short FAQ, the same under-a-minute how-to video as Home (`assets/landing-howto.mp4`: the fictional sample, Spending, the Shadow portfolio, the Roth calculator on a percent of monthly wants, then the Playground with practice money last, with Home's own demo video frozen on its still in the recording, an AI voice-over (edge-tts, `LANDING_LINES` in `tools/narration.py`) and burned-in captions; muted, no autoplay, press play; it replaced the 2 minute tutorial in v7; re-record with `uv run --with playwright --with edge-tts --with imageio-ffmpeg python tools/record_landing.py`, which starts its own server and writes the video and `assets/landing-howto-poster.png`) and links to the other pages. |
| Upload | Reads any bank CSV, auto-detects date/description/amount (or debit/credit) columns and an optional bank category column, lets you fix the mapping and the purchase sign. The decimal style (`1,234.56` or `1.234,56`) is decided once per column and the date order (day first or month first) once per file; mixed styles stop with a message naming the rows. Amounts are parsed strictly (`core/ingest.py`): only well-formed money reads (`$1,234.56`, `(12.50)`, `$(12.50)`, `(12.50) USD`, `12.50 CR` or `12.50 Cr.`, `USD 12.50`, `US $12.50`, `CAD$ 5`, Indian lakh grouping such as `1,23,456.78` in a dot-decimal column); a three-letter marker must be an ISO 4217 code (SCR is left out on purpose; codes that are English words, such as ALL, TOP, PEN, MAD and COP, count as markers) or one of the local words RM, zł, Kč, kr, Ft, Rs; anything else (`1e5`, `12abc34`, `12.50 FEE`, a CR glued to letters as in `100 USDCR`) is skipped, not guessed, and if every row of a file is unreadable the page stops with an error naming the first bad rows (`all_unreadable_message`). Bank of America checking exports with a summary block above the table load (the real header row is found, and a caption says "Skipped N lines above the header."), and a file with no header row (Wells Fargo style) keeps its first row, even a row with a word like DEBIT in it. Old Mac line endings (a bare carriage return) read as normal line ends, and a file where a quoted cell near the top of the file spans lines, or that the csv module cannot scan, is read as before, without the header search. `tools/diff_ingest.py` compares the old and new amount parsers over invented bank-shaped fixtures (13 cells the old parser read and the new one skips, 4 cells read to different values); its command-line test runs only where the old-parser worktree (`.wt/old-ingest`) exists. After Load, a note counts the skipped rows by reason (refund or credit, zero amount, unreadable date, unreadable amount) and a "See skipped rows" panel shows up to 3 examples per reason with their spreadsheet row. "Use the sample statement" loads a fictional CSV, and "Download the sample CSV" saves it. Uploads are capped at 10 MB. |
| Spending breakdown | Totals, monthly average, discretionary share, by-category and by-month charts, top merchants. Then **Your categories** (above **Cancel a subscription** since 2026-12-09) (`core/edits.py`): split a category by moving some merchants into a new one, flagged as a want or a need (e.g. Target out of Shopping into Home), or rename one (renaming onto an existing name merges them). **All transactions**: change any row's category, or tick **Ignore** to leave a purchase (a gift for family) out of every total on every page. Untick **Want** on a purchase that was really a need: it still counts as spending, but the Shadow portfolio, the Roth and Proof leave it out of wants (kept through renames; a category change or split resets it). Card payments and transfers are excluded by default. Wants are picked by each row's flag, so custom categories work on the Shadow and Roth pages. A caption under Totals gives the share of spending in Other. **Cancel a subscription** (`core/cancel.py`): pick a subscription merchant and copy a cancellation email filled in with your last charge; the app sends no email, you copy the text yourself. Categories come from keyword rules (`core/categorize.py`); when none matches, the bank's own category column (if you map one) is used through `BANK_CATEGORY_MAP`, and otherwise the row is Other. |
| Shadow portfolio | Only discretionary (wants) spending is shadowed: dining, coffee, entertainment, shopping, subscriptions, travel (needs like groceries, gas and bills stay out). Each want buys fractional shares of a ticker (VOO default) at the first trading day's adjusted close on or after the purchase. "How much goes in" (`core/invest.py`, shared with the Roth page): **Percent of wants** (the default; a slider, 100% = every want on its own date) or **Exact $ per month** (that amount buys on the 1st of each calendar month the spending spans; it starts at the Roth suggestion). Shows value now, gain, XIRR and a per-purchase ledger. |
| Shadow portfolio: compare section | The same purchases in up to 4 portfolios (100% VOO, 60/40 VOO/BND, 100% BND, 100% SCHD): value lines plus a table of value, gain, return and XIRR. One-click fund chips (VOO, SCHD, XLV, QQQ, GLD) set the ticker. |
| Roth calculator | "Fund it from: My spending" (the default with data loaded): pick categories (wants by default); what you spent on them becomes the starting balance (trimmed so it plus 12 monthly payments stays within the $7,500 IRA limit; a warning shows if your edits go over) and the monthly amount follows the shared "How much goes in" choice: Percent of wants (a slider that starts at the suggested share; the result is rounded down to the $25 step) or Exact $ per month (the same dollars as the Shadow page). The suggestion is by spending level (`core/suggest.py`: under $200/month of wants suggests 50%, $200 to $500 suggests 35%, over $500 suggests 25%, rounded to $25, capped at $625). "Enter my own" types any numbers (its starting balance and monthly boxes start at the amount typed on the Playground or the Roth page, and stay editable with a file loaded). With nothing loaded, only "Enter my own" exists and a note says to type your own amounts (a one-time starting balance and a monthly amount) and that the results use example inputs until then. A caption states the 2026 IRA limit and its source (`tvm.IRA_LIMIT_SOURCE`, IRS Notice 2025-67). Pages with no usable data (empty Upload, both Upload dead ends, Spending, Shadow, Roth) show "No bank file? Type an amount instead." with links to the Playground and the Roth calculator (`manual_amount_links` in `core/state.py`, container key `manual_entry`). Editable return, APR vs effective rate, end vs start of month, 2026 IRA cap ($7,500 + $1,100 catch-up at 50+). "What your spending could become" shows your plan plus 25%, 50% and all of the monthly average redirected into the Roth. "Show the math" prints the closed-form FV. "With uncertain returns" runs a Monte Carlo (normal or bootstrap from real fund months): percentile fan, median, 5th percentile, odds of a target (the target resets to the fixed-return balance whenever that balance changes). |
| Playground | No file needed (`core/playground.py`). The two amount boxes start at the amount typed on the Playground or the Roth page (or the loaded file's suggestion, captioned "Suggested from your file") and write an edit back. **Race some ETFs**: practice money (a lump sum on the start date, 1 to 10 years back, plus an optional amount on the 1st of every month after it) runs through up to 4 funds (VOO, SCHD, QQQ, BND, XLV, GLD chips, the 60/40 VOO/BND mix priced by `core/portfolios.py`, or any ticker) with the shadow-portfolio pricing rules; a line chart shows each fund's value against the money put in, with worth, gain, return and XIRR per fund (the XIRR cell says "can't compute" when it cannot be computed (none, not a number or infinite), never a fake 0.0% or a "-0.0%"). **Grow a Roth**: one monthly amount from a starting age to retirement at 5%, 7% and a fund's own 10-year CAGR, on the Roth page's TVM engine. |
| Proof | With no file and no sample it still runs the 3 checks that need none (the default Roth against Excel's FV and the annuity formula, and the Monte Carlo mean, from `proof.run_free_checks`) and says the rest and the workbook need a file or the sample. 8 live checks on the sample (up to 7 on an upload; 5 if it has no wants spending), each pairing an app number with an independent recompute (raw-CSV re-read, brute-force loops, Excel's FV figure, the annuity formula for the default and the redirected-wants Roth, PV plus annuity for the suggested plan, a second engine for Monte Carlo, which compares two of the app's own engines), pass/fail with both numbers. On a phone the table is replaced by a list with the check name first. It does not claim every number is live-checked: XIRR, the BND and SCHD portfolios and the Monte Carlo percentiles are not in the live checks. Downloads an Excel workbook built in memory (six sheets: Summary with a formula-driven PASS banner and the two charts, Inputs with named ranges, Roth with FV and a 528-month schedule, Shadow per purchase, Checks, About) whose cells are real formulas next to the app's values; dates and amounts only, never descriptions. Plus how AI built and audited the app. |

**Need help? panel** (`core/help.py`, one button on every page): a keyword search over the help entries and four tabs (how it is verified, when prices were last updated, how to use the app, concepts). When an `ANTHROPIC_API_KEY` secret is set, an "Ask a question" box (`core/help_ai.py`, Claude Haiku 5.5, 30 questions per session) sits above the search. It answers only from the top help entries, the latest price dates and the Proof summary, lists its sources, and falls back to the keyword hits if the API fails. With no key the box is not drawn and the panel works as before.

## Math conventions
- **Spending is gross purchases.** Refunds, deposits and other money coming in are dropped, not
  netted against a category, because a bank CSV can't reliably tell a refund from income. In the
  sample that leaves out 7 money-in rows, among them one $23.40 Amazon return. Card payments and transfers are categorized
  but excluded from totals on every page.
- **Discretionary** = Dining, Coffee, Entertainment, Shopping, Subscriptions, Travel. Transport and
  Gas count as needs.
- **Roth:** month-by-month simulation; matches `FV = PV(1+r)^n + PMT((1+r)^n - 1)/r` (times `(1+r)` if due). APR mode uses r = rate/12, the same as Excel `FV(rate/12, n, -pmt)`. When the IRA cap changes the payment (the age-50 catch-up), "Show the math" splits it into segments, each annuity grown to retirement, and the total equals the simulation. A real return means outputs are in today's dollars.
- **Shadow:** dividend-adjusted closes (dividends reinvested), no fees or taxes. Purchases after the latest price are skipped and counted. XIRR is shown only for spans of a week or more.
- **Portfolios:** each purchase is split by fixed weights and held (no rebalancing). All slices buy on the first day every fund in the mix traded.
- **Risk (engine kept, page removed):** simple daily returns; vol = sample std x sqrt(252); Sharpe on excess returns over the T-bill; beta and alpha by OLS on excess returns (alpha x 252, arithmetic). The purchase window uses a time-weighted unit value (NAV method) so deposits never count as returns. T-bill: bank discount yield to effective annual, `(1/(1 - d*91/360))^(365/91) - 1`. "Above SML" = realized geometric return minus the CAPM expected return.
- **Timing test (engine kept, page removed):** each shuffle moves every purchase to a uniform random trading day between the first and last real buy (seed 0). Percentile = share of shuffles beaten, ties count half.
- **Monte Carlo:** the normal method uses the same average monthly rate as the fixed-return chart, so the mean of the runs should match the closed-form FV (a check shown on the page; it uses a fixed seed of 0 so it is deterministic and repeatable. Even with normal outcomes about 1 seed in 370 lands outside 3 standard errors, and the right skew of the outcomes makes that a little more common); the median is lower because of volatility drag. Bootstrap returns are nominal.

Deploying: see [DEPLOY.md](DEPLOY.md) (Streamlit Community Cloud, Python 3.12, pinned requirements).

## Privacy
Your file is kept in `st.session_state`, which is the session's memory on the server, and is never
saved (a new session starts empty). The app never writes it to disk or logs it (yfinance keeps only a ticker-metadata cache on disk; see DEPLOY.md for the
crash-log caveat). The only outbound requests are to Yahoo Finance, for fund prices: they carry a ticker
and a start date (on the Shadow and Proof pages, your earliest purchase date; on the Playground, a date counted back
from today), and, only when an `ANTHROPIC_API_KEY` secret is set, to the Anthropic API for the optional help chat.
That request carries only the typed question, the top matching help entries, the latest price dates and the Proof
summary (checks passed and the date). With no key the help chat is off and nothing goes to Anthropic.
No amounts, merchants or other rows from your file are sent. Streamlit's own usage telemetry is turned off in
`.streamlit/config.toml` (`gatherUsageStats = false`), and uploads are capped at 10 MB (`maxUploadSize`).
The browser also loads the app's fonts from Google Fonts; that request carries no data from your file.
The Proof workbook is built in memory and never saved on the server. The cancel-a-subscription email is a
text box to copy; nothing is sent. `data/` is gitignored for any real CSVs you keep locally. Never commit
real statements.

## Code layout
- `streamlit_app.py`: navigation entrypoint. `app_pages/`: one file per page (UI only).
- `core/`: pure logic (`ingest`, `categorize`, `edits` for split, rename, ignore and Want, `cancel`, `shadow`, `tvm`, `suggest`, `invest` for the shared "How much goes in" choice, `portfolios`, `playground`, `risk`, `timing`, `montecarlo`, `lab` for page glue, `proof` for the live checks and the workbook) plus `prices` (yfinance + cache), `state`, `freshness` (reloads stale core modules after a deploy) and `ui` (presentation helpers).
- `tests/`: hand-checked TVM and portfolio values, ingest and strict-amount cases, the sample's totals pinned to the cent, categoriser rules and eval, headless page smoke tests.
- `tools/`: dev-only scripts (landing video and tutorial recording, narration, categoriser eval and its dataset fetch). The app never imports them.

## Design
Grok (designer) owns the look: `DESIGN.md`, `.streamlit/config.toml`, `styles.css` and
`core/ui.py`. Roles, file ownership and the phase workflow are in [AGENTS.md](AGENTS.md).
- `core/ui.py` holds every presentation helper: `section(key, title)` (card),
  `kpi_row(key, items)` (metrics row), `chart(altair_chart)` (shared chart styling). Pages only
  call these.
- `core/state.load_styles()` injects `styles.css` automatically once it exists.
- Every block is keyed, so CSS can target `.st-key-<key>`. Keys (from `grep key= app_pages` and `core/ui.py`):
  - Home: `home_hero` (holds `home_copy` with the title, lede, `home_cta`, the lock line and `home_playground` with the Playground link), `home_below` (holds `home_media` only when the how-to video or poster exists, then `home_steps` with `home_step_1` to `home_step_3`), `home_trust`, `home_disclaimer`. Widget keys: `home_upload`, `home_sample`.
  - How to use: `guide_steps` (with `guide_step_1` to `guide_step_5`), `guide_files`, `guide_faq`, `guide_video`
    (only when `assets/landing-howto.mp4` exists), `guide_links`.
  - Upload: `upload_source`, `sample_actions`, `sample_csv_download`, `column_mapper`, `raw_preview`,
    `skipped_rows`, `loaded_summary`, `loaded_kpis`, `loaded_actions`. (`landing_preview`, the tutorial card, moved to
    How to use as `guide_video`.)
  - Spending: `spend_kpis`, `chart_by_category`, `table_by_category`, `chart_by_month`, `top_merchants`,
    `cancel_helper`, `category_editor`, `all_tx`, `swipe_hint_merchants`, `swipe_hint_all_tx`.
  - Shadow: `shadow_controls`, `shadow_kpis`, `chart_shadow`, `shadow_compare`, `compare_table`,
    `swipe_hint_compare`, `shadow_ledger`.
  - Roth: `roth_inputs`, `roth_more`, `roth_kpis`, `chart_roth`, `roth_redirect` (table `redirect_table`),
    `roth_mc_controls`, `roth_sim_more`, `chart_roth_fan`, `roth_mc_kpis`.
  - Playground: `play_controls`, `play_kpis`, `play_chart`, `play_roth_controls`, `play_roth_kpis`,
    `play_roth_chart`, `swipe_hint_play`.
  - Proof: `proof_checks` (table `proof_table`, phone list `proof_list`), `swipe_hint_proof`, `proof_how`,
    `proof_download` (button `proof_xlsx`), `proof_process`, `proof_course` (the FIN 440 chapter links, moved off
    the page headers on Nov 20).
  - Upload (empty or dead end), Spending, Shadow, Roth with no data: `manual_entry` (links to type an amount).
  - Every page: `page_head` (from `ui.page_header`). The shadow signature tile gets `shadow_signature` or
    `shadow_signature_down` from `ui.kpi_row`.
  - Chart helpers: `chart_fan`, `chart_histogram`. The Risk & CAPM and Timing test pages were
    removed on Nov 19, 2026 at Ashton's request; their engines (`core/risk.py`, `core/timing.py`, `core/lab.py`) and
    tests stay in the repo.

## Agent setup (one terminal tab each, all in this folder)
| Tab | Command | Role |
|---|---|---|
| 1 | `grok` | Designer. Reads GROK.md, then AGENTS.md. |
| 2 | `claude --add-dir ..\second-brain` | Builder. CLAUDE.md imports AGENTS.md. |
| 3 | `claude` (new session, first prompt: "You're the auditor") | Auditor, read-only. Say "audit phase N". |

Agents pass work and requests through [HANDOFF.md](HANDOFF.md).

## Data sources
Categoriser tests use a ~500-row sample (`tests/fixtures/categorize_dodatathings_sample.csv`) of two synthetic sets by DoDataThings, MIT License: [us-bank-transaction-categories](https://huggingface.co/datasets/DoDataThings/us-bank-transaction-categories) (v1, revision 52c743e) and [us-bank-transaction-categories-v2](https://huggingface.co/datasets/DoDataThings/us-bank-transaction-categories-v2) (v2, revision 3e8d052). Only the sample is committed; the full files are fetched by hand into a gitignored folder. The data is used for tests only and is not shown in the app. See `tests/fixtures/README.md`.
