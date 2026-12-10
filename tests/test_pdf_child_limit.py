"""The PDF worker's address-space limit is sized from its own current virtual size, not a flat 1 GiB.
The worker is a plain subprocess (core/pdf_worker.py), never a multiprocessing child."""
from __future__ import annotations

import io
import json
import struct
import sys
from pathlib import Path

import pytest

from core import ingest, pdf_worker

STATUS = "Name:\tpython\nVmPeak:\t 2000000 kB\nVmSize:\t 1500000 kB\nVmRSS:\t 90000 kB\n"
GIB = 1024 ** 3
LEAK = "ACME COFFEE 12.34"
SAMPLE = Path(__file__).parent / "fixtures" / "sample_statement.pdf"


class FakeResource:
    RLIMIT_AS = 9

    def __init__(self, events=None):
        self.calls = []
        self.events = events if events is not None else []

    def setrlimit(self, which, limits):
        self.calls.append((which, limits))
        self.events.append("setrlimit")


def _framed(raw: bytes) -> io.BytesIO:
    return io.BytesIO(struct.pack(">Q", len(raw)) + raw)


def _run_worker_main(raw: bytes):
    out = io.BytesIO()
    pdf_worker.main(_framed(raw), out)
    return json.loads(out.getvalue())


def test_limit_is_vmsize_plus_headroom():
    assert ingest._limit_from_status(STATUS) == 1500000 * 1024 + GIB


def test_missing_vmsize_gives_no_limit():
    assert ingest._limit_from_status("Name:\tpython\nVmRSS:\t 90000 kB\n") is None
    assert ingest._limit_from_status("") is None


def test_apply_sets_rlimit_as_to_computed_limit(monkeypatch):
    fake = FakeResource()
    monkeypatch.setattr(ingest, "_read_proc_status", lambda: STATUS)
    ingest._apply_memory_limit(fake)
    limit = 1500000 * 1024 + GIB
    assert fake.calls == [(fake.RLIMIT_AS, (limit, limit))]


def test_apply_skips_when_size_unknown(monkeypatch):
    fake = FakeResource()
    monkeypatch.setattr(ingest, "_read_proc_status", lambda: "")
    ingest._apply_memory_limit(fake)
    assert fake.calls == []


def test_worker_applies_limit_after_imports_before_parsing(monkeypatch):
    events = []
    fake = FakeResource(events)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setitem(sys.modules, "resource", fake)
    monkeypatch.setattr(ingest, "_read_proc_status", lambda: STATUS)
    monkeypatch.setattr(ingest, "_import_pdf_libs", lambda: events.append("imports"))
    monkeypatch.setattr(ingest, "_pdf_rows_inner", lambda raw: events.append("parse") or [["a", "b"]])
    result = _run_worker_main(b"%PDF-1.4 tiny")
    limit = 1500000 * 1024 + GIB
    assert events == ["imports", "setrlimit", "parse"]
    assert fake.calls == [(fake.RLIMIT_AS, (limit, limit))]
    assert result == {"rows": [["a", "b"]]}


def test_worker_sets_no_limit_off_linux(monkeypatch):
    fake = FakeResource()
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "resource", fake)
    monkeypatch.setattr(ingest, "_pdf_rows_inner", lambda raw: [["a"]])
    assert _run_worker_main(b"x") == {"rows": [["a"]]}
    assert fake.calls == []


def test_worker_refuses_a_declared_size_past_the_upload_cap():
    out = io.BytesIO()
    pdf_worker.main(io.BytesIO(struct.pack(">Q", ingest.MAX_UPLOAD_BYTES + 1) + b"x"), out)
    assert json.loads(out.getvalue()) == {"error": "too_big"}


def test_worker_maps_an_unreadable_file_error_to_a_code(monkeypatch):
    def refuse(raw):
        raise ingest.UnreadableFileError(ingest._PDF_FILTER)

    monkeypatch.setattr(ingest, "_pdf_rows_inner", refuse)
    assert _run_worker_main(b"x") == {"error": "filter"}


def test_worker_never_logs_exception_text(monkeypatch, capsys):
    def boom(raw):
        raise ValueError(LEAK)

    monkeypatch.setattr(ingest, "_pdf_rows_inner", boom)
    result = _run_worker_main(b"x")
    err = capsys.readouterr().err
    assert result == {"error": "no_table"}
    assert LEAK not in err and "12.34" not in err
    lines = err.strip().splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("pdf worker error: ValueError at test_pdf_child_limit.py:")
    assert lines[0].rsplit(":", 1)[1].isdigit()


def test_open_failure_inside_parsing_logs_only_type_and_location(monkeypatch, capsys):
    import pdfplumber

    def boom(*_a, **_k):
        raise ValueError(LEAK)

    monkeypatch.setattr(pdfplumber, "open", boom)
    with pytest.raises(ingest.UnreadableFileError):
        ingest._pdf_rows_inner(b"x")
    err = capsys.readouterr().err
    assert LEAK not in err and "12.34" not in err
    assert err.strip().startswith("pdf worker error: ValueError at test_pdf_child_limit.py:")


def test_page_failure_inside_parsing_logs_only_type_and_location(monkeypatch, capsys):
    import pdfplumber

    class Pdf:
        doc = object()

        @property
        def pages(self):
            raise ValueError(LEAK)

        def close(self):
            pass

    monkeypatch.setattr(pdfplumber, "open", lambda *_a, **_k: Pdf())
    with pytest.raises(ingest.UnreadableFileError):
        ingest._pdf_rows_inner(b"x")
    err = capsys.readouterr().err
    assert LEAK not in err and "12.34" not in err
    assert err.strip().startswith("pdf worker error: ValueError at test_pdf_child_limit.py:")


def test_parent_logs_exit_code_and_only_safe_stderr_lines(tmp_path, capfd):
    script = tmp_path / "bad_worker.py"
    script.write_text(
        "import sys\n"
        f"sys.stderr.write({LEAK!r} + '\\n')\n"
        "sys.stderr.write('pdf worker error: ValueError at x.py:7\\n')\n"
        "sys.exit(3)\n")
    with pytest.raises(ingest.UnreadableFileError) as e:
        ingest._run_worker(b"x", 10.0, cmd=[sys.executable, "-I", str(script)])
    assert str(e.value) == ingest._NO_TABLE
    err = capfd.readouterr().err
    assert "3" in err and "pdf worker error: ValueError at x.py:7" in err
    assert LEAK not in err and "pdf child failed" not in err


def test_parent_rejects_output_past_the_cap(tmp_path):
    script = tmp_path / "chatty_worker.py"
    script.write_text(
        "import sys\n"
        "sys.stdout.write('x' * (6 * 1024 * 1024))\n")
    with pytest.raises(ingest.UnreadableFileError) as e:
        ingest._run_worker(b"x", 10.0, cmd=[sys.executable, "-I", str(script)])
    assert str(e.value) == ingest._NO_TABLE


def test_sample_pdf_parses_through_the_real_subprocess_without_multiprocessing(monkeypatch):
    monkeypatch.setitem(sys.modules, "multiprocessing", None)  # any import of it now fails
    rows = ingest._pdf_rows(SAMPLE.read_bytes())
    assert len(rows) > 1


def test_sample_pdf_still_parses():
    text, n = ingest.pdf_to_csv(SAMPLE.read_bytes())
    assert n > 0 and text


def test_worker_runs_isolated_from_a_foreign_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # the app's cwd is irrelevant; the worker finds core itself
    assert len(ingest._pdf_rows(SAMPLE.read_bytes())) > 1
