"""Rebuild tests/fixtures/sample_statement.pdf: a tiny fictional text PDF statement.

Dev tool only. The rows are the first N_ROWS of sample_data/sample_transactions.csv (fictional), written as
one text line each under a "Date Description Amount" header. No third-party library: the PDF is a minimal
hand-written one (Helvetica, a single page), so the output is the same bytes every run.

    python tools/make_sample_pdf.py
"""
import csv
import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SAMPLE_CSV = os.path.join(ROOT, "sample_data", "sample_transactions.csv")
OUT = os.path.join(ROOT, "tests", "fixtures", "sample_statement.pdf")
N_ROWS = 8


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def sample_rows() -> list[tuple[str, str, str]]:
    with open(SAMPLE_CSV, newline="", encoding="utf-8") as fh:
        rows = [(r["Transaction Date"], r["Description"], r["Amount"]) for r in csv.DictReader(fh)]
    return rows[:N_ROWS]


def build() -> bytes:
    lines = ["Date Description Amount"] + [f"{d} {desc} {amt}" for d, desc, amt in sample_rows()]
    ops = ["BT", "/F1 10 Tf"]
    for j, line in enumerate(lines):
        ops.append(f"1 0 0 1 50 {760 - 14 * j} Tm ({_esc(line)}) Tj")
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")
    objs = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [4 0 R] /Count 1 >>",
        3: b"<< /Type /Font /Subtype /Font /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        4: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
           b"/Resources << /Font << /F1 3 0 R >> >> /Contents 5 0 R >>",
        5: f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream",
    }
    # Binary-marker comment with a NUL byte so git treats the file as binary (diff and autocrlf).
    # A NUL inside a PDF comment is legal: parsers skip comments to end of line.
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\x00\n")
    offsets = {}
    for num in sorted(objs):
        offsets[num] = len(out)
        out += f"{num} 0 obj\n".encode() + objs[num] + b"\nendobj\n"
    xref_at = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for num in sorted(objs):
        out += f"{offsets[num]:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n".encode()
    return bytes(out)


if __name__ == "__main__":
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    data = build()
    with open(OUT, "wb") as fh:
        fh.write(data)
    print(f"wrote {OUT} ({len(data)} bytes)")
