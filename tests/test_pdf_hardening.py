"""PDF hardening: decompression bombs, hangs, ambiguous sign columns, balance lines, and messy amounts.
All data is fictional; PDFs are built in memory."""
from __future__ import annotations

import sys
import time
import zlib

import pytest

from core import ingest
from test_ingest_excel_pdf import Upload, pdf_bytes

BOMB_LIMIT_S = 5.0


PROTECTED = "This PDF is protected. Download a CSV from your bank instead."
QUICK_S = 10.0  # the child spawn alone costs 1 to 2 s


def _pdf_with_stream(data: bytes, filter_entry: str, obj5: bytes | None = None) -> bytes:
    """A one page PDF whose content stream is `data` stored under the given /Filter entry.
    obj5, when given, is added as object 5 (for an indirect /Filter 5 0 R)."""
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
    if obj5 is not None:
        offsets.append(len(out))
        out += b"5 0 obj\n" + obj5 + b"\nendobj\n"
    xref_at = len(out)
    size = len(offsets) + 1
    out += f"xref\n0 {size}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n".encode() + str(xref_at).encode() + b"\n%%EOF\n"
    return bytes(out)


def _refused_quickly(raw: bytes, match: str | None = None) -> None:
    start = time.monotonic()
    with pytest.raises(ingest.UnreadableFileError) as e:
        ingest.read_upload(Upload("x.pdf", raw))
    assert time.monotonic() - start < QUICK_S
    if match is not None:
        assert str(e.value) == match


def test_indirect_filter_flate_bomb_is_refused_quickly():
    raw = _pdf_with_stream(zlib.compress(b"0" * (200 * 1024 * 1024), 9), "5 0 R", obj5=b"/FlateDecode")
    _refused_quickly(raw)


def test_hex_escaped_filter_name_bomb_is_refused_quickly():
    raw = _pdf_with_stream(zlib.compress(b"0" * (200 * 1024 * 1024), 9), "/Fla#74eDecode")
    _refused_quickly(raw)


NO_COMPRESSION = "This PDF uses a compression we don't read. Download a CSV from your bank instead."
LZW_DATA = b"\x80\x0b\x60\x50\x22\x0c\x0c\x85\x01"


def test_lzw_direct_filter_is_refused_quickly():
    _refused_quickly(_pdf_with_stream(LZW_DATA, "/LZWDecode"), NO_COMPRESSION)


def test_lzw_indirect_filter_is_refused_quickly():
    _refused_quickly(_pdf_with_stream(LZW_DATA, "5 0 R", obj5=b"/LZWDecode"), NO_COMPRESSION)


def test_runlength_stream_is_refused_quickly():
    _refused_quickly(_pdf_with_stream(b"\x81A\x80", "/RunLengthDecode"), NO_COMPRESSION)


def test_ccitt_fax_with_huge_columns_is_refused_quickly():
    entry = "/CCITTFaxDecode /DecodeParms << /K -1 /Columns 2000000000 >>"
    _refused_quickly(_pdf_with_stream(b"\x00\x01\x02\x03", entry), NO_COMPRESSION)


@pytest.mark.parametrize("columns", [2_000_000, 1_000_000_000])
def test_png_predictor_with_huge_columns_is_refused_quickly(columns):
    # pdfminer allocates about 9 bytes per column for a PNG predictor, so 1e9 columns is GBs.
    # The 2 million case is just over the 1,000,000 row-size limit and allocates only about 18 MB
    # if the guard is missing, so it is the safe case to watch fail.
    entry = f"/FlateDecode /DecodeParms << /Predictor 12 /Columns {columns} >>"
    _refused_quickly(_pdf_with_stream(zlib.compress(b"\x00" * 64), entry), ingest._PDF_TOO_BIG)


def test_many_streams_under_the_cap_each_but_over_in_total_are_refused():
    chunk = zlib.compress(b"0" * (20 * 1024 * 1024), 9)
    shim = ingest._BoundedZlib()
    assert len(shim.decompress(chunk)) == 20 * 1024 * 1024
    assert len(shim.decompress(chunk)) == 20 * 1024 * 1024
    with pytest.raises(ingest.UnreadableFileError):
        shim.decompress(chunk)  # the third pushes the running total past 50 MiB


def test_one_output_past_the_cap_is_refused_by_the_shim():
    with pytest.raises(ingest.UnreadableFileError):
        ingest._BoundedZlib().decompress(zlib.compress(b"0" * (ingest.MAX_PDF_DECODED + 1024), 9))


def test_empty_password_encrypted_pdf_is_refused_as_protected():
    from test_ingest_excel_pdf import pdf_bytes as build
    raw = build([["Date Description Amount", "05/01/2026 COFFEE -4.86"]], encrypt_with="")
    _refused_quickly(raw, PROTECTED)


def test_hex_escaped_encrypt_name_is_refused_as_protected():
    from test_ingest_excel_pdf import pdf_bytes as build
    raw = build([["Date Description Amount", "05/01/2026 COFFEE -4.86"]], encrypt_with="")
    assert b"/Encrypt" in raw
    _refused_quickly(raw.replace(b"/Encrypt", b"/Encr#79pt"), PROTECTED)


def test_child_memory_cap_is_one_gib():
    assert ingest._CHILD_MEMORY == 1024 ** 3


def test_committed_sample_statement_still_parses():
    from pathlib import Path
    path = Path(__file__).parent / "fixtures" / "sample_statement.pdf"
    assert len(ingest.read_upload(Upload("sample_statement.pdf", path.read_bytes()))) > 0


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


def test_a_slow_worker_is_killed_at_the_timeout(tmp_path):
    script = tmp_path / "slow_worker.py"
    script.write_text("import time\ntime.sleep(600)\n")  # a worker that would sleep 10 minutes
    start = time.monotonic()
    with pytest.raises(ingest.UnreadableFileError) as e:
        ingest._run_worker(b"x", 1.0, cmd=[sys.executable, "-I", str(script)])
    assert str(e.value) == ingest._PDF_TOO_SLOW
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
