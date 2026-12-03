---
title: "Spend Shadow group prep"
type: project-doc
updated: 2026-12-02
---

# Group prep: explain every number

Group: Ashton (project lead), Taylor and Jonathan. The deck was built for the Nov 30 presentation.
Taylor and Jonathan should be able to answer every block below without the app open, since
questions can go to anyone. Load the sample (Home or Upload, then "Use the sample statement") and follow along.
Spending and Roth figures below come from the fictional sample and never change. Market figures
move daily; each one says when it was priced.

`[ASHTON: walk this sheet with Taylor and Jonathan, and fix any line that is not how you would say it]`

The app has **8 pages**, in three menus of the top navigation: Start (Home, How to use, Upload), Your money
(Spending breakdown, Shadow portfolio, Roth calculator) and Explore (Playground, Proof). (The Risk & CAPM
page and the Timing test were removed on Nov 19. Their engines and tests are still in the repo.)

## Home and How to use
- **Home is the first page.** It needs no file: type "Put in once" and "Plus each month", pick Funds or Roth,
  and see two numbers, what you put in and what it is worth (Funds: the last 5 years of real prices; Roth: age
  21 to 65 at an assumed 7%, within the $7,500 IRA limit). It uses the same engines as the Playground and the
  Roth page, so the numbers match theirs.
- **The typed amount follows you.** It pre-fills the Playground, the Roth page's "Enter my own" and, as
  "Exact $ per month", the Shadow and Roth pages. With a file loaded, the monthly box starts at the suggestion
  ("Suggested from your file") until you type your own, and a typed number is never overwritten.
- **How to use** has five steps, the bank files that work, a short FAQ and the tutorial video.
- *Q: Is my file saved?* No. It is kept in the session's memory on the server and never saved. Only fund
  tickers and dates go to Yahoo Finance, and fonts load from Google Fonts.

## Upload
- **Purchases 260** = the sample's rows that are spending. Card payments, transfers and anything marked
  Ignore are not counted.
- **Total spent $6,963.81** = the same total the Spending page shows.
- **Date range May 2026 to Oct 2026** = the first and last purchase dates (May 1 to Oct 31).
- **Skipped rows (an upload with problems):** "Skipped N rows: ..." counts rows the app did not load, by
  reason: a refund or credit (money in, so not spending), a zero amount, an unreadable date, or an
  unreadable amount. A panel lists up to 3 examples per reason, with the spreadsheet row number. Amounts
  that do not look like money (`1e5`, `12abc34`, `12.50 FEE`) are skipped and listed, not guessed. If
  every row is unreadable, Upload stops with an error ("None of the N rows could be read: ...") naming
  the first bad rows.
- **What an amount can look like:** `$1,234.56`, `(12.50)`, `$(12.50)`, `(12.50) USD`, `12.50 CR` or
  `12.50 Cr.` (a credit), `USD 12.50`, `US $12.50`, `CAD$ 5`, `1.234,56`, and Indian lakh grouping
  (`1,23,456.78`) in a dot-decimal column. A three-letter marker must be a real ISO 4217 code (SCR is
  left out on purpose; codes that are English words, such as ALL, TOP, PEN, MAD and COP, count as
  markers), or one of RM, zł, Kč, kr, Ft, Rs. A CR glued to letters (`100 USDCR`) is not a credit and
  is skipped.
- **Which bank files load:** most exports directly. Bank of America checking files with a summary block
  above the table load (the real header row is found, and Upload says "Skipped N lines above the
  header."), and a file with no header row (Wells Fargo style) keeps its first row. Old Mac line
  endings (a bare carriage return) read as normal line ends; a file where a quoted cell near the top of the file spans lines is
  read as before, without the header search. These are tested on invented files shaped like each bank's export, not on real
  statements.
- *Q: Why skip instead of guess?* A guessed amount could silently change a total. A skipped row is
  visible, so you can fix it in the file.
- *Q: How are categories chosen?* Keyword rules first. If none matches, the bank's own category column
  is used when the file has one. Otherwise the row is Other. *Be honest:* on synthetic test data the
  keyword rules scored only 0.33 to 0.55 on data they were not built from, so real statements will have
  some Other rows. That is not real-world accuracy, it is a synthetic set.
- *Q: What goes out of the browser?* Only a ticker and a start date, to Yahoo Finance, for fund prices.
  The app does not download a Treasury bill rate. The file is kept in the session's memory on the server
  and is never saved or written to disk. (Fonts load from Google Fonts in the viewer's browser.)

## Spending breakdown
- **Total $6,963.81** = every purchase in the file. Refunds and deposits are left out, not
  subtracted. Card payments and transfers don't count, since paying a card bill isn't new spending.
- **Per month $1,160.63** = total divided by 6 calendar months with spending.
- **Discretionary $3,684.72 (53%)** = Dining + Coffee + Entertainment + Shopping + Subscriptions
  + Travel. Groceries, gas, transport, health and housing count as needs. 53% is $3,684.72 / $6,963.81.
  Wants per month are $614.12 ($3,684.72 / 6).
- **Top categories:** Shopping $2,052.11, Groceries $1,626.89, Dining $763.66. The Totals table shows
  each category's share. A caption gives the share in Other when there is any.
- **Your categories:** split a category by moving merchants into a new one flagged want or need
  (Target out of Shopping into a need takes wants from $3,684.72 to $3,058.43, the $626.29 of Target
  purchases); rename one (onto an existing name merges them); ignore a purchase (it leaves every total on
  every page); untick Want on a purchase that was really a need (unticking the first STARBUCKS on May 1,
  $4.86, takes wants to $3,679.86 and leaves total spent at $6,963.81).
- **Cancel a subscription:** pick a subscription merchant and copy a cancellation email. It uses your last
  charge's amount and date. Nothing is sent from the app.
- *Q: Why not net refunds?* A bank CSV can't reliably tell a refund from income.

## Shadow portfolio
- **Wants only:** it shadows discretionary spending, $3,684.72 on the sample. *Q: Why not groceries?*
  You have to buy food; the question is what the money you chose to spend could have done.
- **How much goes in:** "Percent of wants" (default 100%, so "You spent" = $3,684.72) or "Exact $ per
  month" (that amount buys on the 1st of each calendar month the spending spans). $200 a month is 6 buys
  and $1,200.00 put in; 50% of every want is $1,842.36. The Roth page uses the same choice.
- Each purchase buys **fractional shares** at the close of the first trading day on or after it:
  shares = amount / price. **"In VOO it'd be worth"** = shares x latest price, summed.
- **Gain and return** = worth now minus put in, and that over put in.
- **Adjusted closes** fold dividends back into the price, so dividends count as reinvested.
- **Annualized (XIRR)** is the money-weighted annual return: the rate that makes the present value of all
  the buys equal today's value. It is noisy over a few months, because annualizing a short span
  magnifies it. It shows n/a for spans under a week.
- **Priced as of** = the date of the latest Yahoo price. During market hours it can be intraday.
- **Compare:** the same purchases in 100% VOO, 60/40 VOO/BND, 100% BND and 100% SCHD. The table shows put
  in, worth now, gain, return and XIRR. Diversification lowers the swing; it doesn't promise more return.
  Over a few months which fund wins is mostly luck.
- **Example, priced as of Dec 1, 2026 closes:** 100% VOO $3,612.36 (-1.96%); 60/40 $3,627.26.
  `[ASHTON: reprice on submission day, and say the new date]`
- *Verify:* the Proof page's plain loops, and the Shadow and Checks sheets of the workbook.
- *Q: Why no CAPM page?* Be ready to say it was built, checked and then cut for focus (this is a personal
  tool); the 60/40 vs 100% VOO compare still shows diversification (Ch 7).

## Roth calculator
- **FV = PMT x ((1+r)^n - 1)/r** with r = 7%/12 and n = 528 months at $200 gives $705,070.79. That is
  exactly Excel `FV(0.07/12,528,-200)`. Annuity due multiplies by (1+r).
- **KPIs:** Balance at 65 = $705,070.79; You put in = $105,600 ($200 x 528); Growth = $599,471, shown as
  "+568% on contributions" (growth / everything put in).
- **Why the return slider runs 6% to 10%:** a Roth earns whatever it holds. 7% is the usual long-run real
  (after-inflation) return for an S&P 500 fund, about 10% before inflation, and 6% is a conservative mix
  with bonds or a bad decade.
- **APR vs effective:** APR uses r/12. An effective annual rate uses (1+R)^(1/12) - 1, which is
  slightly lower per month. These are under "More settings (optional)".
- **Funded from your spending (the default with data):** the wants total $3,684.72 is the starting
  balance, and the monthly amount is a suggestion by tier: under $200/month of wants suggests 50%, $200
  to $500 suggests 35%, over $500 suggests 25%, rounded to the nearest $25, at least $25 and capped at
  $625. The sample's $614.12/month is the heavy tier: 25% = $153.53, so $150/month. 21 to 65 at 7% that is
  $608,262.48 on $82,884.72 put in (the $3,684.72 start plus $150 x 528; shown as +634% on contributions).
  *Q: Why a smaller share for heavier spenders?* To keep the ask realistic. It is a simple tiered rule,
  so the suggestion steps down right at a tier edge ($199.99/month suggests $100, $200 suggests $75); it
  is a starting point you can edit, not advice. The start is trimmed so start plus 12 payments stays within
  the $7,500 limit.
- **The $25 floor:** the suggestion never goes below $25, so a person with $20 a month of wants is told
  $25. Mention it if asked.
- **What your spending could become:** your plan, 25%, 50% and all of the $614.12 monthly wants, at the
  page's settings, with the same $3,684.72 start: 25% ($153.53) $620,707; 50% ($307.06) $1,161,955;
  all of it ($614.12) $2,244,450. $614.12 is under the $625/month cap, so the cap never binds. (The Proof
  page checks the all-in figure without the start: $2,164,990.38.)
- **IRA cap:** $7,500/yr ($625/month), plus $1,100 from age 50. When the cap binds, "Show the
  math" splits the payments into segments, each grown to retirement.
- **With uncertain returns (Monte Carlo, the default $200 plan):** 5,000 paths with random monthly returns
  that average 7%/yr at 15% volatility.
  - The average of the runs is $703,291, next to $705,071, which is the check.
  - The median ($517,725) is lower because of volatility drag: -50% then +50% leaves you at 75%.
  - The 5th percentile ($163,563) is the bad case.
  - 34% of paths reach $705,000, the default target (the fixed-return balance rounded to $1,000).
- *Q: Real vs nominal?* A real (after-inflation) return keeps the answers in today's dollars. The
  "Replay real fund months" view uses nominal fund months, so it is in future dollars.
- **With nothing loaded,** the page shows results from example inputs and says so, and tells you to type
  your own amounts (a one-time starting balance and a monthly amount, "Enter my own"). "My spending"
  appears only once there is spending to fund from. A caption states the 2026 IRA limit ($7,500, or
  $8,600 from age 50) and its source, IRS Notice 2025-67.

## Playground
- No file needed. **Race some ETFs:** practice money (a lump sum on the start date, 1 to 10 years back,
  plus an optional amount on the 1st of each month after it) goes through up to 4 funds with the same
  pricing rules as the Shadow page. **You put in $7,000** = $1,000 once plus $100 a month over 5 years
  (61 buys: 1 lump sum plus 60 months).
- **60/40:** a pick next to the funds, "60/40 · VOO/BND", priced by the Shadow page's portfolio engine
  on the same practice buys (60% VOO, 40% BND, same day, never rebalanced). It counts toward the 4.
- **No bank file?** Upload (empty, or after an upload that finds nothing), Spending, Shadow and Roth show
  "No bank file? Type an amount instead." with links to this page and to the Roth calculator.
- Each fund's **worth, gain, return and XIRR** are priced from Yahoo like the Shadow page, so they move
  daily. Say which day you looked, and don't quote one without its date. When XIRR cannot be computed
  the table says "can't compute" (for none, not a number or infinite), not 0.0%, and a tiny loss that
  rounds to zero shows 0.0%, never -0.0%.
  `[ASHTON: if you want to quote a race result, run it on submission day and write the date]`
- **Grow a Roth:** one monthly amount from a starting age to retirement at 5%, 7% and a fund's own
  10-year pace, on the Roth page's engine. At $200 a month from 21 to 65 you put in $105,600; 5% grows to
  $383,225.16 and 7% to $705,070.79. The fund-pace line is the fund's past 10 years repeated, not a promise,
  and it is not adjusted for inflation.

## Proof page
- **8 checks on the sample (7 on an upload, 5 if it has no wants spending).** Each pairs an app number
  with a second computation: the spending total vs a raw CSV re-read (sample only); the VOO value vs a
  plain loop; the 60/40 value vs a plain loop; the default Roth vs Excel's FV and vs the annuity formula;
  the redirected-wants Roth vs the annuity formula; the suggested plan vs PV plus annuity; and the Monte
  Carlo mean vs the closed form within 3 standard errors.
- With no file loaded, Proof still runs the 3 checks that need none (the default Roth vs Excel's FV and the
  annuity formula, and the Monte Carlo mean) and says the other checks and the workbook need a file or the sample.
- Each check reports pass or fail with both numbers. The money checks use a half-cent tolerance. The Monte
  Carlo tolerance is 3 standard errors, about $26,415 on the sample, and the gap is $1,780 (-$1,779.76).
- **The Monte Carlo row compares two of the app's own engines,** and the page says so. It uses a fixed
  seed (0) so the check is deterministic and repeatable. Even with normal outcomes about 1 seed in 370
  lands outside 3 standard errors, and the right skew of the outcomes makes that a little more common.
- *Q: Is every number live-checked?* No, and the page says so. XIRR, the BND and SCHD portfolios and the
  Monte Carlo percentiles are not in the live checks. They were recomputed by hand in the final audit.
- The Excel workbook uses live formulas, with a Summary sheet whose PASS banner is itself a formula
  over the Checks sheet. The redesigned workbook was recalculated in desktop Excel on 2026-12-02
  (commit fb71dea): 0 error cells on all six sheets, the banner reads ALL 5 CHECKS PASS, and every
  difference is 0. The earlier version was recalculated on Nov 18 and 19 (`[ASHTON: redo on the final commit]`).
- *Q: How do you know AI didn't hallucinate?* Say what we did, not that it can't:
  - Tests with expected values from outside the code (Excel FV, hand formulas, brute-force loops).
  - Proof checks run on every page load against a second computation.
  - Separate read-only agent sessions audited the work (the Dec 1 overnight audit is in HANDOFF; PR #9's
    merge note says "Audit PASS", and from PR #10 the lead's process is a strategist audit before
    merge). They are AI too, so it is not an outside human review.
  - Real Excel caught a bug the tests had missed (`#NAME?` on `STDEV.S`), and an audit caught circular
    checks (an engine compared with itself), which were replaced.

## How AI was used (be ready to tell this)
- **Nov 18 to 19:** Claude Code built the app logic and tests, Grok designed the first look, and read-only
  Claude sessions audited. Grok also audited some of Claude's phases.
- **Claude covered the designer role while Grok was out** (HANDOFF from Nov 18, "covering the designer
  role"), so most of the final look is Claude's design, in the style of Ashton's site.
- **December (after the Nov 30 presentation, before final submission):** an agent team (a lead, a project
  manager agent and worker agents, plus a read-only strategist used for plans and audits) did the QA
  fixes, the ingest robustness work, the categorisation work and the last fixes (strict parser
  follow-up, bank loading and the Playground XIRR fix, PRs #11 to #13, merged Dec 2 before final
  submission). None of this was in the app presented on Nov 30
  (`[ASHTON: confirm what was in the Nov 30 demo]`). Say it that way if asked.
- **People made every scope and ship decision:** what to build, what to cut (Risk & CAPM, Timing), which
  findings to fix and which to document.
- Rules, handoffs and audit results are all in the repo (`AGENTS.md`, `HANDOFF.md`, `PLAN.md`).
- **Say plainly what it can't do:** the categoriser is weak on unfamiliar merchants (0.33 to 0.55 held-out
  on a synthetic set, not real-world accuracy), and the audits were AI reviews.

## Known limitations (short list)
- **$25 floor** on the suggested monthly amount (rounded to the nearest $25, at least $25).
- **320px phones:** tight KPI tiles and the Proof table were adjusted (PR #6), but checked only by structure
  tests and CSS, not on a real 320px screen.
- **The phone Menu drawer stays open** after you pick a page (Streamlit behaviour).
- **The tutorial video predates the Playground.** It covers the other five pages.
- **Odd amount formats are skipped and listed,** not guessed. The accepted formats are tested on invented
  bank-shaped files, not real statements.
- **The categoriser** scored 0.33 to 0.55 held-out on synthetic data (not real-world accuracy).
- **Prices come from Yahoo Finance** and move daily; XIRR over a short window is noisy.
- **Roth with nothing loaded** shows example inputs, with a note.
- No fees or taxes, Roth income limits are not checked, and it is a what-if tool, not advice.

## Class check-ins (history, do not quote as current)
*These are what we said at the two check-ins and the check-in with Dr. Van Alfen, kept as history. The
numbers in them (7 pages, 92 tests, 150 tests) are out of date. Today's app: 8 pages (Home, How to use, Upload, Spending breakdown, Shadow portfolio, Roth calculator, Playground, Proof),
786 tests passed and 0 failed on 2026-12-03 [ASHTON: recheck the count on the final commit] (with the old-parser worktree present; without it, 785 passed and 1 skipped), 8 Proof checks. The Risk & CAPM page and the timing test were removed
on Nov 19. Quote today's numbers, not these.*

**Game plan check-in**
- *The idea:* turn a bank or card statement into an investments lab on your own spending.
- *How it relates to investments:* it covers returns, risk, CAPM, diversification, market
  efficiency and TVM (BKM Ch 2, 5, 6, 7, 9, 11, 12).
- *AI tools:*
  - Claude Code built the app.
  - Grok designed the look.
  - Each audited the other.
- *How we avoid slop:*
  - hand-checked tests (Excel FV, brute-force loops, numpy);
  - an independent audit every phase;
  - a live Proof page;
  - an Excel workbook built from formulas.
- *Challenges we expected:*
  - bank CSV formats vary, so the app auto-detects the columns;
  - a short purchase window makes the statistics noisy, so there's a 5-year view;
  - privacy.

**Progress check-in**
- *Built and working:* all 7 pages, live at the Streamlit URL, with 92 tests passing.
- *What changed:*
  - Plaid and email scraping became CSV upload: no credentials, any bank, data stays in the session.
  - The scope grew from a calculator into an investments lab.
- *What didn't work at first, and how we caught it:*
  - the Roth cap ignored the age-50 catch-up;
  - a loss displayed as a gain;
  - the SML sloped downward with no explanation;
  - Excel showed `#NAME?`;
  - one Proof check was circular.
- *What's left:* the presentation deck, and practice explaining each number.

**Check-in with Dr. Van Alfen (Ashton and Jonathan)**
- *His question:* Bloomberg or Yahoo Finance? **Yahoo Finance** (daily closes via `yfinance`;
  the only outbound request is a ticker and a start date). Bank and card CSV exports both load.
- *His suggestion:* let people type an exact dollar amount, simpler for the everyday person.
  **Done (Nov 20):** "How much goes in" on Shadow and Roth, one switch for both pages (see the Shadow
  section above).
- *Also added (Taylor's suggestions):* split or rename a category, each new one flagged want or
  need, and ignore any purchase (a gift for family) so it leaves every total. Plus a "Download the sample
  CSV" button.

## Chapter map (cite only covered chapters: 1, 2, 3, 5, 6, 7, 9, 11, 12)
Since the Nov 19 cut, the app itself shows Ch 1, 2, 5, 7 and 12. Ch 6, 9 and 11 were the Risk &
CAPM and Timing pages; mention them only as "built, then removed".
- **Ch 2:** T-bills (bank discount yield), stock and bond indexes, asset classes.
- **Ch 5:** holding-period return, compounding, APR vs EAR, real vs nominal, standard deviation,
  Sharpe ratio, arithmetic vs geometric averages (volatility drag), the normal distribution.
- **Ch 6:** the risk-free asset vs risky assets, capital allocation.
- **Ch 7:** efficient diversification, the stock-bond mix, systematic vs diversifiable risk.
- **Ch 9:** CAPM, beta, alpha, the security market line.
- **Ch 11:** the efficient market hypothesis (the timing test).
- **Ch 12:** behavioral finance (impulse spending, overconfidence in timing).
- **Not covered, so don't cite them:**
  - Ch 4: ETFs as investment companies. Say "asset classes, Ch 2" instead.
  - Ch 8: estimating beta by regression. Say "beta, Ch 9".
  - Ch 10.
