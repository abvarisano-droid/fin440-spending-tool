import pandas as pd
import streamlit as st

from core import ingest, ui
from core.categorize import categorize
from core.state import (SAMPLE_CSV, clear_transactions, get_transactions, load_sample, manual_amount_links,
                        set_transactions, spending_only)

ui.page_header(
    "Upload your transactions",
    lede=(
        "Load a bank file if you have one, or try the Playground with practice money. You can upload a bank or card CSV, "
        "or text-based PDF statement, or press Use the sample statement below (fictional, no file needed). "
        "A CSV is a plain spreadsheet export from your bank's site, one row per transaction, and is the most reliable choice. "
        "Your file is kept in this session's memory on the server and is never saved. "
        "The app only downloads fund prices. Only fund tickers and a start date (your earliest purchase date) go to Yahoo Finance; no amounts or merchants are sent. Only purchases count as spending; refunds, "
        "deposits and other money coming in are left out, not subtracted."
    ),
)

with ui.section("upload_source", border=False):
    uploaded = st.file_uploader("Bank or card file (CSV or PDF)", type=["csv", "pdf"],
                                help="A CSV from your bank is the most reliable. A text-based PDF statement "
                                     "is turned into a CSV for you.",
                                key="csv_file")
    with st.container(horizontal=True, key="sample_actions"):
        use_sample = st.button("Use the sample statement", icon=":material/science:", key="use_sample",
                               type="primary" if uploaded is None else "secondary")
        # the fictional sample as a file: see the expected format, or practice the upload step
        st.download_button("Download the sample CSV", SAMPLE_CSV.read_bytes(), file_name="sample_transactions.csv",
                           mime="text/csv", icon=":material/download:", key="sample_csv_download")
    # empty state only: with a file chosen, the dead ends below show the same links instead
    if get_transactions() is None and uploaded is None and not use_sample:
        manual_amount_links()

if use_sample:
    load_sample()  # known format, so skip the mapper and load in one click

if uploaded is not None:
    try:
        raw = ingest.read_upload(uploaded)
    except ingest.UnreadableFileError as exc:
        st.error(str(exc))
        st.stop()
    except pd.errors.EmptyDataError:
        st.error("That file is empty. Download your transactions again from your bank or card site, "
                 "then upload that file.")
        st.stop()
    except Exception:
        st.error("That doesn't look like a CSV or PDF bank file. Download your transactions as a CSV "
                 "from your bank or card site, then upload that file.")
        st.stop()
    source = uploaded.name
else:
    raw = source = None

if raw is not None:
    if raw.empty:
        st.error("That file has no rows.")
        st.stop()

    pdf_csv = raw.attrs.get("pdf_csv")
    if pdf_csv is not None:
        n_pdf = raw.attrs.get("pdf_rows", len(raw))
        st.session_state["pdf_csv_text"] = pdf_csv  # in memory only, never written to disk
        st.info(f"We turned your PDF into a CSV ({n_pdf:,} row{'' if n_pdf == 1 else 's'}). Check the preview.")
        st.download_button("Download as CSV", pdf_csv, file_name=f"{uploaded.name.rsplit('.', 1)[0]}.csv",
                           mime="text/csv", icon=":material/download:", key="pdf_csv_download")

    skipped = raw.attrs.get("skipped_lines", 0)
    if skipped:
        st.caption(f"Skipped {skipped} line{'' if skipped == 1 else 's'} above the header.")

    detected = ingest.detect_columns(raw)
    cols = list(raw.columns)
    none_opt = ["(none)"]

    def pick(label, current, key, allow_none=False, help=None):
        options = (none_opt if allow_none else []) + cols
        index = options.index(current) if current in options else 0
        choice = st.selectbox(label, options, index=index, key=key, help=help)
        return None if choice == "(none)" else choice

    with ui.section("column_mapper", "Check the columns"):
        st.caption("Auto-detected. Fix any that look wrong.")
        c1, c2, c3 = st.columns(3)
        with c1:
            date_col = pick("Date", detected.date, "map_date")
            dayfirst = None  # None: normalize reads the order from the column
            try:
                convention = ingest.date_convention(raw[date_col])
            except ingest.DateFormatError:
                convention = None  # Load shows the error with example rows
            if convention == "assumed month-first":
                choice = st.radio(
                    "Dates like 03/04 mean",
                    ["Month first (Mar 4)", "Day first (3 Apr)"],
                    key="map_dayfirst",
                )
                dayfirst = choice == "Day first (3 Apr)"
            elif convention:
                st.caption(f"Dates read {convention.replace('-', ' ')} (found in the file).")
            desc_col = pick("Description", detected.description, "map_desc")
            category_col = pick(
                "Bank's category (optional)", detected.category, "map_category", allow_none=True,
                help="Used only for purchases our rules can't place.",
            )
        with c2:
            mode = st.radio(
                "Amounts are in",
                ["One amount column", "Separate debit and credit columns"],
                index=1 if detected.debit else 0,
                key="map_mode",
            )
            if mode == "One amount column":
                amount_col = pick("Amount", detected.amount, "map_amount")
                debit_col = credit_col = None
            else:
                amount_col = None
                debit_col = pick("Debit (money out)", detected.debit, "map_debit")
                credit_col = pick("Credit (money in)", detected.credit, "map_credit", allow_none=True)
        with c3:
            mapping = ingest.ColumnMap(date_col, desc_col, amount_col, debit_col, credit_col, category=category_col)
            if amount_col:
                guess = ingest.guess_purchases_negative(raw, mapping)
                sign = st.radio(
                    "Purchases show up as",
                    ["Negative numbers", "Positive numbers"],
                    index=0 if guess else 1,
                    key="map_sign",
                    help="Chase and most banks use negative for purchases. Amex and Discover use positive.",
                )
                purchases_negative = sign == "Negative numbers"
            else:
                purchases_negative = False

    st.dataframe(raw.head(5), hide_index=True, key="raw_preview")

    if st.button("Load transactions", type="primary", icon=":material/check:", key="load_btn"):
        try:
            tx = categorize(ingest.normalize(raw, mapping, purchases_negative, dayfirst))
        except (ingest.AmountFormatError, ingest.DateFormatError) as exc:
            st.error(str(exc))  # already says what to fix in the file
            st.stop()
        except Exception as exc:
            st.error(f"Couldn't read the file with these column choices: {ingest.cell_preview(str(exc))}. "
                     "Check the Date, Description and Amount columns above, then press Load again.")
            st.stop()
        if tx.empty:
            all_bad = ingest.all_unreadable_message(
                ingest.skip_report(raw, mapping, purchases_negative, dayfirst), len(raw))
            if all_bad:
                st.error(all_bad)
                manual_amount_links()
                st.stop()
            st.error("No purchases found with these settings. Try flipping 'Purchases show up as' above, "
                     "then press Load again.")
            manual_amount_links()
            st.stop()
        set_transactions(tx, source)
        st.success(f"Loaded {len(tx):,} transactions from {ingest.cell_preview(source)}.")
        report = ingest.skip_report(raw, mapping, purchases_negative, dayfirst)
        parts = [f"{v['count']:,} {why}" for why, v in report.items() if v["count"]]
        n_skipped = sum(v["count"] for v in report.values())
        if n_skipped:
            note = f"Skipped {n_skipped:,} row{'s' if n_skipped != 1 else ''}: {', '.join(parts)}."
            unreadable = report["unreadable date"]["count"] + report["unreadable amount"]["count"]
            (st.warning if unreadable else st.info)(note)
            with st.expander("See skipped rows", key="skipped_rows"):
                st.caption("Row numbers match a spreadsheet (the header is row 1). Up to 3 examples per reason. "
                           "Refund or credit: money coming in (refunds, deposits), not spending, so it's left out. "
                           "Zero amount: a $0 row (or one that rounds to $0.00), so there's nothing to count. "
                           "Unreadable date or amount: that cell couldn't be read, so check the row in your file.")
                for why, v in report.items():
                    for ex in v["examples"]:
                        st.text(f"Row {ex['row']} ({why}): date {ex['date'] or '(blank)'}, "
                                f"description {ex['description'] or '(blank)'}, amount {ex['amount'] or '(blank)'}")

tx = get_transactions()
if tx is not None:
    spend = spending_only(tx)
    with ui.section("loaded_summary", "Loaded"):
        ui.kpi_row("loaded_kpis", [
            dict(label="Purchases", value=f"{len(spend):,}",
                 help=f"{len(tx) - len(spend)} card payment, transfer or ignored row(s) not counted."
                 if len(tx) != len(spend) else None),
            dict(label="Total spent", value=f"${spend['amount'].sum():,.2f}",
                 help="Excludes card payments, transfers and ignored rows, same as Spending breakdown."),
            dict(label="Date range", value=f"{tx['date'].min():%b %Y} to {tx['date'].max():%b %Y}",
                 help=f"{tx['date'].min():%b %d, %Y} to {tx['date'].max():%b %d, %Y}"),
        ])
        st.caption(f"Source: {ingest.cell_preview(st.session_state.get('source_name', 'unknown'))}")
        with st.container(horizontal=True, key="loaded_actions"):
            st.page_link("app_pages/spending.py", label="See spending breakdown", icon=":material/arrow_forward:")
            if st.button("Clear data", icon=":material/delete:", key="clear_btn"):
                clear_transactions()
                st.rerun()

# the long tutorial video now lives on the How to use page
if tx is None and uploaded is None:
    st.page_link("app_pages/guide.py", label="New here? See how to use it", icon=":material/menu_book:")
