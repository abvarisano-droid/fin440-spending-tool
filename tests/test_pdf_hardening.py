"""PDF hardening: decompression bombs, hangs, ambiguous sign columns, balance lines, and messy amounts.
All data is fictional; PDFs are built in memory."""
from __future__ import annotations

import time
import zlib

import pytest

from core import ingest
from test_ingest_excel_pdf import Upload, pdf_bytes

BOMB_LIMIT_S = 5.0


def _pdf_with_stream(data: bytes, filter_entry: str) -> bytes:
    """A one page PDF whose content stream is `data` stored under the given /Filter entry."""
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    offsets.append(len(out))
    out += (f"4 0 obj\n<< /Length {len(data)} /Filter {filter_entry} >>\nstream\n").encode()
    out += data + b"\nendstream\nendobj\n"
    xref_at = len(out)
    out += b"xref\n0 5\n0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += b"trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n" + str(xref_at).encode() + b"\n%%EOF\n"
    return bytes(out)


def test_single_flate_bomb_is_refused_quickly():
    raw = _pdf_with_stream(zlib.compress(b"0" * (200 * 1024 * 1024), 9), "/FlateDecode")
    start = time.monotonic()
    with pytest.raises(ingest.UnreadableFileError):
        ingest.read_upload(Upload("bomb.pdf", raw))
    assert time.monotonic() - start < BOMB_LIMIT_S


def test_nested_flate_bomb_is_refused_quickly():
    inner = zlib.compress(b"0" * (200 * 1024 * 1024), 9)
    raw = _pdf_with_stream(zlib.compress(inner, 9), "[/FlateDecode /FlateDecode]")
    start = time.monotonic()
    with pytest.raises(ingest.UnreadableFileError):
        ingest.read_upload(Upload("nested.pdf", raw))
    assert time.monotonic() - start < BOMB_LIMIT_S


def test_a_slow_child_is_killed_at_the_timeout():
    start = time.monotonic()
    with pytest.raises(ingest.UnreadableFileError):
        ingest._run_isolated(time.sleep, 600, 1.0)  # a child that would sleep 10 minutes
    assert time.monotonic() - start < 15


def test_the_pdf_timeout_is_about_twenty_seconds():
    assert 15 <= ingest.PDF_TIMEOUT_S <= 25


def test_a_normal_pdf_still_parses_in_the_child():
    df = ingest.read_upload(Upload("ok.pdf", pdf_bytes([["Date Description Amount", "05/01/2026 COFFEE -4.86"]])))
    assert df["Description"].tolist() == ["COFFEE"]


# ---- separate debit and credit columns: never guess the sign

@pytest.mark.parametrize("header", ["Date Description Withdrawal Deposit", "Date Description Debit Credit"])
def test_separate_debit_credit_columns_are_refused(header):
    lines = [header, "05/01/2026 PAYROLL ACME INC 2,500.00", "05/02/2026 COFFEE 4.86"]
    with pytest.raises(ingest.UnreadableFileError, match="(?i)debit|withdrawal"):
        ingest.read_upload(Upload("dc.pdf", pdf_bytes([lines])))


# ---- balance header: a one-amount line is not a transaction

def test_balance_header_skips_one_amount_lines():
    lines = ["Date Description Amount Balance",
             "05/01/2026 Beginning balance 1,000.00",
             "05/02/2026 COFFEE -4.86 995.14",
             "05/03/2026 LUNCH -9.50 985.64"]
    df = ingest.read_upload(Upload("bal.pdf", pdf_bytes([lines])))
    assert df["Description"].tolist() == ["COFFEE", "LUNCH"]


# ---- messy amounts and dates

def test_amount_formats_commas_parentheses_dollar_and_cr():
    lines = ["Date Description Amount",
             "05/01/2026 RENT -1,234.56",
             "05/02/2026 REFUND ($12.50)",
             "05/03/2026 SHOP $7.25",
             "05/04/2026 PAYMENT 100.00 CR"]
    df = ingest.read_upload(Upload("fmt.pdf", pdf_bytes([lines])))
    assert df["Amount"].tolist() == ["-1,234.56", "($12.50)", "$7.25", "100.00 CR"]


def test_ruled_table_header_repeated_on_each_page_is_one_header():
    page1 = ["Date|Description|Amount", "05/01/2026|COFFEE|-4.86", "05/02/2026|LUNCH|-9.50"]
    page2 = ["Date|Description|Amount", "05/03/2026|TAXI|-12.00", "05/04/2026|BOOKS|-30.25"]
    df = ingest.read_upload(Upload("t2.pdf", pdf_bytes([page1, page2], grid=True)))
    assert df["Description"].tolist() == ["COFFEE", "LUNCH", "TAXI", "BOOKS"]
    assert "Description" not in df["Description"].tolist()


def test_yearless_and_month_name_dates_are_skipped_not_guessed():
    lines = ["Date Description Amount",
             "05/01 COFFEE -4.86",
             "May 2, 2026 LUNCH -9.50",
             "2 May 2026 TAXI -12.00",
             "05/05/2026 BOOKS -30.25"]
    df = ingest.read_upload(Upload("d.pdf", pdf_bytes([lines])))
    assert df["Description"].tolist() == ["BOOKS"]
