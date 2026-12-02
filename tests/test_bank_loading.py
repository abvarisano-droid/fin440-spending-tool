"""Bank export shapes that read_csv must handle: a summary block above the real table (Bank of
America checking) and a file with no header row (Wells Fargo checking). All data is invented."""
import io

from streamlit.testing.v1 import AppTest

from core import ingest


def _open_upload():
    """The app opens on Home now; these tests start on Upload."""
    at = AppTest.from_file("../streamlit_app.py", default_timeout=60).run()
    return at.switch_page("app_pages/upload.py").run()


BOA = (
    "Description,,Summary Amt.\n"
    'Beginning balance as of 05/01/2026,,"1,000.00"\n'
    'Total credits,,"2,500.00"\n'
    'Total debits,,"-1,148.35"\n'
    'Ending balance as of 05/31/2026,,"2,351.65"\n'
    "\n"
    "Date,Description,Amount,Running Bal.\n"
    '05/01/2026,Beginning balance as of 05/01/2026,,"1,000.00"\n'
    '05/02/2026,"CORNER GROCER","-45.10","954.90"\n'
    '05/03/2026,"PAYROLL DEPOSIT","2,500.00","3,454.90"\n'
    '05/04/2026,"METRO TRANSIT","-2.75","3,452.15"\n'
    '05/05/2026,"ACME RENT, UNIT 4","-1,100.50","2,351.65"\n'
)
BOA_SPENDING = 45.10 + 2.75 + 1100.50  # 1148.35

WELLS = (
    '"05/02/2026","-45.10","*","","CORNER GROCER"\n'
    '"05/03/2026","-12.40","*","","BAKERY ONE"\n'
    '"05/04/2026","2500.00","*","","PAYROLL DEPOSIT"\n'
    '"05/05/2026","-7.25","*","","FUEL STOP"\n'
)
WELLS_SPENDING = 45.10 + 12.40 + 7.25  # 64.75


def _load(text):
    raw = ingest.read_csv(io.BytesIO(text.encode()))
    m = ingest.detect_columns(raw)
    neg = ingest.guess_purchases_negative(raw, m)
    return raw, m, neg


def test_boa_summary_block_is_skipped_and_the_real_header_found():
    raw, m, _ = _load(BOA)
    assert list(raw.columns) == ["Date", "Description", "Amount", "Running Bal."]
    assert len(raw) == 5
    assert (m.date, m.description, m.amount) == ("Date", "Description", "Amount")


def test_boa_loads_the_right_rows_and_spending_total():
    raw, m, neg = _load(BOA)
    tx = ingest.normalize(raw, m, neg)
    assert len(tx) == 3
    assert round(tx["amount"].sum(), 2) == round(BOA_SPENDING, 2)


def test_boa_beginning_balance_row_is_counted_as_skipped():
    raw, m, neg = _load(BOA)
    report = ingest.skip_report(raw, m, neg)
    assert report["unreadable amount"]["count"] == 1
    assert report["unreadable amount"]["examples"][0]["description"].startswith("Beginning balance")
    assert report["refund or credit"]["count"] == 1


def test_boa_skip_report_row_numbers_are_spreadsheet_rows():
    raw, m, neg = _load(BOA)
    example = ingest.skip_report(raw, m, neg)["unreadable amount"]["examples"][0]
    assert example["row"] == 8  # the header is on line 7, so the first data line is row 8


def test_headerless_wells_fargo_keeps_every_row():
    raw, m, neg = _load(WELLS)
    assert len(raw) == 4
    assert m.is_complete()
    tx = ingest.normalize(raw, m, neg)
    assert len(tx) == 3
    assert round(tx["amount"].sum(), 2) == round(WELLS_SPENDING, 2)
    assert sorted(tx["description"]) == ["BAKERY ONE", "CORNER GROCER", "FUEL STOP"]


def test_headerless_skip_report_row_numbers_are_spreadsheet_rows():
    raw, m, neg = _load(WELLS)
    example = ingest.skip_report(raw, m, neg)["refund or credit"]["examples"][0]
    assert example["row"] == 3  # no header, so the third line is row 3


def test_normal_file_with_a_header_is_unchanged():
    raw, m, neg = _load("Date,Description,Amount\n05/02/2026,CORNER GROCER,-45.10\n05/03/2026,BAKERY ONE,-12.40\n")
    assert list(raw.columns) == ["Date", "Description", "Amount"]
    assert len(raw) == 2
    assert list(raw.index) == [0, 1]
    assert round(ingest.normalize(raw, m, neg)["amount"].sum(), 2) == 57.50


def test_header_row_with_date_like_words_is_not_headerless():
    raw, m, _ = _load("Posted Date,Amount,Description\n05/02/2026,-45.10,CORNER GROCER\n")
    assert list(raw.columns) == ["Posted Date", "Amount", "Description"]
    assert len(raw) == 1


def test_first_line_that_is_not_a_header_with_no_header_later_is_left_alone():
    raw, _, _ = _load("Notes,Other\nhello,world\nfoo,bar\n")
    assert list(raw.columns) == ["Notes", "Other"]
    assert len(raw) == 2


def test_headerless_file_whose_first_row_says_debit_keeps_every_row():
    text = (
        '"05/02/2026","-45.10","*","","POS DEBIT CARD PURCHASE"\n'
        '"05/03/2026","-12.40","*","","BAKERY ONE"\n'
    )
    assert ingest._layout(text) == (0, True, 5)
    raw, _, _ = _load(text)
    assert len(raw) == 2
    assert list(raw.index) == [-1, 0]  # no header, so the first line is spreadsheet row 1


def test_cr_only_line_endings_load_like_lf():
    lf = "Date,Description,Amount\n05/02/2026,CORNER GROCER,-45.10\n05/03/2026,BAKERY ONE,-12.40\n"
    raw, _, _ = _load(lf.replace("\n", "\r"))
    expected, _, _ = _load(lf)
    assert list(raw.columns) == ["Date", "Description", "Amount"]
    assert raw.equals(expected)


def test_cr_only_boa_file_with_a_blank_line_in_the_summary_block_finds_the_header():
    raw, m, neg = _load(BOA.replace("\n", "\r"))
    assert list(raw.columns) == ["Date", "Description", "Amount", "Running Bal."]
    assert len(raw) == 5
    assert raw.attrs["skipped_lines"] == 6
    tx = ingest.normalize(raw, m, neg)
    assert round(tx["amount"].sum(), 2) == round(BOA_SPENDING, 2)


def test_crlf_and_lf_boa_files_give_identical_results():
    lf, _, _ = _load(BOA)
    crlf, _, _ = _load(BOA.replace("\n", "\r\n"))
    assert crlf.equals(lf)
    assert crlf.attrs["skipped_lines"] == lf.attrs["skipped_lines"] == 6


def test_text_that_makes_csv_raise_falls_back_to_no_skip():
    assert ingest._layout("Date,Description,Amount\n05/02/2026," + "x" * 200_000 + ",-1.00\n") == (0, False, 0)


def test_quoted_multiline_cell_in_the_summary_block_falls_back_to_no_skip():
    text = (
        "Description,,Summary Amt.\n"
        '"Note: first line\nsecond line",,"1.00"\n'
        "\n"
        "Date,Description,Amount\n"
        "05/02/2026,CORNER GROCER,-45.10\n"
    )
    assert ingest._layout(text) == (0, False, 0)


def test_header_with_a_digit_is_read_exactly_as_before():
    text = "Date,Description,Amount 2026\n05/02/2026,CORNER GROCER,-45.10\n"
    assert ingest._layout(text) == (0, False, 0)
    raw, _, _ = _load(text)
    assert list(raw.columns) == ["Date", "Description", "Amount 2026"]
    assert len(raw) == 1


def test_latin1_file_with_a_summary_block_loads():
    raw = ingest.read_csv(io.BytesIO(BOA.replace("CORNER GROCER", "CAF\xc9 ONE").encode("latin-1")))
    assert list(raw.columns) == ["Date", "Description", "Amount", "Running Bal."]
    assert "CAF\xc9 ONE" in list(raw["Description"])


def test_latin1_headerless_file_loads():
    raw = ingest.read_csv(io.BytesIO(WELLS.replace("CORNER GROCER", "CAF\xc9 ONE").encode("latin-1")))
    assert len(raw) == 4
    assert "CAF\xc9 ONE" in list(raw["Column 5"])


def test_read_csv_records_how_many_lines_were_skipped():
    assert ingest.read_csv(io.BytesIO(BOA.encode())).attrs["skipped_lines"] == 6
    assert ingest.read_csv(io.BytesIO(WELLS.encode())).attrs["skipped_lines"] == 0


def test_upload_says_how_many_lines_above_the_header_were_skipped():
    at = _open_upload()
    at.file_uploader(key="csv_file").set_value(("boa.csv", BOA.encode(), "text/csv")).run()
    assert not at.exception
    assert any(c.value == "Skipped 6 lines above the header." for c in at.caption)


def test_upload_shows_no_skipped_lines_caption_for_a_normal_file():
    normal = "Date,Description,Amount\n05/02/2026,CORNER GROCER,-45.10\n"
    at = _open_upload()
    at.file_uploader(key="csv_file").set_value(("n.csv", normal.encode(), "text/csv")).run()
    assert not at.exception
    assert not any("Skipped" in c.value for c in at.caption)


def test_upload_loads_a_boa_summary_block_file():
    at = _open_upload()
    at.file_uploader(key="csv_file").set_value(("boa.csv", BOA.encode(), "text/csv")).run()
    assert not at.exception
    assert not at.error
    at.button(key="load_btn").click().run()
    assert not at.exception
    assert any("Loaded 3 transactions" in s.value for s in at.success)


def test_upload_loads_a_headerless_wells_fargo_file():
    at = _open_upload()
    at.file_uploader(key="csv_file").set_value(("wf.csv", WELLS.encode(), "text/csv")).run()
    assert not at.exception
    at.button(key="load_btn").click().run()
    assert not at.exception
    assert any("Loaded 3 transactions" in s.value for s in at.success)
