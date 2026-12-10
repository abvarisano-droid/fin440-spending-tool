"""PDF parsing worker, run as `python -I <this file>` by core.ingest._run_worker.

Protocol: stdin carries an 8-byte big-endian length, then that many PDF bytes. stdout carries one JSON
object, {"rows": [...]} or {"error": "<code>"}. stderr carries at most one safe diagnostic line
("pdf worker error: <Type> at <file>:<line>"); exception text is never written, because it can hold
statement contents.

This is a plain script on purpose: under `streamlit run`, multiprocessing "spawn" re-ran the app file in
the child. It imports core.ingest (pandas, pdfplumber), never streamlit or the app.
"""
from __future__ import annotations

import json
import os
import struct
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _emit(out, payload: dict) -> None:
    out.write(json.dumps(payload).encode("utf-8"))
    out.flush()


def main(stdin=None, stdout=None) -> None:
    stdin = stdin if stdin is not None else sys.stdin.buffer
    stdout = stdout if stdout is not None else sys.stdout.buffer
    if _ROOT not in sys.path:  # -I drops the cwd and the script directory from sys.path
        sys.path.insert(0, _ROOT)
    from core import ingest  # imported first so the memory limit bounds only parsing growth
    try:
        if sys.platform.startswith("linux"):
            try:
                import resource
                ingest._import_pdf_libs()
                ingest._apply_memory_limit(resource)
            except (ImportError, ValueError, OSError):  # pragma: no cover
                pass
        header = stdin.read(8)
        if len(header) != 8:
            raise ValueError("short header")
        (size,) = struct.unpack(">Q", header)
        if size > ingest.MAX_UPLOAD_BYTES:
            _emit(stdout, {"error": "too_big"})
            return
        raw = stdin.read(size)
        if len(raw) != size:
            raise ValueError("short body")
        _emit(stdout, {"rows": ingest._pdf_rows_inner(raw)})
    except ingest.UnreadableFileError as exc:
        _emit(stdout, {"error": ingest._error_code(str(exc))})
    except BaseException as exc:
        ingest._log_worker_error(exc)
        _emit(stdout, {"error": "no_table"})


if __name__ == "__main__":
    main()
