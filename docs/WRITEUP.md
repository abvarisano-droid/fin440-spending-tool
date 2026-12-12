---
title: "Spend Shadow write-up"
type: project-doc
updated: 2026-12-02
---

# Spend Shadow: FIN 440 project write-up

**Live app:** https://fin440-spending-to-uaoynqbehwjlulmegnfrpf.streamlit.app/ (upload a bank file, try it with practice money, or press "Use the sample statement" there)

*Draft for the group, 2026-12-02. Spending and Roth figures come from the fictional sample file and
the app's own code, and never change. Market figures use Yahoo Finance prices and move daily.
Each place that needs your own words, or a fresh number on submission day, is marked
`[ASHTON: ...]`. Delete the markers when you are done.*

`[ASHTON: rewrite in your words: one short opening paragraph on what Spend Shadow is and why you picked it for FIN 440]`

## 1. What we built
Spend Shadow is a web app that turns a bank or card statement into an investments lab. Upload a
CSV export (or use the fictional sample) and it answers one question several ways: **what is your
spending really costing you as an investor?**

Eight pages, in the order of the top navigation (three menus: Start, Your money, Explore):
0. **Home** and **How to use:** Home is the landing page, a split door. The left side says "Welcome to Spend Shadow" and has the one
   main button, "Upload your bank file", then "Use the sample statement" (the fictional statement; it opens
   Spending) and a line saying your file is held only for the session and never saved. The right side is the
   amount card, "Or try it with practice money": type a one-time amount and a monthly amount, pick Funds (the Playground's
   engine and prices, the last 5 years) or a Roth (the Roth page's engine at an assumed 7%, with the 2026 IRA
   limit), and see what you put in against what it is worth. No file is needed, and the typed amount follows you
   to the Playground, the Roth page and the Shadow page. With a file loaded, the monthly box starts at the
   suggested amount ("Suggested from your file") until you type your own. How to use has five steps, which
   bank files work, a short FAQ and the tutorial video.
1. **Upload:** reads any bank or card CSV and auto-detects the date, merchant and amount columns
   (single amount column, or separate debit and credit). It finds the real header row when an export
   puts a summary block above the table (Bank of America checking; it says "Skipped N lines above
   the header."), and keeps the first row of an export with no header (Wells Fargo style). Old Mac
   line endings (a bare carriage return) read as normal line ends. A file where a quoted cell near the top of the file spans
   lines is read as before, without the header search. (The narrated tutorial video, with an AI voice-over and
   subtitles, now lives on How to use.) Rows it cannot read are skipped and listed, not guessed.
   If every row is unreadable, the page says so and names the first bad rows instead of a generic message.
2. **Spending breakdown:** totals, the discretionary (wants) share, by-category and by-month charts, top
   merchants. You can **split** a category (move some merchants into a new one, flagged want or need),
   **rename** one, **ignore** a purchase (it leaves every total on every page), or **untick Want** on a
   purchase that was really a need (it still counts as spending, but the Shadow portfolio, the Roth and
   Proof leave it out of wants). A **Cancel a subscription** helper writes a copy-ready cancellation
   email for any subscription merchant; the app sends no email, you copy the text yourself.
3. **Shadow portfolio:** what the wants would be worth had each purchase bought an index fund that day,
   with a choice of how much goes in (a percent of wants, or an exact dollar amount each month), one-click
   fund chips, and the same purchases compared across four portfolios.
4. **Roth calculator:** funded from your own spending. What you spent on the categories you pick
   becomes the starting balance, and it suggests a monthly amount based on how much you spend. Time value
   of money, fixed and with uncertain returns (Monte Carlo).
5. **Playground:** no file needed. Race up to four ETFs (or the 60/40 VOO/BND mix, the same preset the
   Shadow page compares) with practice money on real prices, or grow a Roth at a few returns. With no
   bank file, or an upload that finds nothing, the Upload, Spending, Shadow and Roth pages link here
   ("Try an amount in funds") and to the Roth calculator's "Enter my own" ("Try an amount in a Roth
   IRA"), where you type an amount. The Roth page states the 2026 IRA limit and its source (IRS Notice
   2025-67). A fund's yearly return (XIRR) shows "can't compute" when there is no
   answer (none, not a number, or infinite), instead of a made-up 0.0%, and a tiny loss that
   rounds to zero shows 0.0%, never -0.0%.
6. **Proof:** live checks of the key numbers plus an Excel workbook with real formulas, and how AI was
   used.

## 2. The problem it solves
People hear "invest instead of spending" as abstract advice. Spend Shadow makes it concrete and
personal: the purchases are yours, the dates are yours, and the prices are real. It also avoids
the usual "latte calculator" trap of assuming a smooth 7%. It shows a range of outcomes, and it
turns your actual wants spending into a retirement number. It is a what-if tool, not advice.

## 3. How it works (and the class topic behind each part)
Chapters refer to Bodie, Kane & Marcus, *Investments*, 13th edition, as covered in FIN 440.

| Page | What it computes | BKM 13e chapters |
|---|---|---|
| Upload | Reads the CSV, decides the decimal style once per column and the date order once per file, and categorises each merchant by keyword rules. When no rule matches, it falls back to the bank's own category column if the file has one (auto-detected, or pick it), and otherwise leaves the row in Other. | none (data plumbing) |
| Spending breakdown | Gross purchases by category; discretionary (wants) share | Ch 1 (saving vs. consumption), Ch 12 (impulse spending, mental accounting) |
| Shadow portfolio | Each discretionary (wants) purchase buys fractional shares at the first close on or after its date, using dividend-adjusted prices (dividends reinvested). Value today, gain, money-weighted return (XIRR) | Ch 2 (asset classes, stock and bond indexes), Ch 5 (holding-period returns, compounding) |
| Shadow: compare (a section of that page) | The same purchases split 100% VOO, 60/40 VOO/BND, 100% BND, 100% SCHD | Ch 7 (efficient diversification: the stock-bond mix) |
| Roth calculator | FV of a monthly annuity with the 2026 IRA limit and age-50 catch-up; APR vs. effective rate; ordinary annuity vs. annuity due; starting balance = what you spent on the picked categories (PV), suggested monthly by spending tier (PMT); 25%, 50% and all of your monthly wants redirected | Ch 5 (compounding, APR vs. EAR, real vs. nominal returns) |
| Roth: uncertain returns | 5,000 simulated paths by default (normal returns, or replayed real fund months); percentile bands; odds of a target | Ch 5 (normal distribution, arithmetic vs. geometric averages: volatility drag) |
| Playground | The same buy-at-the-first-close rule as the Shadow page, run on practice money across up to four funds; the Roth engine at 5%, 7% and a fund's own 10-year pace | Ch 2 and Ch 5 (our mapping, `[ASHTON: confirm these two chapters fit the Playground]`) |

How the numbers are built, in plain steps:
- Every purchase buys at the first close on or after its date, using dividend-adjusted prices, so the
  shadow value is what that exact purchase stream would hold today. The money-weighted return (XIRR)
  accounts for when each dollar went in, and is shown only for spans of a week or more.
- **Spending is gross purchases.** Refunds, deposits and other money coming in are dropped, not netted,
  because a bank CSV cannot reliably tell a refund from income. Card payments and transfers are
  excluded from totals.
- **Wants** are Dining, Coffee, Entertainment, Shopping, Subscriptions and Travel, unless you split,
  rename or untick. Groceries, gas, transport, health and housing are needs.
- The Roth suggestion is a tiered share of your monthly wants, rounded down to the $25 step (at least
  $25, at most $625 a month): under $200 a month suggests 50%, $200 to $500 suggests 35%, over $500 suggests 25%.
- Strict amount parsing: a cell has to look like money (`$1,234.56`, `(12.50)`, `$(12.50)`,
  `(12.50) USD`, `12.50 CR`, `12.50 Cr.`, `USD 12.50`, `US $12.50`, `CAD$ 5`, `1.234,56`, and Indian
  lakh grouping such as `1,23,456.78` in a dot-decimal column). A three-letter marker must be a real ISO
  4217 currency code (SCR is left out on purpose), or one of the local words RM, zł, Kč, kr, Ft and Rs.
  Codes that are also English words (ALL, TOP, PEN, MAD, COP) read as markers, because they are valid
  codes. Anything else, such as `1e5`,
  `12abc34`, `12.50 FEE`, or a CR glued to letters (`100 USDCR`, which is not read as a credit), is
  skipped and shown in the "skipped rows" panel with its row number, not turned into a number.

`[ASHTON: rewrite in your words: the original plan story, in two or three sentences. What you first wanted to build, and what you built instead]`

## What changed from the original plan
- **Plaid and email or Shop Pay scraping became CSV upload.** Plaid needs API keys, a developer
  account and bank logins, and reading email needs inbox access. A CSV export works with any bank
  or card, needs no credentials, and keeps the data in the session's memory on the server, never saved. Another person can
  still run it on their own real data, which was the goal.
- **The scope grew from "spending and a Roth calculator" into an investments lab.** We added
  a diversification comparison, Monte Carlo uncertainty and a Proof page. Each addition ties back
  to a course chapter.
- **We built, then removed, a Risk & CAPM page and a market-timing test (Nov 19)** to keep the
  app focused on spending, the shadow portfolio and the Roth, and Ashton kept them out because this is
  a personal tool. The engines and their tests are still in the repository.
- **The Roth default is ages 21 to 65.** It is editable, so 60 is one click away.
- **Later additions** (HANDOFF.md has each date): an exact-dollars-per-month option and category
  split, rename and ignore (Nov 20, from Dr. Van Alfen's check-in and Taylor's suggestions); the
  Playground and the Want untick (Nov 30); the cancel-a-subscription helper (Nov 30; `[ASHTON: confirm
  whether it was in the Nov 30 demo]`); then, after the Nov 30 presentation and before final submission,
  the bank-category fallback in categorisation, the skipped-rows report and strict amount parsing
  (December), and, on Dec 2 (PRs #11 to #13, merged before final submission), a Playground XIRR that
  says "can't compute", a stricter amount parser with a differential check against the old one, and
  loading of Bank of America and headerless Wells Fargo exports; and, on Dec 2 (PRs #15 to #19, merged
  before final submission): final polish (escaped merchant name, Proof table hidden on phones), no file
  needed (an amount typed for funds or a Roth works, and every page runs without data), a Proof workbook
  redesign (Summary first, live PASS checks, named inputs, charts), a landing page with a demo video, an
  amount card and a How to use page, and small landing fixes (a neutral "set from the amount you typed"
  note, a script guard fix).

## 4. How AI was used
Three stages, all logged in `HANDOFF.md` with dates.

**Nov 18 to 19: three roles with their own files.** `AGENTS.md` set the rules.
- **Builder (Claude Code):** wrote the app logic, the math engines and the tests.
- **Designer (Grok):** designed the first look: colors, fonts, layout and chart styling.
- **Auditor:** separate, read-only Claude sessions reviewed each phase, reported, and never fixed
  anything, so no agent graded its own work. Grok also audited some of Claude's phases (the phase 6 and
  phase 8 audits, and a read-only audit on Nov 18).

**Claude covered the designer role while Grok was out.** Starting with the HANDOFF entry of Nov 18
"covering the designer role at Ashton's request while Grok is down", Claude did most of the design:
design v2, the v3 and v4 "Liquid Glass" redesigns, the v5 color pass, `DESIGN.md`, `styles.css` and
`core/ui.py`, run through project subagents in `.claude/agents/` (`spend-designer`, `spend-auditor`,
`spend-qa`, `spend-deck`). Grok returned for a design audit and some fixes on Nov 18 and the designer
role was then covered by Claude again. So the look of the final app is mostly Claude's, following the
site style Ashton chose.

**December: an agent team, after the Nov 30 presentation.** The class presentation was on Nov 30. The
December work below came after it and was done before this final submission, so it was not in the
app we presented (`[ASHTON: confirm what was in the Nov 30 demo]`). By HANDOFF, the Playground
and the Want untick were on main on Nov 30 (commit abc8ae9, "Playground live, deck updated") and the deck's
demo path includes the Playground, but the sources do not show the time of day, so confirm it against the
demo. A lead agent, a project-manager agent and worker agents, plus a read-only strategist agent used for
plans and audits, then did, on Dec 1 and Dec 2 (git log of main, PRs #1 to #19):
- QA fixes and an overnight audit (Dec 1, PR #1; logged in `HANDOFF.md`).
- Ingest robustness: decimal commas, day-first dates, skipped-rows report (Dec 1, PR #3) and strict amount
  parsing (Dec 1, PR #9).
- Categorisation fixes and an evaluation on synthetic sets (Dec 1, PRs #2 and #4).
- Wording and phone fixes from QA (Dec 1, PRs #6, #7 and #8).
- Merged on Dec 2, after the Nov 30 presentation and before final submission (so not in the app we
  presented): the clock-dependent test fix (PR #10), the Playground XIRR "can't compute" fix and the
  corrected Proof "How AI built this" and Upload wording (PR #11), a stricter amount parser with a
  differential check and a clear error when every row is unreadable (PR #12), and loading of Bank of
  America and headerless Wells Fargo exports (PR #13). This docs pass is the last PR.

**What the humans decided.** Ashton and the group made the scope and ship calls: the class topics, what
to add (the exact-dollar option, category edits, the Playground, the Want untick), what to remove (the
Risk & CAPM and Timing pages), which audit findings to fix and which to document as limitations, and
what ships. The AI wrote code, tests and drafts; it did not decide what the project should be.

`[ASHTON: rewrite in your words: the group's roles (you, Taylor, Jonathan) and who did what]`

**What the audits caught** (fixed before shipping):
- The Roth contribution cap ignored the age-50 catch-up.
- A loss on the shadow portfolio displayed as a green gain.
- Dollar signs in text rendered as math formulas.
- The chart palette had fewer colors than spending categories, so two categories shared a color.
- The Excel workbook showed `#NAME?` until a function-prefix bug was fixed.
- Several Proof checks compared an engine with itself, which is circular; they were replaced with
  independent recomputes.
- Found after the Nov 30 presentation and fixed in December, before final submission (not in the
  presented app): a blank Description cell crashed the load, rows with an unreadable date or amount were
  dropped silently, and amounts like `-12,50` read as 1250. All three are fixed, and skipped rows are
  now listed.

**Where AI is weak here, stated plainly.**
- The audits were done by other AI sessions, not by an outside human reviewer.
- The categoriser's accuracy is low on data it was not built from. On a synthetic labelled set
  (DoDataThings v2, MIT license) it scored between 0.33 and 0.55 held-out (HANDOFF Dec 1 logs "0.330 to
  0.552"), and 0.23 to 0.35 on merchants it never saw while building the rules (logged "0.227 to 0.348").
  The sets are synthetic or invented, so this is **not** real-world accuracy, and real merchants will
  land in Other more often than the sample does. That is why Spending shows the share in Other and lets
  you change any row's category.
- The tests, audits and this write-up use the fictional sample and synthetic files, not real statements.

`[ASHTON: rewrite in your words: what you learned about working with AI agents on this project]`

## 5. What the output looks like (on the fictional sample file)
- **Spending:** $6,963.81 over 6 months ($1,160.63/month), from 260 purchases. Wants are 53%
  ($3,684.72, or $614.12/month). Top categories: Shopping $2,052.11, Groceries $1,626.89, Dining $763.66.
<!-- PRICES:START -->
- **Shadow portfolio (wants only), priced as of Dec 11, 2026 closes:** the $3,684.72 of wants in VOO
  would be worth $3,448.05 (-6.42%). The 60/40 VOO/BND mix would be worth $3,547.78.
  Over a short window, which fund wins is mostly luck, so the Roth uses long-run averages.
  The full table is in docs/PRICES-AS-OF.md.
  Each fund alone, same wants: VOO $3,448.05 (-6.42%); SCHD $3,817.45 (+3.60%); XLV $4,085.73 (+10.88%); QQQ $3,298.52 (-10.48%); GLD $3,199.52 (-13.17%).
<!-- PRICES:END -->
- **Roth:**
  - $200/month from 21 to 65 at 7% grows to $705,070.79 on $105,600 put in (Excel `FV(0.07/12, 528, -200)`).
  - Funded from the sample's spending: the wants total $3,684.72 becomes the starting balance, and
    $614.12/month of wants is the heavy tier, so it suggests 25%, rounded to $150/month. From 21 to
    65 at 7% that grows to $608,262.48.
  - What your wants could become at the same settings: 25% of the monthly wants ($153.53) grows to
    $620,707, 50% ($307.06) to $1,161,955, and all of it ($614.12) to $2,244,450.
  - With uncertain returns (the default $200 plan, 15% volatility, 5,000 runs), the median outcome is
    $517,725, the 5th percentile is $163,563, the average of the runs is $703,291, and 34% of paths reach
    $705,000.
- **Playground:** $1,000 once plus $100 a month for 5 years is $7,000 put in over 61 buys. What each
  fund turns it into depends on today's prices, so this write-up gives no fund figures for it.
  `[ASHTON: optional, add one Playground race result on submission day, with its date]`
- **Proof:** 8 of 8 checks pass on the sample.
- **Tests:** 822 passed, 0 failed (full run on 2026-12-03 on commit 23ab711, with the old-parser scratch worktree `.wt/old-ingest` present). Without that worktree, the differential tool's command-line test skips, giving 821 passed, 1 skipped. `[ASHTON: recheck the test count on the final commit]`

## 6. How we know it's valid
What each check does, and what it does not.
1. **Tests (822 passed, 0 failed on 2026-12-03).** Expected values come from outside the code where possible:
   Excel `FV`, hand formulas, brute-force loops. Roth $705,070.79 equals Excel's FV to the cent.
   `tests/test_sample_totals.py` pins the sample to the cent (260 purchases, $6,963.81 spent, $3,684.72
   wants, every category total, first and last date), and any change that moves those numbers also
   changes how real files load. Other tests cover ingest cases (strict amounts, dates, skipped rows),
   the categoriser rules, edits, and headless page runs. A differential test, `tools/diff_ingest.py`,
   compares the old and new amount parsers over invented bank-shaped files (13 cells the old parser
   read as numbers and the new one skips, such as `12.50 FEE`, `100 USDCR`, `0x10`, `12abc34` and
   `100 SCR`; 4 cells both read to different values, all
   old misreads). Its command-line test runs only where the old-parser worktree exists. Some page tests need the
   network for Yahoo prices. The clock-dependent test in `tests/test_prices.py` was fixed in PR #10.
2. **A live Proof page.** On the sample it runs 8 checks (7 on an upload, 5 if there is no wants
   spending; with no file at all it runs the 3 checks that need none and says the rest need a file or
   the sample). Each pairs an app number with a second computation:
   - the spending total vs. a raw re-read of the CSV (sample only);
   - the VOO shadow value vs. a plain loop;
   - the 60/40 VOO/BND value vs. a plain loop;
   - the default Roth balance vs. Excel's FV figure;
   - the default Roth balance vs. the annuity formula;
   - the redirected-wants Roth balance vs. the annuity formula;
   - the suggested plan (your spending as the start, plus the suggestion) vs. PV plus annuity;
   - the Monte Carlo mean vs. the closed form, within 3 standard errors. This one compares two of the
     app's own engines, and the page says so. It uses a fixed seed (0) so the check is deterministic and
     repeatable. Even with normal outcomes about 1 seed in 370 lands outside 3 standard errors, and the
     right skew of the outcomes makes that a little more common.

   Each check has a half-cent tolerance, except the Monte Carlo row (3 standard errors). What the page
   does **not** check live: XIRR, the BND and SCHD portfolios, and the Monte Carlo percentiles. The page
   says they were recomputed by hand in the final audit. We do not claim every number is verified.
3. **An Excel workbook with live formulas**: Summary (a banner that reads ALL 5 CHECKS PASS only if
   every Checks row passes), Inputs (named ranges), Roth (`FV` plus a 528-month schedule and a chart),
   Shadow (shares, value and running totals per purchase, with a chart), Checks and About. The app's
   values sit beside the formulas and each PASS is a formula, never typed. The earlier version was
   recalculated in desktop Excel on Nov 18 and Nov 19 with 0 error cells and every difference
   cell 0 (HANDOFF). The redesigned workbook was recalculated in desktop Excel on 2026-12-02 on commit fb71dea: 0 error cells on all six sheets, the Summary banner reads ALL 5 CHECKS PASS, and every difference cell is 0. `[ASHTON: redo the recalculation on the final commit before you say this is current]`
4. **Independent audits.** Separate read-only agent sessions audited each phase, ran final audits on
   Nov 18 and 19 (math, data leaks, design, deck), and an overnight audit on Dec 1 (68 of 68 hand checks pass, no
   wrong displayed numbers, only the sample CSV tracked in git). These are AI reviews. For the December
   PRs, the one written audit result in the merge history is the note on PR #9: "Audit PASS. Approved by
   Ashton". From PR #10 on, the lead's process is a strategist-agent audit before merge. We have no
   written audit record for PRs #1 to #8 beyond the Dec 1 overnight audit (which PR #1 cites).
   `[ASHTON: after the final audit of the finished app, write its result and date here]`
5. **Honest handling of bad input.** Cells the strict parser cannot read are skipped and listed, so a
   total never silently includes a guess. The skipped-rows panel gives the row number and the reason.
6. **A built-in sanity anchor on screen.** The Monte Carlo average lands next to the fixed-return
   formula, and the page shows both numbers.

## 7. Why it matters
`[ASHTON: rewrite in your words: why anyone should care, from your own view (a short paragraph)]`

Points you can use:
- **For a person:** it turns "spend less" into a number with a risk range attached, using their
  own data. The file is kept in the session's memory on the server and never saved.
- **For the class:** it applies index investing, holding-period and money-weighted returns,
  stock-bond diversification and TVM under uncertainty to real prices and real spending.
- **For an employer:** it shows tested, audited and documented financial software, with privacy
  by design and a documented process for using AI: separate building from auditing, keep an audit
  trail, and say what was and was not checked.

## Known limitations
- **No fees, taxes or bid-ask spreads.** It is a what-if tool, not advice.
- **Prices come from Yahoo Finance,** a free data source, and move daily, so every shadow value and
  fund return in this write-up has a "priced as of" date.
- **The purchase window is usually short,** so annualized figures (XIRR) are noisy; the page says so.
- **The $25 floor on the suggested monthly amount.** The suggestion is a share of your monthly wants
  rounded down to the $25 step, and never less than $25 (`core/suggest.py`). A person with $20 a month of
  wants is told $25, which is more than 50% of what they spend. It is a starting point you can edit.
- **Roth income limits are not checked,** and the page says so.
- **Roth with nothing loaded** shows results from example inputs, with a note saying so. The "My
  spending" option appears only once there is spending to fund from.
- **Amounts in odd formats are skipped,** and listed in the skipped-rows report, rather than guessed.
  That is deliberate, but a real file with an unusual format loses those rows from every total until
  you fix them in the file. If every row is unreadable, Upload stops with an error that names the first
  bad rows (for example "None of the 3 rows could be read: ..."). The accepted formats are tested on invented bank-shaped files, not on real statements.
- **Spending is gross purchases.** Refunds and other money in are dropped, not netted.
- **The categoriser is weak on unfamiliar merchants** (held-out accuracy 0.33 to 0.55 on synthetic data,
  see section 4). Check the Other share and fix categories by hand.
- **Narrow phones.** The Proof table and KPI tiles were adjusted for a 320px screen in PR #6, but this
  was checked only by structure tests and CSS, not on a real 320px device.
- **The phone Menu drawer stays open after you pick a page.** That is Streamlit's behaviour.
