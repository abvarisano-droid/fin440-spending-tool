"""Headless smoke test of every page. The shadow page needs network for prices."""
from streamlit.testing.v1 import AppTest
from core import edits


def _open_upload():
    """The app opens on Home now; most of these tests start on Upload."""
    at = AppTest.from_file("../streamlit_app.py", default_timeout=60).run()
    return at.switch_page("app_pages/upload.py").run()


def _loaded():
    at = _open_upload()
    at.button(key="use_sample").click().run()
    assert not at.exception
    return at


def test_pages_render_with_sample():
    at = _loaded()
    assert "transactions" in at.session_state
    for page in ("app_pages/spending.py", "app_pages/roth.py", "app_pages/shadow.py", "app_pages/proof.py"):
        at.switch_page(page).run()
        assert not at.exception, (page, at.exception)
        assert not at.error, (page, [e.value for e in at.error])


def test_lab_pages_alternate_paths():
    at = _loaded()
    at.switch_page("app_pages/roth.py").run()
    at.radio(key="mc_method").set_value("bootstrap").run()
    assert not at.exception and not at.error
    labels = [m.label for m in at.metric]
    assert any(lbl.startswith("Median at") for lbl in labels)


def test_proof_page_all_checks_pass_on_sample():
    at = _loaded()
    at.switch_page("app_pages/proof.py").run()
    assert not at.exception and not at.error
    assert any("8 of 8 checks pass" in m.value for m in at.markdown)


def test_roth_funds_from_spending_on_sample():
    # sample wants: $3,684.72 over 6 months = $614.12/month -> heavy tier, 25% -> $153.53 -> $150
    at = _loaded()
    at.switch_page("app_pages/roth.py").run()
    assert not at.exception and not at.error
    assert at.radio(key="roth_mode").value == "My spending"
    assert at.radio(key="roth_invest_mode").value == "Percent of wants"   # percent is the default
    assert at.slider(key="roth_pct").value == 25
    assert at.number_input(key="roth_start_sp").value == 3684.72
    assert any("$150/month" in c.value and "614.12/month" in c.value for c in at.caption)
    assert any("614.12/month" in m.value for m in at.markdown)
    at.radio(key="roth_mode").set_value("Enter my own").run()
    assert not at.exception and not at.error
    # coming back (mode switch or another page) refills the start instead of resetting it to $0
    at.radio(key="roth_mode").set_value("My spending").run()
    assert at.number_input(key="roth_start_sp").value == 3684.72
    at.switch_page("app_pages/spending.py").run()
    at.switch_page("app_pages/roth.py").run()
    assert at.number_input(key="roth_start_sp").value == 3684.72
    assert at.metric[0].value == "$608,262"


def test_roth_percent_slider_drives_monthly():
    # 50% of $614.12 = $307.06 -> $300/month; 7,500 - 3,600 leaves $3,900, so the $3,684.72 start fits
    at = _loaded()
    at.switch_page("app_pages/roth.py").run()
    at.slider(key="roth_pct").set_value(50).run()
    assert not at.exception and not at.error
    assert any("$300/month" in c.value for c in at.caption)
    assert at.number_input(key="roth_start_sp").value == 3684.72
    # 100% = $614.12 -> $600 (rounded down, never more than the wants); 7,500 - 7,200 leaves $300 for a start
    at.slider(key="roth_pct").set_value(100).run()
    assert any("$600/month" in c.value for c in at.caption)
    assert at.number_input(key="roth_start_sp").value == 300


def test_roth_start_keeps_first_year_within_ira_limit():
    # every category on the sample: $6,963.81 spent, $1,160.64/month -> 25% = 290.16 -> $275
    # suggested (rounded down), so the start is trimmed to 7,500 - 12 x 275 = $4,200
    at = _loaded()
    at.switch_page("app_pages/roth.py").run()
    at.multiselect(key="roth_cats").set_value(list(at.multiselect(key="roth_cats").options)).run()
    assert any("$275/month" in c.value for c in at.caption)
    assert at.number_input(key="roth_start_sp").value == 4200
    assert not at.warning
    at.number_input(key="roth_start_sp").set_value(5000).run()
    assert at.warning


def test_exact_dollars_drive_roth_and_shadow():
    # "Exact $ per month" picked on the Roth page carries to the Shadow page with the same amount
    at = _loaded()
    at.switch_page("app_pages/roth.py").run()
    at.radio(key="roth_invest_mode").set_value("Exact $ per month").run()
    assert not at.exception and not at.error
    assert at.number_input(key="roth_invest_dollars").value == 150          # starts at the suggestion
    assert at.metric[0].value == "$608,262"                                  # same plan as 25%
    at.number_input(key="roth_invest_dollars").set_value(200).run()
    # $3,684.72 start (7,500 - 2,400 = 5,100 room, so no trim) + $200/month, 21 -> 65 at 7% APR
    assert at.number_input(key="roth_start_sp").value == 3684.72
    assert at.metric[0].value != "$608,262"
    at.switch_page("app_pages/shadow.py").run()
    assert not at.exception and not at.error
    assert at.radio(key="shadow_invest_mode").value == "Exact $ per month"
    assert at.number_input(key="shadow_invest_dollars").value == 200
    # sample spans May to October: six buys of $200
    assert at.metric[0].label == "You put in" and at.metric[0].value == "$1,200.00"


def test_shadow_percent_of_each_want():
    at = _loaded()
    at.switch_page("app_pages/shadow.py").run()
    assert at.radio(key="shadow_invest_mode").value == "Percent of wants"
    assert at.metric[0].label == "You spent" and at.metric[0].value == "$3,684.72"   # 100% default
    at.slider(key="shadow_pct").set_value(50).run()
    assert not at.exception and not at.error
    assert at.metric[0].label == "You put in" and at.metric[0].value == "$1,842.36"


def test_monte_carlo_target_follows_the_balance():
    # the target used to keep $608,000 from "My spending" after switching to "Enter my own"
    at = _loaded()
    at.switch_page("app_pages/roth.py").run()
    assert at.number_input(key="mc_target").value == 608_000
    at.radio(key="roth_mode").set_value("Enter my own").run()
    assert at.number_input(key="mc_target").value == 705_000


def test_roth_monte_carlo_mean_near_closed_form():
    # defaults: 21 -> 65, $200/mo, 7% APR, 15% vol, 5,000 runs; closed form $705,070.79
    at = _loaded()
    at.switch_page("app_pages/roth.py").run()
    at.radio(key="roth_mode").set_value("Enter my own").run()
    check = [c.value for c in at.caption if "average of" in c.value][0]
    assert "705,071" in check


def test_empty_state_points_to_upload():
    at = AppTest.from_file("../streamlit_app.py").run()
    at.switch_page("app_pages/spending.py").run()
    assert not at.exception
    assert at.info


def test_split_shopping_into_a_need_leaves_the_shadow():
    # sample Shopping = Amazon $1,425.82 + Target $626.29; Target -> "Home" (a need)
    at = _loaded()
    at.switch_page("app_pages/spending.py").run()
    assert at.selectbox(key="split_source").value == "Shopping"
    at.multiselect(key="split_merchants").set_value(["TARGET 00012"])
    at.text_input(key="split_name").set_value("Home")
    at.toggle(key="split_want").set_value(False)
    at.button(key="split_btn").click().run()
    assert not at.exception and not at.error
    assert any("into Home" in s.value for s in at.success)
    assert at.metric[2].value == "$3,058.43"                       # wants: 3,684.72 - 626.29
    at.switch_page("app_pages/shadow.py").run()
    assert "Home" not in at.multiselect(key="shadow_cats").options
    assert at.metric[0].value == "$3,058.43"


def test_split_into_a_want_and_rename():
    at = _loaded()
    at.switch_page("app_pages/spending.py").run()
    at.multiselect(key="split_merchants").set_value(["TARGET 00012"])
    at.text_input(key="split_name").set_value("Home")
    at.button(key="split_btn").click().run()                       # flag defaults to Shopping's: a want
    at.selectbox(key="rename_old").set_value("Shopping")
    at.text_input(key="rename_new").set_value("Online")
    at.button(key="rename_btn").click().run()
    assert not at.exception and not at.error
    at.switch_page("app_pages/shadow.py").run()
    opts = at.multiselect(key="shadow_cats").options
    assert "Home" in opts and "Online" in opts and "Shopping" not in opts
    assert at.metric[0].value == "$3,684.72"                       # same wants, new names


def test_split_rejects_an_existing_name():
    at = _loaded()
    at.switch_page("app_pages/spending.py").run()
    at.multiselect(key="split_merchants").set_value(["TARGET 00012"])
    at.text_input(key="split_name").set_value("dining")
    at.button(key="split_btn").click().run()
    assert any("already exists" in e.value for e in at.error)


def test_ignored_purchase_leaves_every_total():
    at = _loaded()
    tx = at.session_state["transactions"].copy()
    tx["ignored"] = False
    first_amazon = tx.index[tx["description"] == "AMAZON.COM*MK12"][0]
    tx.loc[first_amazon, "ignored"] = True
    amt = float(tx.loc[first_amazon, "amount"])
    at.session_state["transactions"] = tx
    at.switch_page("app_pages/spending.py").run()
    assert not at.exception and not at.error
    assert at.metric[0].value == f"${6963.81 - amt:,.2f}"
    assert any("1 ignored purchase" in c.value for c in at.caption)
    at.switch_page("app_pages/shadow.py").run()
    assert at.metric[0].value == f"${3684.72 - amt:,.2f}"


def test_proof_says_so_when_every_purchase_is_ignored():
    at = _loaded()
    at.session_state["transactions"] = at.session_state["transactions"].assign(ignored=True)
    at.switch_page("app_pages/proof.py").run()
    assert not at.exception and not at.error
    assert any("No purchases left to check" in w.value for w in at.warning)


def _all_text(at):
    return " ".join(m.value for m in list(at.markdown) + list(at.caption))


def test_upload_says_only_fund_prices_come_from_yahoo():
    at = _open_upload()
    text = _all_text(at)
    assert "only downloads fund prices" in text and "go to Yahoo Finance" in text
    assert "Treasury" not in text


def test_proof_process_describes_the_real_team_and_no_blanket_claim():
    at = _loaded()
    at.switch_page("app_pages/proof.py").run()
    text = _all_text(at)
    assert "Grok designed the first versions" in text
    assert "Claude Code covered the designer role" in text
    assert "agent team" in text
    assert "strategist" in text
    assert "What the audits caught" in text
    assert "What AI did not decide" in text
    assert "every number was verified" not in text
    assert "worked by hand" in text


def test_no_course_line_under_titles_and_links_on_proof():
    at = _loaded()
    for page in ("app_pages/spending.py", "app_pages/shadow.py", "app_pages/roth.py"):
        at.switch_page(page).run()
        assert not any("FIN 440 link" in c.value for c in at.caption), page
    at.switch_page("app_pages/proof.py").run()
    assert any("Ch 7" in m.value and "Shadow portfolio" in m.value for m in at.markdown)


def test_sample_csv_can_be_downloaded():
    at = _open_upload()
    assert not at.exception
    assert at.get("download_button")   # next to "Use the sample statement", before anything is loaded


def test_playground_works_without_a_file():
    # 5 years back from today: $1,000 once + $100 on each of the next 60 firsts = $7,000 (needs network)
    at = AppTest.from_file("../streamlit_app.py", default_timeout=90).run()
    at.switch_page("app_pages/playground.py").run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["You put in"] in ("$7,000", "$105,600")     # first KPI row (ETFs) is listed first
    assert {"In VOO", "In QQQ", "In BND"} <= set(metrics)
    assert any("wins" in s.value for s in at.success)
    # Roth tab: $200 a month from 21 to 65 is 44 x 12 x 200 = $105,600 put in, at every return
    assert "$105,600" in [m.value for m in at.metric if m.label == "You put in"]
    assert any(m.label == "Typical 7%" for m in at.metric)


def test_playground_guards():
    at = AppTest.from_file("../streamlit_app.py", default_timeout=90).run()
    at.switch_page("app_pages/playground.py").run()
    at.text_input(key="play_extra").input("bad tick!").run()
    assert any("doesn't look like a ticker" in w.value for w in at.warning)
    at.number_input(key="play_lump").set_value(0).run()
    at.number_input(key="play_monthly").set_value(0).run()
    assert any("lump sum, a monthly" in e.value for e in at.error)
    at.number_input(key="play_roth_age").set_value(70).run()
    assert any("Retire at must be after" in e.value for e in at.error)


def test_unticked_want_leaves_shadow_and_roth_but_stays_spending():
    at = _loaded()
    tx = edits.ensure_columns(at.session_state["transactions"])
    row = tx.index[tx["description"] == "AMAZON.COM*MK12"][0]
    amt = float(tx.loc[row, "amount"])
    wants = tx["discretionary"].copy()
    wants.loc[row] = False
    at.session_state["transactions"] = edits.set_wants(tx, wants, {})
    at.switch_page("app_pages/spending.py").run()
    assert not at.exception and not at.error
    assert at.metric[0].value == "$6,963.81"                          # still spending
    assert at.metric[2].value == f"${3684.72 - amt:,.2f}"             # but not a want
    assert any("1 purchase(s) unticked from wants" in c.value for c in at.caption)
    at.switch_page("app_pages/shadow.py").run()
    assert at.metric[0].value == f"${3684.72 - amt:,.2f}"
    at.switch_page("app_pages/roth.py").run()
    assert at.number_input(key="roth_start_sp").value == round(3684.72 - amt, 2)


def test_roth_keeps_extras_tucked_away():
    at = _loaded()
    at.switch_page("app_pages/roth.py").run()
    assert not at.exception and not at.error
    labels = [e.label for e in at.expander]
    assert "More settings (optional)" in labels and "Change the simulation (optional)" in labels
    # the tucked-away settings still work and still change the answer
    before = at.metric[0].value
    at.radio(key="roth_conv").set_value("effective").run()
    assert not at.exception and at.metric[0].value != before


def test_spending_offers_a_cancel_email_for_subscriptions():
    at = _loaded()
    at.switch_page("app_pages/spending.py").run()
    assert not at.exception
    pick = at.selectbox(key="cancel_pick")
    assert pick.options and pick.value == pick.options[0]
    assert any("Better Business Bureau" in c.value and pick.value in c.value for c in at.code)


def test_cancel_caption_escapes_markdown_in_the_merchant_name():
    # the merchant comes from the user's own CSV, so markdown in it must show as plain text
    at = _loaded()
    tx = at.session_state["transactions"].copy()
    sub = tx["category"].str.contains("subscription", case=False, na=False)
    name = tx.loc[sub, "description"].iloc[0]
    tx["description"] = tx["description"].replace(name, "*NETFLIX* [x](http://example.com)")
    at.session_state["transactions"] = tx
    at.switch_page("app_pages/spending.py").run()
    assert not at.exception
    caption = next(c.value for c in at.caption if c.value.startswith(":material/receipt_long: You paid"))
    assert "\\*NETFLIX\\*" in caption and "\\[x\\]\\(http\\://example.com\\)" in caption
    assert "[x](http" not in caption


def test_upload_warns_about_unreadable_rows():
    at = _open_upload()
    csv = b"Date,Description,Amount\n01/05/2026,COFFEE,-4.50\nnot a date,LUNCH,-12.00\n01/07/2026,GAS,abc\n01/08/2026,BOOKS,-20.00\n"
    at.file_uploader(key="csv_file").set_value(("bad.csv", csv, "text/csv")).run()
    at.button(key="load_btn").click().run()
    assert not at.exception
    assert any("Skipped 2 rows: 1 unreadable date, 1 unreadable amount." in w.value for w in at.warning)


def test_upload_reports_skipped_rows_by_reason():
    at = _open_upload()
    csv = (b"Date,Description,Amount\n01/05/2026,COFFEE,-4.50\n01/06/2026,REFUND,12.00\n"
           b"01/07/2026,TINY,-0.004\nnot a date,LUNCH,-12.00\n01/09/2026,BOOKS,-20.00\n")
    at.file_uploader(key="csv_file").set_value(("m.csv", csv, "text/csv")).run()
    at.button(key="load_btn").click().run()
    assert not at.exception
    assert any("Loaded 2 transactions" in s.value for s in at.success)
    msg = "Skipped 3 rows: 1 refund or credit, 1 zero amount, 1 unreadable date."
    assert any(msg in w.value for w in at.warning)  # an unreadable row is present, so a warning
    assert [e.label for e in at.expander if e.label == "See skipped rows"]


def test_upload_refund_only_skip_is_an_info_not_a_warning():
    at = _open_upload()
    csv = b"Date,Description,Amount\n01/05/2026,COFFEE,-4.50\n01/06/2026,REFUND,12.00\n"
    at.file_uploader(key="csv_file").set_value(("r.csv", csv, "text/csv")).run()
    at.button(key="load_btn").click().run()
    assert any("Skipped 1 row: 1 refund or credit." in i.value for i in at.info)
    assert not at.warning


def _upload_and_load(csv):
    at = _open_upload()
    at.file_uploader(key="csv_file").set_value(("d.csv", csv, "text/csv")).run()
    return at


def test_upload_reads_a_day_first_file_day_first():
    csv = b"Date,Description,Amount\n03/04/2026,COFFEE,-4.50\n13/04/2026,LUNCH,-12.00\n"
    at = _upload_and_load(csv)
    at.button(key="load_btn").click().run()
    assert not at.exception
    assert str(at.session_state["transactions"]["date"].min().date()) == "2026-04-03"


def test_upload_ambiguous_dates_offer_a_choice():
    csv = b"Date,Description,Amount\n03/04/2026,COFFEE,-4.50\n05/06/2026,LUNCH,-12.00\n"
    at = _upload_and_load(csv)
    assert at.radio(key="map_dayfirst").value == "Month first (Mar 4)"
    at.radio(key="map_dayfirst").set_value("Day first (3 Apr)").run()
    at.button(key="load_btn").click().run()
    assert str(at.session_state["transactions"]["date"].min().date()) == "2026-04-03"


def test_upload_mixed_date_orders_show_an_error():
    csv = b"Date,Description,Amount\n13/04/2026,A,-4.50\n04/13/2026,B,-12.00\n"
    at = _upload_and_load(csv)
    at.button(key="load_btn").click().run()
    assert any("mix day-first and month-first" in e.value for e in at.error)


def test_upload_all_unreadable_says_so_and_names_the_bad_rows():
    csv = (b"Date,Description,Amount\n01/05/2026,COFFEE,abc\n01/06/2026,LUNCH,0x10\n"
           b"not a date,GAS,-9.00\n01/08/2026,BOOKS,12.50 FEE\n01/09/2026,TAXI,[x](http://e.co)\n")
    at = _upload_and_load(csv)
    at.button(key="load_btn").click().run()
    assert not at.exception
    assert not any("No purchases found" in e.value for e in at.error)
    msgs = [e.value for e in at.error]
    assert len(msgs) == 1
    msg = msgs[0]
    assert "None of the 5 rows could be read" in msg
    assert "row 2: amount 'abc'" in msg and "row 3: amount '0x10'" in msg and "row 4: date 'not a date'" in msg
    assert "row 5" not in msg  # only the first few rows are named
    assert not at.success
    assert "transactions" not in at.session_state


def test_upload_all_unreadable_escapes_the_cell_text():
    csv = b"Date,Description,Amount\n01/05/2026,A,[x](http://e.co)\n"
    at = _upload_and_load(csv)
    at.button(key="load_btn").click().run()
    msg = at.error[0].value
    assert "\\[x\\]\\(http\\://e.co\\)" in msg and "[x](http" not in msg


def test_upload_all_credits_keeps_the_no_purchases_message():
    csv = b"Date,Description,Amount\n01/05/2026,REFUND,12.00\n01/06/2026,DEPOSIT,40.00\n"
    at = _upload_and_load(csv)
    at.radio(key="map_sign").set_value("Negative numbers").run()
    at.button(key="load_btn").click().run()
    assert [e.value for e in at.error] == [
        "No purchases found with these settings. Try flipping 'Purchases show up as' above, "
        "then press Load again."]


def test_upload_one_unreadable_among_credits_keeps_the_no_purchases_message():
    csv = b"Date,Description,Amount\n01/05/2026,REFUND,12.00\n01/06/2026,JUNK,abc\n"
    at = _upload_and_load(csv)
    at.radio(key="map_sign").set_value("Negative numbers").run()
    at.button(key="load_btn").click().run()
    assert [e.value for e in at.error][0].startswith("No purchases found")


def test_upload_non_csv_gets_a_plain_message():
    at = _open_upload()
    # pretty-printed JSON: pandas fails with "Expected 1 fields in line 3, saw 2"
    blob = b'{\n  "transactions": [\n    {"date": "2026-05-01", "amount": 4.5}\n  ]\n}\n'
    at.file_uploader(key="csv_file").set_value(("export.csv", blob, "text/csv")).run()
    assert not at.exception
    msgs = [e.value for e in at.error]
    assert msgs == ["That doesn't look like a CSV or PDF bank file. Download your transactions as a CSV "
                    "from your bank or card site, then upload that file."]


def test_upload_empty_file_says_so():
    at = _open_upload()
    at.file_uploader(key="csv_file").set_value(("empty.csv", b"", "text/csv")).run()
    assert not at.exception
    assert [e.value for e in at.error] == ["That file is empty. Download your transactions again from your bank "
                                           "or card site, then upload that file."]


def test_upload_uses_the_banks_category_only_for_unknown_merchants():
    csv = (b"Date,Description,Category,Amount\n"
           b"01/05/2026,ZQX HOLDINGS 4471,Food & Drink,-20.00\n"
           b"01/06/2026,STARBUCKS,Shopping,-5.25\n")
    at = _upload_and_load(csv)
    at.button(key="load_btn").click().run()
    assert not at.exception
    cats = dict(zip(at.session_state["transactions"]["description"],
                    at.session_state["transactions"]["category"]))
    assert cats["ZQX HOLDINGS 4471"] == "Dining"
    assert cats["STARBUCKS"] == "Coffee"


def test_sample_has_no_other_caption():
    at = _loaded()
    at.switch_page("app_pages/spending.py").run()
    assert not at.exception and not at.error
    assert not any("is in Other" in c.value for c in at.caption)


def test_other_share_caption_under_totals():
    # ZQX (no keyword, no bank label) lands in Other: $30.00 of $40.00 spent is 75%
    csv = (b"Date,Description,Amount\n"
           b"01/05/2026,ZQX HOLDINGS 4471,-30.00\n"
           b"01/06/2026,STARBUCKS,-10.00\n")
    at = _upload_and_load(csv)
    at.button(key="load_btn").click().run()
    assert not at.exception and not at.error
    assert at.session_state["transactions"].set_index("description").loc["ZQX HOLDINGS 4471", "category"] == "Other"
    at.switch_page("app_pages/spending.py").run()
    assert not at.exception and not at.error
    assert any("75% of spending (\\$30.00) is in Other" in c.value for c in at.caption)


NO_SPENDING_NOTE = "No spending loaded (no file, or nothing in it to count), so type your own amounts below"


def test_roth_says_example_inputs_when_nothing_is_loaded():
    at = _open_upload()
    at.switch_page("app_pages/roth.py").run()
    assert not at.exception and not at.error
    assert any(NO_SPENDING_NOTE in i.value for i in at.info)
    assert "roth_mode" not in [r.key for r in at.radio]
    assert {m.label: m.value for m in at.metric}["You put in"] == "$105,600"  # still works on defaults


def test_roth_says_example_inputs_when_only_transfers_are_loaded():
    at = _loaded()
    at.session_state["transactions"] = at.session_state["transactions"].assign(category="Transfers & Payments")
    at.switch_page("app_pages/roth.py").run()
    assert not at.exception and not at.error
    assert any(NO_SPENDING_NOTE in i.value for i in at.info)
    assert "roth_mode" not in [r.key for r in at.radio]


def test_roth_has_no_example_note_with_spending_loaded():
    at = _loaded()
    at.switch_page("app_pages/roth.py").run()
    assert not any(NO_SPENDING_NOTE in i.value for i in at.info)


def test_playground_xirr_cell_never_shows_zero_for_none(monkeypatch):
    # XIRR is None when it can't be computed; the table must say so, not show a 0.0% stand-in.
    import pandas as pd
    import core.prices as prices
    import core.shadow as shadow

    def fake_prices(ticker, start):
        return pd.Series(100.0 + pd.RangeIndex(0, 2000).to_numpy() * 0.01,
                         index=pd.bdate_range(start, periods=2000), dtype=float)

    monkeypatch.setattr(prices, "fetch_adjusted_close", fake_prices)
    monkeypatch.setattr(prices, "fetch_history", lambda ticker, years: fake_prices(ticker, pd.Timestamp.today() - pd.DateOffset(years=years)))
    monkeypatch.setattr(shadow, "xirr", lambda flows: None)
    at = AppTest.from_file("../streamlit_app.py", default_timeout=90).run()
    at.switch_page("app_pages/playground.py").run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    table = at.dataframe[0].value
    assert list(table["Per year (XIRR)"]) == ["can't compute"] * len(table)


# --- typed amounts without a bank file ------------------------------------------------------
MANUAL_LINE = "No bank file? Type an amount instead."
FUNDS_LINK = "Try an amount in funds"
ROTH_LINK = "Try an amount in a Roth IRA"


def _manual_links(at):
    return sorted(e.proto.label for e in at.get("page_link") if e.proto.label in (FUNDS_LINK, ROTH_LINK))


def _shows_manual_entry(at, expect=(FUNDS_LINK, ROTH_LINK)):
    return _manual_links(at) == sorted(expect) and MANUAL_LINE in _all_text(at)


def test_manual_amount_links_on_upload_with_no_data():
    at = _open_upload()
    assert not at.exception
    assert _shows_manual_entry(at)


def test_manual_amount_links_hidden_on_upload_once_data_is_loaded():
    at = _loaded()
    at.switch_page("app_pages/upload.py").run()
    assert not at.exception
    assert _manual_links(at) == [] and MANUAL_LINE not in _all_text(at)


def test_manual_amount_links_in_the_all_unreadable_dead_end():
    csv = b"Date,Description,Amount\n01/05/2026,COFFEE,abc\n01/06/2026,LUNCH,0x10\n"
    at = _upload_and_load(csv)
    at.button(key="load_btn").click().run()
    assert not at.exception and any("None of the 2 rows could be read" in e.value for e in at.error)
    assert _shows_manual_entry(at)


def test_manual_amount_links_in_the_no_purchases_dead_end():
    csv = b"Date,Description,Amount\n01/05/2026,REFUND,12.00\n01/06/2026,DEPOSIT,40.00\n"
    at = _upload_and_load(csv)
    at.radio(key="map_sign").set_value("Negative numbers").run()
    at.button(key="load_btn").click().run()
    assert not at.exception and any(e.value.startswith("No purchases found") for e in at.error)
    assert _shows_manual_entry(at)


def test_manual_amount_links_on_spending_and_shadow_with_no_data():
    at = _open_upload()
    for page in ("app_pages/spending.py", "app_pages/shadow.py"):
        at.switch_page(page).run()
        assert not at.exception, page
        assert any("No transactions loaded yet" in i.value for i in at.info), page
        assert _shows_manual_entry(at), page
        assert "Go to Upload" in [e.proto.label for e in at.get("page_link")], page


def test_manual_amount_links_on_roth_with_no_data_and_a_plain_note():
    at = _open_upload()
    at.switch_page("app_pages/roth.py").run()
    assert not at.exception and not at.error
    assert _shows_manual_entry(at, expect=(FUNDS_LINK,))  # Roth does not link to itself
    note = " ".join(i.value for i in at.info)
    assert "no file" in note and "type your own amounts" in note
    assert "starting balance" in note and "monthly amount" in note


def test_manual_amount_links_hidden_on_roth_with_data():
    at = _loaded()
    at.switch_page("app_pages/roth.py").run()
    assert _manual_links(at) == []


def test_roth_limit_caption_states_the_limit_and_its_source():
    for at in (_open_upload(), _loaded()):
        at.switch_page("app_pages/roth.py").run()
        assert not at.exception and not at.error
        text = _all_text(at).replace("\\$", "$")
        assert "$7,500" in text and "$8,600" in text and "IRS Notice 2025-67" in text
        assert "from age 50" in text


def test_playground_can_pick_the_60_40_mix_and_the_table_lists_it(monkeypatch):
    import pandas as pd
    import core.prices as prices

    def fake_prices(ticker, start):
        n = 2000
        slope = 0.05 if ticker == "VOO" else 0.01
        return pd.Series(100.0 + pd.RangeIndex(0, n).to_numpy() * slope,
                         index=pd.bdate_range(start, periods=n), dtype=float)

    monkeypatch.setattr(prices, "fetch_adjusted_close", fake_prices)
    monkeypatch.setattr(prices, "fetch_history",
                        lambda t, years: fake_prices(t, pd.Timestamp.today() - pd.DateOffset(years=years)))
    at = AppTest.from_file("../streamlit_app.py", default_timeout=90).run()
    at.switch_page("app_pages/playground.py").run()
    at.session_state["play_funds"] = ["VOO", "60/40"]  # AppTest has no typed pills element
    at.run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    table = at.dataframe[0].value
    assert "60/40 · VOO/BND" in list(table["Fund"])
    assert "In 60/40" in {m.label for m in at.metric}


# --- every page with no file and no sample: it works or says what to do ----------------------
NO_DATA_LINE = "No transactions loaded yet. Upload a CSV or press Use the sample statement on Upload."


def _no_data_app():
    return _open_upload()


def test_no_data_upload_page_offers_sample_and_typed_amounts():
    at = _no_data_app()
    assert not at.exception and not at.error
    assert at.button(key="use_sample")
    assert _shows_manual_entry(at)


def test_no_data_spending_and_shadow_say_exactly_what_to_do():
    at = _no_data_app()
    for page in ("app_pages/spending.py", "app_pages/shadow.py"):
        at.switch_page(page).run()
        assert not at.exception, page
        assert [i.value for i in at.info] == [NO_DATA_LINE], page
        assert _shows_manual_entry(at), page


def test_no_data_roth_works_on_example_inputs():
    at = _no_data_app()
    at.switch_page("app_pages/roth.py").run()
    assert not at.exception and not at.error
    assert {m.label: m.value for m in at.metric}["You put in"] == "$105,600"
    assert _shows_manual_entry(at, expect=(FUNDS_LINK,))


def test_no_data_playground_has_its_inputs_and_no_manual_links(monkeypatch):
    import pandas as pd
    import core.prices as prices

    def fake_prices(ticker, start):
        return pd.Series(100.0 + pd.RangeIndex(0, 2000).to_numpy() * 0.02,
                         index=pd.bdate_range(start, periods=2000), dtype=float)

    monkeypatch.setattr(prices, "fetch_adjusted_close", fake_prices)
    monkeypatch.setattr(prices, "fetch_history",
                        lambda t, years: fake_prices(t, pd.Timestamp.today() - pd.DateOffset(years=years)))
    at = _no_data_app()
    at.switch_page("app_pages/playground.py").run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    assert at.text_input(key="play_extra")
    assert "In VOO" in {m.label for m in at.metric}
    assert _manual_links(at) == []


PROOF_NEEDS_FILE = "need a file"


def test_no_data_proof_runs_the_checks_that_need_no_file():
    at = _no_data_app()
    at.switch_page("app_pages/proof.py").run()
    assert not at.exception and not at.error
    assert any("3 of 3 checks that need no file pass" in m.value for m in at.markdown)
    table = at.dataframe[0].value
    assert list(table["Result"]) == ["✓ Pass"] * 3
    assert list(table["Check"]) == [
        "Roth: app vs Excel FV(7%/12, 528, -200)",
        "Roth: app's month-by-month balance vs the annuity formula",
        "Monte Carlo average vs formula (allowed gap about $26,000)",
    ]
    info = " ".join(i.value for i in at.info)
    for name in ("spending", "shadow", "redirected", "Excel workbook"):
        assert name in info
    assert PROOF_NEEDS_FILE in info
    assert _shows_manual_entry(at)
    assert "Go to Upload to use the sample statement" in [e.proto.label for e in at.get("page_link")]
    assert not at.get("download_button")


def test_proof_explains_the_monte_carlo_row_under_the_table():
    at = _no_data_app()
    at.switch_page("app_pages/proof.py").run()
    assert not at.exception and not at.error
    assert ("The Monte Carlo row is a simulation, so it passes when its gap is within 3 standard "
            "errors (about \\$26,000, computed from the same run); every other row must match to "
            "the cent.") in [c.value for c in at.caption]


def test_no_data_proof_caption_is_built_from_roth_defaults(monkeypatch):
    from core import proof
    monkeypatch.setitem(proof.ROTH_DEFAULTS, "monthly", 250.0)
    monkeypatch.setitem(proof.ROTH_DEFAULTS, "current_age", 25)
    monkeypatch.setitem(proof.ROTH_DEFAULTS, "retirement_age", 60)
    monkeypatch.setitem(proof.ROTH_DEFAULTS, "rate", 0.05)
    at = _no_data_app()
    at.switch_page("app_pages/proof.py").run()
    assert not at.exception
    caption = " ".join(c.value for c in at.caption if "example Roth inputs" in c.value)
    assert "\\$250 a month, ages 25 to 60, 5%" in caption


def test_proof_with_the_sample_still_shows_eight_of_eight():
    at = _loaded()
    at.switch_page("app_pages/proof.py").run()
    assert not at.exception and not at.error
    assert any("8 of 8 checks pass" in m.value for m in at.markdown)
    assert not any("need no file" in m.value for m in at.markdown)
    assert at.get("download_button")


def _spy_on_build_workbook(monkeypatch):
    """Wrap proof.build_workbook: record the `app` dict the page passes and keep the real bytes."""
    import io
    from openpyxl import load_workbook
    from core import proof
    seen = {}
    real = proof.build_workbook

    def spy(spend, voo, app):
        raw = real(spend, voo, app)
        seen["app"], seen["wb"] = dict(app), load_workbook(io.BytesIO(raw))
        return raw

    monkeypatch.setattr(proof, "build_workbook", spy)
    return seen


def _named_value(wb, name):
    sheet, ref = wb.defined_names[name].attr_text.split("!")
    return wb[sheet.strip("'")][ref.replace("$", "")].value


def test_workbook_gets_the_page_live_check_values(monkeypatch):
    seen = _spy_on_build_workbook(monkeypatch)
    at = _loaded()
    at.switch_page("app_pages/proof.py").run()
    assert not at.exception and not at.error
    table = at.dataframe[0].value
    row = table[table["Check"].str.startswith("Roth: redirected")].iloc[0]
    live_redirect = float(row["App"].replace("$", "").replace(",", ""))
    wb = seen["wb"]
    assert abs(_named_value(wb, "App_Redirect") - live_redirect) < 0.005
    assert _named_value(wb, "App_Redirect") > 0 and _named_value(wb, "App_Redirect_Ran") == 1
    assert abs(seen["app"]["wants_total"] - 3684.72) < 0.005
    assert abs(_named_value(wb, "App_WantsTotal") - 3684.72) < 0.005


def test_workbook_marks_the_redirect_check_not_run_when_there_is_no_wants_spending(monkeypatch):
    seen = _spy_on_build_workbook(monkeypatch)
    at = _loaded()
    tx = edits.ensure_columns(at.session_state["transactions"])
    at.session_state["transactions"] = edits.set_wants(tx, tx["discretionary"] & False, {})
    at.switch_page("app_pages/proof.py").run()
    assert not at.exception, at.exception
    assert seen["app"]["redirect"] is None
    assert _named_value(seen["wb"], "App_Redirect_Ran") == 0


def test_workbook_from_an_upload_with_only_needs_marks_wants_total_shadow_and_redirect_not_run(monkeypatch):
    import pandas as pd
    seen = _spy_on_build_workbook(monkeypatch)
    at = _loaded()
    rows = [("2026-01-05", "FICTIONAL MARKET", 82.10, "Groceries"), ("2026-01-19", "FICTIONAL FUEL", 41.00, "Gas"),
            ("2026-02-03", "FICTIONAL MARKET", 77.45, "Groceries"), ("2026-02-21", "FICTIONAL FUEL", 38.60, "Gas")]
    tx = at.session_state["transactions"].iloc[:0].copy()
    tx = pd.concat([tx, pd.DataFrame(rows, columns=["date", "description", "amount", "category"])], ignore_index=True)
    tx["date"] = pd.to_datetime(tx["date"])
    tx["discretionary"], tx["ignored"], tx["not_want"] = False, False, False
    at.session_state["transactions"] = tx
    at.session_state["is_builtin_sample"] = False
    at.switch_page("app_pages/proof.py").run()
    assert not at.exception, at.exception
    assert seen["app"]["redirect"] is None and seen["app"]["wants_total"] == 0
    wb = seen["wb"]
    ran = {nm: _named_value(wb, nm) for nm in
           ("App_WantsTotal_Ran", "App_Shadow_Ran", "App_RothFV_Ran", "App_Redirect_Ran")}
    assert ran == {"App_WantsTotal_Ran": 0, "App_Shadow_Ran": 0, "App_RothFV_Ran": 1, "App_Redirect_Ran": 0}
    assert wb["Checks"]["I4"].value == wb["Checks"]["I5"].value == wb["Checks"]["I8"].value == "needs wants spending"


def test_the_sample_workbook_still_has_every_check_run(monkeypatch):
    seen = _spy_on_build_workbook(monkeypatch)
    at = _loaded()
    at.switch_page("app_pages/proof.py").run()
    assert not at.exception
    assert all(_named_value(seen["wb"], nm) == 1 for nm in
               ("App_WantsTotal_Ran", "App_Shadow_Ran", "App_RothFV_Ran", "App_Redirect_Ran"))


def _playground_with_fake_prices(monkeypatch):
    import pandas as pd
    import core.prices as prices

    def fake_prices(ticker, start):
        return pd.Series(100.0 + pd.RangeIndex(0, 2000).to_numpy() * 0.01,
                         index=pd.bdate_range(start, periods=2000), dtype=float)

    monkeypatch.setattr(prices, "fetch_adjusted_close", fake_prices)
    monkeypatch.setattr(prices, "fetch_history",
                        lambda t, years: fake_prices(t, pd.Timestamp.today() - pd.DateOffset(years=years)))
    at = AppTest.from_file("../streamlit_app.py", default_timeout=90).run()
    at.switch_page("app_pages/playground.py").run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    return at


def _fund_pills(at):
    return next(b for b in at.get("button_group") if b.proto.id and "Funds to race" in b.proto.label)


def test_playground_fifth_fund_is_not_kept_and_the_warning_shows(monkeypatch):
    at = _playground_with_fake_prices(monkeypatch)
    pills = _fund_pills(at)
    assert pills.value == ["VOO", "QQQ", "BND"]
    pills.select("SCHD").run()                      # the 4th fund is fine
    assert _fund_pills(at).value == ["VOO", "QQQ", "BND", "SCHD"]
    assert not any("Up to 4 funds" in w.value for w in at.warning)
    _fund_pills(at).select("GLD").run()             # the 5th must bounce back
    assert not at.exception, at.exception
    assert _fund_pills(at).value == ["VOO", "QQQ", "BND", "SCHD"]
    assert any("Up to 4 funds" in w.value and "Unpick one" in w.value for w in at.warning)
    at.run()                                        # the message is for that one rerun only
    assert not any("Up to 4 funds" in w.value for w in at.warning)


def test_playground_typed_ticker_counts_toward_the_four(monkeypatch):
    at = _playground_with_fake_prices(monkeypatch)
    at.text_input(key="play_extra").set_value("VTI").run()   # 3 funds + VTI = 4
    _fund_pills(at).select("GLD").run()                      # a 5th item in total
    assert _fund_pills(at).value == ["VOO", "QQQ", "BND"]
    assert any("Up to 4 funds" in w.value for w in at.warning)