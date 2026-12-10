"""The committed fictional sample PDF (tests/fixtures/sample_statement.pdf), used by the landing video.

It is built only from the first rows of sample_data/sample_transactions.csv by tools/make_sample_pdf.py.
"""
import csv
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

from core import ingest
from core.state import SAMPLE_CSV

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import make_sample_pdf  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "sample_statement.pdf"


def _csv_rows():
    with open(SAMPLE_CSV, newline="", encoding="utf-8") as fh:
        rows = [(r["Transaction Date"], r["Description"], r["Amount"]) for r in csv.DictReader(fh)]
    return rows[:make_sample_pdf.N_ROWS]


def test_fixture_is_small_and_committed_not_ignored():
    assert FIXTURE.exists(), "run: python tools/make_sample_pdf.py"
    assert FIXTURE.stat().st_size < 10_000
    out = subprocess.run(["git", "check-ignore", "-q", str(FIXTURE)], cwd=ROOT)
    assert out.returncode == 1, "the fixture is gitignored"


def test_fixture_has_a_nul_byte_in_its_first_8000_bytes_so_git_sees_it_as_binary():
    head = FIXTURE.read_bytes()[:8000]
    assert b"\x00" in head, "no NUL byte in the first 8000 bytes: git would treat the PDF as text and apply CRLF"


def test_fixture_matches_what_the_generator_builds():
    assert FIXTURE.read_bytes() == make_sample_pdf.build()


def test_pdf_to_csv_on_the_fixture_matches_the_csv_of_the_same_rows():
    rows = _csv_rows()
    text, n = ingest.pdf_to_csv(FIXTURE.read_bytes())
    assert n == len(rows) == make_sample_pdf.N_ROWS
    got = list(csv.reader(text.splitlines()))
    assert got[0] == ["Date", "Description", "Amount"]
    assert [tuple(r) for r in got[1:]] == rows
    assert sum(Decimal(r[2]) for r in got[1:]) == sum(Decimal(a) for _, _, a in rows)
