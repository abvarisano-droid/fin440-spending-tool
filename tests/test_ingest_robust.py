"""Ingest robustness: float amounts, sane date range, escaped upload messages. Synthetic data only."""
import io

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from core import ingest

HEADER = "Date,Description,Amount\n"


def _open_upload():
    """The app opens on Home now; this test starts on Upload."""
    at = AppTest.from_file("../streamlit_app.py", default_timeout=60).run()
    return at.switch_page("app_pages/upload.py").run()


def _load(text):
    return ingest.read_csv(io.BytesIO(text.encode()))


def _run(text, negative=False):
    df = _load(text)
    m = ingest.detect_columns(df)
    return df, m, ingest.normalize(df, m, negative), ingest.skip_report(df, m, negative)


@pytest.mark.parametrize("strict", [True, False])
def test_whole_number_column_is_float64(strict):
    df = _load(HEADER + "01/05/2026,A,5\n01/06/2026,B,12\n")
    assert ingest.to_number(df["Amount"], strict=strict).dtype == "float64"


def test_out_of_range_dates_are_unreadable():
    future = (pd.Timestamp.today().normalize() + pd.DateOffset(years=2)).strftime("%Y-%m-%d")
    text = (HEADER + "2026-01-05,OK,4.50\n1985-01-02,OLD,5.00\n" + f"{future},FAR,6.00\n"
            "0026-03-04,TYPO,7.00\n")
    df, m, out, rep = _run(text)
    assert out["description"].tolist() == ["OK"]
    assert rep["unreadable date"]["count"] == 3
    assert len(out) + sum(v["count"] for v in rep.values()) == len(df.dropna(how="all"))
    assert {e["description"] for e in rep["unreadable date"]["examples"]} == {"OLD", "FAR", "TYPO"}


def test_date_six_months_ahead_still_loads():
    soon = (pd.Timestamp.today().normalize() + pd.DateOffset(months=6)).strftime("%Y-%m-%d")
    _, _, out, rep = _run(HEADER + f"{soon},SOON,4.50\n")
    assert len(out) == 1 and rep["unreadable date"]["count"] == 0


def test_cell_preview_cuts_long_exception_text():
    shown = ingest.cell_preview("boom " * 40)
    assert len(shown) <= 42 and shown.endswith("…")


def test_upload_name_is_escaped_in_success_line():
    at = _open_upload()
    csv = b"Date,Description,Amount\n01/05/2026,COFFEE,-4.50\n"
    at.file_uploader(key="csv_file").set_value(("[x](e.test).csv", csv, "text/csv")).run()
    at.button(key="load_btn").click().run()
    assert not at.exception
    assert any(r"\[x\]\(e.test\)" in s.value for s in at.success)
