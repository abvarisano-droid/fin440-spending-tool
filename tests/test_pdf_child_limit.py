"""The PDF child's address-space limit is sized from its own current virtual size, not a flat 1 GiB."""
from __future__ import annotations

import sys
from pathlib import Path

from core import ingest

STATUS = "Name:\tpython\nVmPeak:\t 2000000 kB\nVmSize:\t 1500000 kB\nVmRSS:\t 90000 kB\n"
GIB = 1024 ** 3


class FakeResource:
    RLIMIT_AS = 9

    def __init__(self, events=None):
        self.calls = []
        self.events = events if events is not None else []

    def setrlimit(self, which, limits):
        self.calls.append((which, limits))
        self.events.append("setrlimit")


class FakeConn:
    def __init__(self):
        self.sent = []

    def send(self, msg):
        self.sent.append(msg)

    def close(self):
        pass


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


def test_child_applies_limit_after_pdf_imports_before_target(monkeypatch):
    events = []
    fake = FakeResource(events)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setitem(sys.modules, "resource", fake)
    monkeypatch.setattr(ingest, "_read_proc_status", lambda: STATUS)
    monkeypatch.setattr(ingest, "_import_pdf_libs", lambda: events.append("imports"))
    conn = FakeConn()
    ingest._child_main(conn, lambda a: events.append("target") or a, "x")
    assert events == ["imports", "setrlimit", "target"]
    assert conn.sent == [("ok", "x")]


def test_child_exception_is_logged_and_mapped_to_no_table(monkeypatch, capsys):
    monkeypatch.setattr(sys, "platform", "win32")
    conn = FakeConn()

    def boom(arg):
        raise MemoryError("cannot allocate")

    ingest._child_main(conn, boom, "secret-row-data")
    err = capsys.readouterr().err
    assert "MemoryError" in err and "cannot allocate" in err
    assert "secret-row-data" not in err
    assert len(err.strip().splitlines()) == 1
    assert conn.sent == [("err", ingest._NO_TABLE)]


def test_sample_pdf_still_parses():
    raw = (Path(__file__).parent / "fixtures" / "sample_statement.pdf").read_bytes()
    text, n = ingest.pdf_to_csv(raw)
    assert n > 0 and text
