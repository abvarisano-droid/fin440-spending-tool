"""PDF uploads are turned into CSV text in memory, then read like any CSV. Excel files are refused.

(The file name is kept from the earlier Excel-and-PDF job; it now covers PDF to CSV only.)
Every file is built in memory from fictional data (the sample statement); nothing is read from
or written to disk except the fictional sample CSV. PDFs are hand-written minimal PDF bytes.
"""

import csv
import hashlib
import io
import struct

import pandas as pd
import pytest

from core import ingest
from core.categorize import categorize
from core.state import SAMPLE_CSV

MB = 1024 * 1024
NO_TABLE = "This PDF has no readable text table. Download a CSV from your bank instead."
NO_EXCEL = "Excel files are not accepted. Save it as CSV or upload the PDF statement."


class Upload(io.BytesIO):
    """What st.file_uploader hands over: bytes with a .name."""

    def __init__(self, name: str, data: bytes):
        super().__init__(data)
        self.name = name


# ---------------------------------------------------------------- builders

def sample_rows() -> list[tuple[str, str, str]]:
    """(date, description, amount) of every fictional sample row."""
    with open(SAMPLE_CSV, newline="", encoding="utf-8") as fh:
        return [(r["Transaction Date"], r["Description"], r["Amount"]) for r in csv.DictReader(fh)]


SMALL = [
    ("05/01/2026", "STARBUCKS STORE 1123", "-4.86"),
    ("05/01/2026", "TRADER JOE'S #188", "-47.58"),
    ("05/02/2026", "NETFLIX.COM", "-15.49"),
    ("05/03/2026", "PAYROLL DEPOSIT", "1200.00"),
]
HEADER = ("Date", "Description", "Amount")


def csv_text(rows) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(HEADER)
    w.writerows(rows)
    return buf.getvalue()


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def pdf_bytes(pages: list[list[str]], grid: bool = False, encrypt_with: str | None = None) -> bytes:
    """A minimal text PDF: Helvetica, one Tj per line, one content stream per page. grid=True draws
    ruled cell borders around whitespace separated columns, so a table extractor can see them."""
    objs: dict[int, bytes] = {}
    n_pages = len(pages)
    page_ids = [4 + 2 * i for i in range(n_pages)]
    objs[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    kids = " ".join(f"{p} 0 R" for p in page_ids)
    objs[2] = f"<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>".encode()
    objs[3] = b"<< /Type /Font /Subtype /Font /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    streams: dict[int, bytes] = {}
    for i, lines in enumerate(pages):
        pid, cid = page_ids[i], page_ids[i] + 1
        ops = ["BT", "/F1 10 Tf"]
        draw = []
        for j, line in enumerate(lines):
            y = 760 - 14 * j
            if grid:
                cells = line.split("|")
                for k, cell in enumerate(cells):
                    x = 50 + 150 * k
                    ops.append(f"1 0 0 1 {x + 4} {y} Tm ({_esc(cell)}) Tj")
                    draw.append(f"{x} {y - 4} 150 14 re S")
            else:
                ops.append(f"1 0 0 1 50 {y} Tm ({_esc(line)}) Tj")
        ops.append("ET")
        streams[cid] = ("\n".join(ops + draw)).encode("latin-1")
        objs[pid] = (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                     f"/Resources << /Font << /F1 3 0 R >> >> /Contents {cid} 0 R >>").encode()
    extra = b""
    if encrypt_with is not None:
        key, u_entry, o_entry = _rc4_standard_handler(encrypt_with)
        for cid in streams:  # the content streams are encrypted like a real protected file
            streams[cid] = _rc4(hashlib.md5(key + struct.pack("<I", cid)[:3] + b"\x00\x00").digest()[:10],
                                streams[cid])
        enc_id = 4 + 2 * n_pages
        objs[enc_id] = (b"<< /Filter /Standard /V 1 /R 2 /Length 40 /P -4 /O <" + o_entry.hex().encode()
                        + b"> /U <" + u_entry.hex().encode() + b"> >>")
        extra = f" /Encrypt {enc_id} 0 R".encode() + b" /ID [<" + b"11" * 16 + b"> <" + b"11" * 16 + b">]"
    out = bytearray(b"%PDF-1.4\n")
    offsets: dict[int, int] = {}
    for num in sorted(objs):
        offsets[num] = len(out)
        out += f"{num} 0 obj\n".encode() + objs[num] + b"\nendobj\n"
    for cid, data in streams.items():
        offsets[cid] = len(out)
        out += f"{cid} 0 obj\n<< /Length {len(data)} >>\nstream\n".encode() + data + b"\nendstream\nendobj\n"
    size = max(offsets) + 1
    xref_at = len(out)
    out += f"xref\n0 {size}\n".encode()
    for num in range(size):
        if num in offsets:
            out += f"{offsets[num]:010d} 00000 n \n".encode()
        else:
            out += b"0000000000 65535 f \n"
    out += f"trailer\n<< /Size {size} /Root 1 0 R".encode() + extra + b" >>\n"
    out += f"startxref\n{xref_at}\n%%EOF\n".encode()
    return bytes(out)


_PAD = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")


def _rc4(key: bytes, data: bytes) -> bytes:
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) % 256
        s[i], s[j] = s[j], s[i]
    out, i, j = bytearray(), 0, 0
    for b in data:
        i = (i + 1) % 256
        j = (j + s[i]) % 256
        s[i], s[j] = s[j], s[i]
        out.append(b ^ s[(s[i] + s[j]) % 256])
    return bytes(out)


def _rc4_standard_handler(user_pw: str) -> tuple[bytes, bytes, bytes]:
    """Standard security handler, revision 2 (RC4 40-bit): (file key, /U, /O) for a user password."""
    pad = (user_pw.encode("latin-1") + _PAD)[:32]
    # owner entry (spec algorithm 3.3) with a non-empty owner password, so an empty password
    # authenticates as neither user nor owner
    owner = _rc4(hashlib.md5((b"owner-secret" + _PAD)[:32]).digest()[:5], pad)
    p = struct.pack("<i", -4)
    key = hashlib.md5(pad + owner + p + bytes.fromhex("11" * 16)).digest()[:5]
    return key, _rc4(key, _PAD), owner


def text_pdf(rows=SMALL, header=True, per_page=40, balance=False) -> bytes:
    lines = []
    if header:
        lines.append("Date Description Amount" + (" Balance" if balance else ""))
    for d, desc, amt in rows:
        lines.append(f"{d} {desc} {amt}" + (" 1,000.00" if balance else ""))
    return pdf_bytes([lines[i:i + per_page] for i in range(0, len(lines), per_page)])


# ---------------------------------------------------------------- PDF to CSV

def test_pdf_to_csv_equals_the_csv_of_the_same_rows():
    rows = sample_rows()
    text, n = ingest.pdf_to_csv(text_pdf(rows))
    assert text == csv_text(rows)
    assert n == len(rows) == 267


def _load(df: pd.DataFrame) -> pd.DataFrame:
    m = ingest.detect_columns(df)
    return categorize(ingest.normalize(df, m, ingest.guess_purchases_negative(df, m)))


def test_app_totals_and_wants_are_identical_for_the_pdf_and_its_csv():
    rows = sample_rows()
    csv_df = ingest.read_upload(Upload("s.csv", csv_text(rows).encode()))
    pdf_df = ingest.read_upload(Upload("s.pdf", text_pdf(rows)))
    a, b = _load(csv_df), _load(pdf_df)
    pd.testing.assert_frame_equal(a, b)
    assert len(a) == 260
    assert round(a["amount"].sum(), 2) == round(b["amount"].sum(), 2) == 6963.81
    wants = [round(f.loc[f["discretionary"], "amount"].sum(), 2) for f in (a, b)]
    assert wants[0] == wants[1]


def test_text_pdf_reads_date_description_amount():
    df = ingest.read_upload(Upload("s.pdf", text_pdf()))
    assert list(df.columns) == ["Date", "Description", "Amount"]
    assert df["Description"].tolist() == [r[1] for r in SMALL]
    assert df["Amount"].tolist() == [r[2] for r in SMALL]
    assert df.attrs["skipped_lines"] == 0


def test_pdf_balance_column_takes_the_first_amount():
    df = ingest.read_upload(Upload("b.pdf", text_pdf(balance=True)))
    assert df["Amount"].tolist() == [r[2] for r in SMALL]
    assert df["Description"].tolist() == [r[1] for r in SMALL]


def test_pdf_two_amounts_without_a_balance_header_are_skipped_not_guessed():
    lines = ["Date Description Amount", "05/01/2026 COFFEE -4.86", "05/02/2026 UNCLEAR 5.00 6.00",
             "Page 1 of 1", "05/03/2026 LUNCH -9.50"]
    df = ingest.read_upload(Upload("g.pdf", pdf_bytes([lines])))
    assert df["Description"].tolist() == ["COFFEE", "LUNCH"]


def test_pdf_ruled_table_is_read_from_its_cells():
    lines = ["Date|Description|Amount"] + [f"{d}|{desc}|{a}" for d, desc, a in SMALL]
    df = ingest.read_upload(Upload("t.pdf", pdf_bytes([lines], grid=True)))
    assert list(df.columns) == ["Date", "Description", "Amount"]
    assert df["Description"].tolist() == [r[1] for r in SMALL]


def test_multi_page_pdf_reads_every_page():
    rows = sample_rows()[:100]
    df = ingest.read_upload(Upload("p.pdf", text_pdf(rows, per_page=40)))
    assert len(df) == 100


def test_image_only_pdf_is_refused():
    with pytest.raises(ingest.UnreadableFileError) as e:
        ingest.read_upload(Upload("scan.pdf", pdf_bytes([[]])))
    assert str(e.value) == NO_TABLE


def test_pdf_with_text_but_no_transactions_is_refused():
    with pytest.raises(ingest.UnreadableFileError) as e:
        ingest.read_upload(Upload("n.pdf", pdf_bytes([["Welcome to your statement", "Nothing here"]])))
    assert str(e.value) == NO_TABLE


def test_password_protected_pdf_is_refused():
    raw = pdf_bytes([["Date Description Amount", "05/01/2026 COFFEE -4.86"]], encrypt_with="hunter2")
    with pytest.raises(ingest.UnreadableFileError) as e:
        ingest.read_upload(Upload("locked.pdf", raw))
    assert "password protected" in str(e.value)
    assert "Download a CSV from your bank instead." in str(e.value)


def test_more_than_50_pages_is_refused():
    pages = [[f"05/01/2026 COFFEE {i}.00"] for i in range(51)]
    with pytest.raises(ingest.UnreadableFileError, match="50 pages"):
        ingest.read_upload(Upload("long.pdf", pdf_bytes(pages)))


def test_exactly_50_pages_is_allowed():
    pages = [["Date Description Amount", "05/01/2026 COFFEE -4.86"]] + [[f"05/02/2026 LUNCH -{i}.00"] for i in range(1, 50)]
    assert len(ingest.read_upload(Upload("ok.pdf", pdf_bytes(pages)))) == 50


# ---------------------------------------------------------------- refusals

@pytest.mark.parametrize("name", ["big.csv", "big.pdf"])
def test_over_10_mb_is_refused(name):
    magic = {"big.csv": b"a,b\n", "big.pdf": b"%PDF-1.4\n"}[name]
    raw = magic + b" " * (10 * MB + 1 - len(magic))
    with pytest.raises(ingest.UnreadableFileError, match="10 MB"):
        ingest.read_upload(Upload(name, raw))


def test_exactly_10_mb_csv_is_not_refused_for_size():
    head = b"Date,Description,Amount\n05/01/2026,COFFEE,-4.86\n"
    raw = head + b"\n" * (10 * MB - len(head))
    assert len(ingest.read_upload(Upload("edge.csv", raw))) == 1


def test_malformed_pdf_is_refused():
    with pytest.raises(ingest.UnreadableFileError) as e:
        ingest.read_upload(Upload("bad.pdf", b"this is not a pdf at all"))
    assert str(e.value) == NO_TABLE


@pytest.mark.parametrize("name, raw", [
    ("book.xlsx", b"PK\x03\x04 anything"),
    ("old.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 50),
    ("archive.zip", b"PK\x03\x04 anything"),
])
def test_excel_and_zip_bytes_are_refused(name, raw):
    with pytest.raises(ValueError) as e:
        ingest.read_upload(Upload(name, raw))
    assert str(e.value) == NO_EXCEL


def test_the_error_is_a_value_error():
    assert issubclass(ingest.UnreadableFileError, ValueError)


def test_csv_through_read_upload_equals_read_csv():
    raw = SAMPLE_CSV.read_bytes()
    a = ingest.read_upload(Upload("sample.csv", raw))
    b = ingest.read_csv(io.BytesIO(raw))
    pd.testing.assert_frame_equal(a, b)
    assert a.attrs == b.attrs


# ---------------------------------------------------------------- the page

def _upload_page():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file("../streamlit_app.py", default_timeout=60).run()
    return at.switch_page("app_pages/upload.py").run()


def test_upload_page_accepts_only_csv_and_pdf():
    at = _upload_page()
    types = at.file_uploader(key="csv_file").proto.type
    assert sorted(t.lstrip(".") for t in types) == ["csv", "pdf"]


def test_pdf_upload_shows_the_note_and_the_csv_download():
    rows = sample_rows()[:12]
    at = _upload_page()
    at.file_uploader(key="csv_file").set_value(("s.pdf", text_pdf(rows), "application/pdf")).run()
    assert not at.exception
    assert any(m.value == "We turned your PDF into a CSV (12 rows). Check the preview." for m in at.info)
    assert at.session_state["pdf_csv_text"] == csv_text(rows)
    button = at.get("download_button")
    assert len(button) >= 1
    assert any(b.proto.label == "Download as CSV" for b in button)


def test_csv_upload_shows_no_pdf_note():
    at = _upload_page()
    at.file_uploader(key="csv_file").set_value(("s.csv", csv_text(SMALL).encode(), "text/csv")).run()
    assert not any("turned your PDF" in m.value for m in at.info)
    assert not any(b.proto.label == "Download as CSV" for b in at.get("download_button"))
