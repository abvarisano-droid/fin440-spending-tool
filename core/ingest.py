"""Read any bank or card CSV and normalize it to one schema.

Output schema (one row per spending transaction):
    date (datetime64, day precision), description (str), amount (float, positive = money spent),
    category (str)

Nothing here touches disk except reading the file object it is given.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import struct
import subprocess
import sys
import unicodedata
import zlib
from dataclasses import dataclass

import pandas as pd

DATE_HINTS = ("transaction date", "trans date", "date", "posted", "post date", "posting date")
DESC_HINTS = ("description", "merchant", "payee", "name", "details", "memo", "narrative")
AMOUNT_HINTS = ("amount", "amt", "value", "transaction amount")
DEBIT_HINTS = ("debit", "withdrawal", "withdrawals", "money out", "spent")
CREDIT_HINTS = ("credit", "deposit", "deposits", "money in")
CATEGORY_HINTS = ("category", "type of spend", "spend category")


@dataclass
class ColumnMap:
    date: str | None = None
    description: str | None = None
    amount: str | None = None  # single signed column
    debit: str | None = None  # or a debit/credit pair
    credit: str | None = None
    category: str | None = None

    def is_complete(self) -> bool:
        has_money = self.amount is not None or self.debit is not None
        return self.date is not None and self.description is not None and has_money


_MD_SPECIALS = set("\\`*_[]()#+-!$<>|:~&")
_PREVIEW_LEN = 40


def clip(value, limit: int = _PREVIEW_LEN) -> str:
    """Cell text on one line, cut to `limit` characters with an ellipsis. Plain text."""
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[:limit] + "…"


def cell_preview(value) -> str:
    """Cell text that is safe to put in a markdown message (st.error, st.info): cut to about 40
    characters, with every markdown special backslash-escaped so it can't render as a link, bold
    text or math."""
    return "".join("\\" + ch if ch in _MD_SPECIALS else ch for ch in clip(value))


def _row(label) -> int:
    """Spreadsheet row of a data row: the header is row 1, so index label 0 is row 2."""
    return int(label) + 2


def read_csv(file) -> pd.DataFrame:
    """Read an uploaded file object or path. Tries UTF-8 first, then Latin-1.

    Every column is read as text, so the amount and date conventions are decided from what the
    file says, not from what pandas guessed. Blank lines are kept while reading so index labels
    match spreadsheet rows (row = label + 2); all-blank rows are then dropped.

    Only truly empty cells are missing. Text like "null", "NaN" or "N/A" stays text, so a
    merchant with that name is kept (pandas would otherwise turn it into NaN)."""
    raw = file.read() if hasattr(file, "read") else open(file, "rb").read()
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    # bare CR (old Mac line ends) becomes LF so the layout scan and pandas count the same lines;
    # CRLF is left alone. A bare CR inside a quoted cell becomes LF too (a line break either way).
    raw = re.sub(rb"\r(?!\n)", b"\n", raw)
    for enc in ("utf-8-sig", "latin-1"):
        try:
            skip, headerless, width = _layout(raw.decode(enc))
            opts = {"header": None, "names": [f"Column {i + 1}" for i in range(width)]} if headerless else {}
            df = pd.read_csv(io.BytesIO(raw), encoding=enc, skip_blank_lines=False, skiprows=skip,
                             keep_default_na=False, na_values=[""], dtype=str, **opts)
            break
        except UnicodeDecodeError:
            continue
    df.columns = [str(c).strip() for c in df.columns]
    # keep index labels matching spreadsheet rows (row = label + 2) when lines were skipped
    # above the header, or when there is no header (the first line is then row 1)
    df.index = df.index + (skip - 1 if headerless else skip)
    df = df.dropna(how="all")
    df.attrs["skipped_lines"] = skip  # lines above the header that were not read
    return df


_SCAN_LINES = 40  # how far down to look for a real header row under a summary block
_SLASH_DATE = re.compile(r"\d{1,4}[/.\-]\d{1,2}[/.\-]\d{1,4}$")
_HEADER_DATE = ("date", "posted")


def _is_header_row(cells: list[str]) -> bool:
    """A header names a date column and a money column (amount, debit, credit)."""
    low = [c.strip().lower() for c in cells if c.strip()]
    if len(low) < 3 or any(len(c) > 40 or any(ch.isdigit() for ch in c) for c in low):
        return False
    has = lambda hints: any(h in c for c in low for h in hints)
    return has(_HEADER_DATE) and has(AMOUNT_HINTS + DEBIT_HINTS + CREDIT_HINTS)


def _is_data_row(cells: list[str]) -> bool:
    """A transaction line: some cell is a numeric date (05/02/2026) and another is a number."""
    cells = [c.strip() for c in cells if c.strip()]
    has_date = any(_SLASH_DATE.match(c) or re.fullmatch(r"\d{4}\d{2}\d{2}", c) for c in cells)
    amount = [c for c in cells if not _SLASH_DATE.match(c) and re.fullmatch(r"[-+]?\$?[\d,]*\.\d{1,2}", c)]
    return has_date and bool(amount)


def _layout(text: str) -> tuple[int, bool, int]:
    """(lines to skip above the header, True if the file has no header row, column count).

    Conservative: lines are skipped only when the first line is not a header and a clear header
    row (a date column plus an amount, debit or credit column) appears within the next lines. A
    file is headerless only when its first line is itself a transaction (a numeric date and a
    decimal amount), which a header row never has. Everything else is read as before, including
    any text the csv module cannot scan and any file where a quoted cell spans lines."""
    try:
        reader = csv.reader(io.StringIO(text, newline=""))
        rows: list[tuple[int, list[str]]] = []
        start = 0
        for cells in reader:
            if reader.line_num - start > 1:  # a quoted cell spans lines: line counts are unsafe
                return 0, False, 0
            rows.append((start, cells))
            start = reader.line_num
            if len(rows) > _SCAN_LINES:
                break
        if not rows or _is_header_row(rows[0][1]):
            return 0, False, 0
        if _is_data_row(rows[0][1]):
            return 0, True, max(len(cells) for cells in csv.reader(io.StringIO(text, newline="")))
        for line, cells in rows[1:]:
            if _is_header_row(cells):
                return line, False, 0
    except csv.Error:
        pass
    return 0, False, 0


class UnreadableFileError(ValueError):
    """An upload that can't be read as a statement. str(error) is a message safe to show the user."""


MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 50
_PDF_ADVICE = "Download a CSV from your bank instead."
_NO_TABLE = f"This PDF has no readable text table. {_PDF_ADVICE}"
_NO_EXCEL = "Excel files are not accepted. Save it as CSV or upload the PDF statement."


def read_upload(file) -> pd.DataFrame:
    """Read an uploaded CSV or text-based PDF bank statement (file object or path).

    Returns what read_csv returns. A PDF is turned into CSV text in memory (pdf_to_csv) and passed to
    read_csv, so header scan, headerless files and row numbering behave the same as for a CSV; the
    CSV text and its row count are left in attrs["pdf_csv"] and attrs["pdf_rows"]. Nothing is
    written to disk; PDFs are never OCRed or sent anywhere. Excel files (and zips) are refused.
    Raises UnreadableFileError (with a user-facing message) for anything it can't read."""
    name = str(getattr(file, "name", file))
    if hasattr(file, "getvalue"):
        raw = file.getvalue()
    elif hasattr(file, "read"):
        raw = file.read()
    else:
        raw = open(file, "rb").read()
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise UnreadableFileError("That file is larger than 10 MB. Download a shorter date range, "
                                  "or a CSV from your bank, then upload again.")
    ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
    if ext in ("xlsx", "xls", "zip") or raw.startswith((b"PK\x03\x04", b"\xd0\xcf\x11\xe0")):
        raise UnreadableFileError(_NO_EXCEL)
    if raw.startswith(b"%PDF") or ext == "pdf":
        text, n_rows = pdf_to_csv(raw)
        df = read_csv(io.BytesIO(text.encode("utf-8")))
        df.attrs["pdf_csv"] = text
        df.attrs["pdf_rows"] = n_rows
        return df
    return read_csv(io.BytesIO(raw))


def pdf_to_csv(raw: bytes) -> tuple[str, int]:
    """A text-based PDF statement as CSV text, plus the number of data rows (header not counted).
    Raises UnreadableFileError for an unreadable, protected, image-only or over-50-page PDF."""
    rows = _pdf_rows(raw)
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    header = next((i for i, r in enumerate(rows) if _is_header_row(r)), None)
    n_rows = len(rows) - (header + 1 if header is not None else 0)
    return out.getvalue(), n_rows


def _has_table(rows: list[list[str]]) -> bool:
    """True if the rows hold a header row (within the scan window) or start with a transaction."""
    window = rows[:_SCAN_LINES + 1]
    return any(_is_header_row(r) for r in window) or (bool(rows) and _is_data_row(rows[0]))


def _clean_cell(value) -> str:
    """One PDF table cell as plain one-line text."""
    if value is None:
        return ""
    return str(value).replace("\r\n", " ").replace("\n", " ").replace("\r", " ")


_PDF_DATE = r"(?:\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|\d{4}-\d{2}-\d{2})"
_PDF_AMOUNT = r"[-+(]*\$?-?\d[\d,]*\.\d{2}\)?-?(?:\s?CR)?"
_PDF_LINE = re.compile(rf"^\s*({_PDF_DATE})\s+(.+?)\s+({_PDF_AMOUNT})(?:\s+({_PDF_AMOUNT}))?\s*$")


_PDF_SPLIT_SIGN = ("This PDF lists debits and credits in separate columns, so the sign of "
                   f"each amount can't be read safely. {_PDF_ADVICE}")


def _pdf_text_rows(lines: list[str]) -> list[list[str]]:
    """Date, Description, Amount rows from text lines: a leading date and one trailing amount. If a
    header line names a Balance column, a line ending in two amounts takes the first. Any other
    line is skipped, never guessed at."""
    if any(_is_split_sign_header(ln) for ln in lines):
        raise UnreadableFileError(_PDF_SPLIT_SIGN)
    balance = any(re.search(r"\bbalance\b", ln, re.I) and re.search(r"\bdate\b", ln, re.I) for ln in lines)
    rows = []
    for ln in lines:
        m = _PDF_LINE.match(ln)
        if not m:
            continue
        date, desc, amount, second = m.groups()
        if (second is None) == balance:  # a Balance header needs two amounts; otherwise one
            continue
        rows.append([date, desc.strip(), amount])
    return rows


def _is_split_sign_header(line: str) -> bool:
    """A header line naming separate debit and credit (or withdrawal and deposit) columns."""
    return (not _PDF_LINE.match(line) and bool(re.search(r"\bdate\b", line, re.I))
            and bool(re.search(r"\b(debits?|withdrawals?)\b", line, re.I))
            and bool(re.search(r"\b(credits?|deposits?)\b", line, re.I)))


PDF_TIMEOUT_S = 20.0
MAX_PDF_DECODED = 50 * 1024 * 1024
_PDF_TOO_BIG = f"That PDF expands to far more data than a statement should. {_PDF_ADVICE}"
_PDF_TOO_SLOW = f"That PDF took too long to read. {_PDF_ADVICE}"
_CHILD_MEMORY = 1024 ** 3
_PDF_PROTECTED = f"This PDF is protected. {_PDF_ADVICE}"
_PDF_FILTER = f"This PDF uses a compression we don't read. {_PDF_ADVICE}"


def _unescape_name(token: bytes) -> bytes:
    """A PDF name with its #hh escapes decoded, so /Fla#74eDecode reads as /FlateDecode."""
    return re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes([int(m.group(1), 16)]), token)


def _has_encrypt_entry(raw: bytes) -> bool:
    """True when the file has an /Encrypt name anywhere, including a hex-escaped spelling."""
    return any(_unescape_name(t) == b"Encrypt" for t in re.findall(rb"(?<=/)[^\s/<>\[\]()%{}]+", raw))


def _filter_names(dict_text: bytes) -> list[str]:
    m = re.search(rb"/(?:Filter|F)\s*(\[[^\]]*\]|/[^\s/<>\[\]()%{}]+)", dict_text)
    if not m:
        return []
    return [_unescape_name(n).decode("latin-1")
            for n in re.findall(rb"(?<=/)[^\s/<>\[\]()%{}]+", m.group(1))]


class _BoundedZlib:
    """Stand-in for the zlib module inside pdfminer.pdftypes (child process only). Every Flate path
    pdfminer has (decompress, and decompressobj used by decompress_corrupted) is capped: one output
    past MAX_PDF_DECODED, or a running total across all streams past it, raises UnreadableFileError."""

    error = zlib.error

    def __init__(self) -> None:
        self.total = 0
        self.tripped = False
        self.refused = False

    def _take(self, out: bytes) -> bytes:
        self.total += len(out)
        if len(out) > MAX_PDF_DECODED or self.total > MAX_PDF_DECODED:
            self.tripped = True
            raise UnreadableFileError(_PDF_TOO_BIG)
        return out

    def _budget(self) -> int:
        return max(MAX_PDF_DECODED - self.total, 0) + 1

    def decompress(self, data: bytes, *args, **kwargs) -> bytes:
        return self._take(zlib.decompressobj().decompress(data, self._budget()))

    def decompressobj(self, *args, **kwargs):
        shim = self
        real = zlib.decompressobj(*args, **kwargs)

        class _Obj:
            def decompress(self, data: bytes, max_length: int = 0) -> bytes:
                return shim._take(real.decompress(data, shim._budget()))

            def __getattr__(self, name):
                return getattr(real, name)

        return _Obj()

    def __getattr__(self, name):
        return getattr(zlib, name)


def _check_stream_sizes(raw: bytes) -> None:
    """Refuse a PDF whose streams decode past MAX_PDF_DECODED in total. Every filter chain is decoded
    in bounded steps (zlib max_length), so a decompression bomb is stopped before pdfminer sees it."""
    import base64
    import binascii
    total = 0
    pos = 0
    while True:
        at = raw.find(b"stream", pos)
        if at < 0:
            return
        pos = at + 6
        if raw[max(0, at - 3):at] == b"end":
            continue
        start = pos
        if raw[start:start + 2] == b"\r\n":
            start += 2
        elif raw[start:start + 1] in (b"\n", b"\r"):
            start += 1
        end = raw.find(b"endstream", start)
        if end < 0:
            end = len(raw)
        head = raw[max(0, at - 4096):at]
        obj = head.rfind(b"obj")
        names = _filter_names(head[obj + 3:] if obj >= 0 else head)
        data = raw[start:end]
        for name in names:
            budget = MAX_PDF_DECODED - total
            if name in ("FlateDecode", "Fl"):
                try:
                    data = zlib.decompressobj().decompress(data, budget + 1)
                except zlib.error:
                    break
            elif name in ("ASCIIHexDecode", "AHx"):
                try:
                    digits = re.sub(rb"[^0-9A-Fa-f]", b"", data.split(b">")[0])
                    data = binascii.unhexlify(digits[:len(digits) // 2 * 2])
                except (binascii.Error, ValueError):
                    break
            elif name in ("ASCII85Decode", "A85"):
                try:
                    data = base64.a85decode(data.strip().removesuffix(b"~>"))
                except ValueError:
                    break
            else:
                break  # not decoded here: the child refuses LZW, RunLength and CCITTFax; images pass through
            if len(data) > budget:
                raise UnreadableFileError(_PDF_TOO_BIG)
        else:
            total += len(data) if names else 0
            if total > MAX_PDF_DECODED:
                raise UnreadableFileError(_PDF_TOO_BIG)


def _read_proc_status() -> str:
    try:
        with open("/proc/self/status", encoding="ascii", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _limit_from_status(status_text: str, headroom: int = _CHILD_MEMORY) -> int | None:
    """The address-space limit for the child: its current VmSize plus headroom, or None when the
    size can't be read (then no limit is set rather than one that is too small)."""
    m = re.search(r"^VmSize:\s*(\d+)\s*kB", status_text, re.M)
    return int(m.group(1)) * 1024 + headroom if m else None


def _apply_memory_limit(resource_mod) -> None:
    limit = _limit_from_status(_read_proc_status())
    if limit is not None:
        resource_mod.setrlimit(resource_mod.RLIMIT_AS, (limit, limit))


def _import_pdf_libs() -> None:
    """Import the PDF libraries before the memory limit is set, so it bounds only parsing growth."""
    try:
        import pdfminer.pdftypes  # noqa: F401
        import pdfplumber  # noqa: F401
    except ImportError:  # pragma: no cover - the target reports it
        pass


_PDF_PAGES = (f"That PDF has more than {MAX_PDF_PAGES} pages. Download a shorter "
              "date range, or a CSV from your bank, then upload again.")
_ERROR_MESSAGES = {"no_table": _NO_TABLE, "too_big": _PDF_TOO_BIG, "filter": _PDF_FILTER,
                   "protected": _PDF_PROTECTED, "pages": _PDF_PAGES,
                   "split_sign": _PDF_SPLIT_SIGN}
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_WORKER_SCRIPT = os.path.join(_REPO_ROOT, "core", "pdf_worker.py")
_MAX_WORKER_OUTPUT = 4 * 1024 * 1024
_MAX_WORKER_STDERR = 16 * 1024
_SAFE_PREFIX = "pdf worker error:"


def _error_code(message: str) -> str:
    """The worker's code for one of our own refusal messages (anything else reads as no_table)."""
    for code, text in _ERROR_MESSAGES.items():
        if text == message:
            return code
    return "no_table"


def _log_worker_error(exc: BaseException) -> None:
    """One stderr line with the exception type and where it was raised, never its text (which can
    hold statement contents)."""
    tb = exc.__traceback__
    while tb is not None and tb.tb_next is not None:
        tb = tb.tb_next
    where = (f"{os.path.basename(tb.tb_frame.f_code.co_filename)}:{tb.tb_lineno}"
             if tb is not None else "unknown:0")
    print(f"{_SAFE_PREFIX} {type(exc).__name__} at {where}", file=sys.stderr, flush=True)


def _worker_command() -> list[str]:
    # -I drops the cwd, PYTHONPATH and the script directory from sys.path, so `-m core.pdf_worker`
    # cannot find core; the script path works because the worker adds the repo root itself.
    return [sys.executable, "-I", _WORKER_SCRIPT]


def _log_worker_failure(returncode, stderr: bytes) -> None:
    lines = [ln for ln in stderr.decode("utf-8", "replace").splitlines() if ln.startswith(_SAFE_PREFIX)]
    print(f"pdf worker failed: exit {returncode}; {' | '.join(lines)[:300]}", file=sys.stderr, flush=True)


def _run_worker(raw: bytes, timeout: float, cmd: list[str] | None = None) -> list[list[str]]:
    """Parse raw in a plain subprocess (see core/pdf_worker.py) with a wall-clock timeout. The worker
    is killed on timeout or if it writes too much. Returns the rows or raises UnreadableFileError."""
    import threading
    proc = subprocess.Popen(cmd or _worker_command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, cwd=_REPO_ROOT)
    out, err = bytearray(), bytearray()
    over = threading.Event()

    def feed() -> None:
        try:
            proc.stdin.write(struct.pack(">Q", len(raw)) + raw)
            proc.stdin.close()
        except OSError:  # the worker already exited
            pass

    def drain_out() -> None:
        while chunk := proc.stdout.read(65536):
            out.extend(chunk)
            if len(out) > _MAX_WORKER_OUTPUT:
                over.set()
                proc.kill()
                return

    def drain_err() -> None:
        while chunk := proc.stderr.read(65536):
            if len(err) < _MAX_WORKER_STDERR:
                err.extend(chunk[:_MAX_WORKER_STDERR - len(err)])

    threads = [threading.Thread(target=t, daemon=True) for t in (feed, drain_out, drain_err)]
    try:
        for t in threads:
            t.start()
        threads[1].join(timeout)
        if threads[1].is_alive():
            raise UnreadableFileError(_PDF_TOO_SLOW)
    finally:
        if proc.poll() is None:
            proc.kill()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:  # pragma: no cover
            pass
        for t in threads:
            t.join(5)
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            try:
                stream.close()
            except OSError:  # pragma: no cover
                pass
    payload = None
    if not over.is_set():
        try:
            payload = json.loads(bytes(out))
        except ValueError:
            payload = None
    if not isinstance(payload, dict) or ("rows" not in payload and "error" not in payload):
        _log_worker_failure(proc.returncode, bytes(err))
        raise UnreadableFileError(_NO_TABLE)
    if "error" in payload:
        if proc.returncode != 0 or _SAFE_PREFIX.encode() in err:
            _log_worker_failure(proc.returncode, bytes(err))
        raise UnreadableFileError(_ERROR_MESSAGES.get(payload["error"], _NO_TABLE))
    if proc.returncode != 0 or not isinstance(payload["rows"], list):
        _log_worker_failure(proc.returncode, bytes(err))
        raise UnreadableFileError(_NO_TABLE)
    return payload["rows"]


def _pdf_rows(raw: bytes) -> list[list[str]]:
    """Rows of a PDF statement, parsed in a worker subprocess (see _run_worker) after a bounded scan of
    every stream, so a decompression bomb or a runaway parse can't take the app down."""
    if _has_encrypt_entry(raw):
        raise UnreadableFileError(_PDF_PROTECTED)
    _check_stream_sizes(raw)
    return _run_worker(raw, PDF_TIMEOUT_S)


def _pdf_rows_inner(raw: bytes) -> list[list[str]]:
    try:
        import pdfplumber
        from pdfminer import pdftypes
    except ImportError:  # pragma: no cover - pinned in requirements.txt
        raise UnreadableFileError(_NO_TABLE) from None
    shim = _BoundedZlib()
    pdftypes.zlib = shim  # child process only: every Flate decode in pdfminer is now capped

    def _refuse_filter(*_args, **_kwargs):
        shim.refused = True  # pdfplumber/pdfminer can wrap or swallow the error, so remember it
        raise UnreadableFileError(_PDF_FILTER)

    # LZW, RunLength and CCITTFax expand without a cap; statements only need Flate, so refuse them.
    # decode() looks these names up in pdftypes at call time, so direct, indirect and hex-escaped
    # filters all reach the patched functions. ASCII85/ASCIIHex grow at most 2x of the capped input;
    # DCT, JBIG2 and JPX are passthroughs in pdfminer (no decoding), so they are left alone.
    pdftypes.lzwdecode = _refuse_filter
    pdftypes.rldecode = _refuse_filter
    pdftypes.ccittfaxdecode = _refuse_filter
    # pdfminer allocates about 9 bytes per column for a PNG predictor (/Columns near 1e9 is GBs, and
    # Windows has no memory cap). One row of a statement stream is tiny, so refuse past 1,000,000 bytes.
    _real_png_predictor = pdftypes.apply_png_predictor

    def _bounded_png_predictor(pred, colors, columns, bitspercomponent, data):
        if colors * columns * bitspercomponent // 8 > 1_000_000:
            shim.tripped = True  # reported as the too-big message even if pdfplumber wraps the error
            raise UnreadableFileError(_PDF_TOO_BIG)
        return _real_png_predictor(pred, colors, columns, bitspercomponent, data)

    pdftypes.apply_png_predictor = _bounded_png_predictor
    try:
        pdf = pdfplumber.open(io.BytesIO(raw))
    except Exception as exc:
        if shim.refused:
            raise UnreadableFileError(_PDF_FILTER) from None
        if shim.tripped:
            raise UnreadableFileError(_PDF_TOO_BIG) from None
        text = f"{type(exc).__name__} {exc} {exc!r}".lower()  # pdfplumber 0.11.9 wraps the cause in args
        if "password" in text or "encrypt" in text:
            raise UnreadableFileError(_PDF_PROTECTED) from None
        _log_worker_error(exc)
        raise UnreadableFileError(_NO_TABLE) from None
    try:
        doc = pdf.doc
        if getattr(doc, "encryption", None) is not None or any(
                "Encrypt" in getattr(x, "trailer", {}) for x in getattr(doc, "xrefs", [])):
            raise UnreadableFileError(_PDF_PROTECTED)
        pages = pdf.pages
        if len(pages) > MAX_PDF_PAGES:
            raise UnreadableFileError(_PDF_PAGES)
        table_rows: list[list[str]] = []
        lines: list[str] = []
        for page in pages:
            for table in page.extract_tables():
                rows = [[_clean_cell(c) for c in r] for r in table]
                if _has_table(rows):
                    table_rows += rows
            lines += (page.extract_text() or "").splitlines()
    except UnreadableFileError:
        raise
    except Exception as exc:
        if shim.refused:
            raise UnreadableFileError(_PDF_FILTER) from None
        if shim.tripped:
            raise UnreadableFileError(_PDF_TOO_BIG) from None
        text = f"{type(exc).__name__} {exc} {exc!r}".lower()
        if "password" in text or "encrypt" in text:
            raise UnreadableFileError(_PDF_PROTECTED) from None
        _log_worker_error(exc)
        raise UnreadableFileError(_NO_TABLE) from None
    finally:
        pdf.close()
    if shim.refused:  # pdfminer can swallow an error inside a lazy page parse
        raise UnreadableFileError(_PDF_FILTER)
    if shim.tripped:
        raise UnreadableFileError(_PDF_TOO_BIG)
    if table_rows:
        header = next((r for r in table_rows if _is_header_row(r)), None)
        if header is not None:  # a header repeated on every page is read once
            first = table_rows.index(header)
            table_rows = [r for i, r in enumerate(table_rows) if r != header or i == first]
        return table_rows
    rows = _pdf_text_rows(lines)
    if not rows:
        raise UnreadableFileError(_NO_TABLE)
    return [["Date", "Description", "Amount"]] + rows


def _match(columns: list[str], hints: tuple[str, ...], taken: set[str]) -> str | None:
    lowered = {c: c.lower().strip() for c in columns if c not in taken}
    # exact match in hint priority order, then substring match
    for hint in hints:
        for col, low in lowered.items():
            if low == hint:
                return col
    for hint in hints:
        for col, low in lowered.items():
            if hint in low:
                return col
    return None


def _all_numbers(s: pd.Series) -> bool:
    """True if every filled cell is a plain number (or the column is empty)."""
    vals = s.dropna().astype(str).str.strip()
    return bool(pd.to_numeric(vals, errors="coerce").notna().all())


def _mostly_dates(s: pd.Series) -> bool:
    if _all_numbers(s):  # numbers would parse as epoch timestamps, serials as 1970 dates
        return False
    parsed = pd.to_datetime(_strip_offset(s), errors="coerce", format="mixed")
    return bool(parsed.notna().mean() > 0.8)


def detect_columns(df: pd.DataFrame) -> ColumnMap:
    cols = list(df.columns)
    taken: set[str] = set()
    m = ColumnMap()

    m.date = _match(cols, DATE_HINTS, taken)
    if m.date is None:
        for c in cols:
            if _mostly_dates(df[c]):
                m.date = c
                break
    if m.date:
        taken.add(m.date)

    m.debit = _match(cols, DEBIT_HINTS, taken)
    if m.debit:
        taken.add(m.debit)
        m.credit = _match(cols, CREDIT_HINTS, taken)
        if m.credit:
            taken.add(m.credit)

    if m.debit is None:
        m.amount = _match(cols, AMOUNT_HINTS, taken)
        if m.amount is None:
            for c in cols:
                if (c not in taken and not _mostly_dates(df[c])
                        and to_number(df[c]).notna().mean() > 0.8):
                    m.amount = c
                    break
        if m.amount:
            taken.add(m.amount)

    m.description = _match(cols, DESC_HINTS, taken)
    if m.description:
        taken.add(m.description)
    else:
        text_cols = [c for c in cols if c not in taken and not _all_numbers(df[c])]
        if text_cols:
            m.description = max(text_cols, key=lambda c: df[c].astype(str).str.len().mean())
            taken.add(m.description)

    m.category = _match(cols, CATEGORY_HINTS, taken)
    return m


class AmountFormatError(ValueError):
    """An amount column mixes decimal styles or can't be read without guessing."""


MIN_DATE = pd.Timestamp("1990-01-01")  # an earlier date is treated as unreadable
MAX_AMOUNT = 10_000_000  # a larger single amount is treated as unreadable
_DOT_END = r"\.\d{1,2}$"
_COMMA_END = r",\d{1,2}$"
# one separator then exactly 3 digits (1,234 or 1.234): thousands or decimals, depending on style
_GROUP_ONE = r"[1-9]\d{0,2}[.,]\d{3}"


# one money cell: [sign][marker][sign] number [sign][marker][sign]; the marker is checked in code
_SHAPE = re.compile(
    r"([+-]?)\s*([^\d\s.,+\-]*)\s*([+-]?)\s*([.,]?\d(?:[\d.,]*\d)?\.?)\s*([+-]?)\s*([^\d\s.,+\-]*)\s*([+-]?)")
_SCI = re.compile(r"\d\s*[eE]\s*[+\-]?\d")
# CR, optionally with a final dot ('Cr.'). Not after a letter: in '100 USDCR' or '100 SCR' the CR
# belongs to a longer word, so it is not a credit mark (and the word is then not a currency)
_CR = re.compile(r"(?<![A-Za-z])\s*[cC][rR]\.?$")
# DR, DB and D are ignored: they do not change the sign (a longer letter run like XDR is not eaten)
_DR = re.compile(r"(?<![A-Za-z])\s*[dD](?:[rR]\.?|[bB])?$")
_MAX_CELL = 64  # a longer money cell is unreadable (checked before any regex runs)
# "Rs." and "kr." as a marker: the marker group excludes '.', so turn the dot into a space first
_RS_LEAD = re.compile(r"(?<![A-Za-z])([rR][sS]|[kK][rR])\.(?=\s*[\d+\-])")
_RS_TRAIL = re.compile(r"(?<=[\d\s])([rR][sS]|[kK][rR])\.$")
# parentheses mean negative; a marker may sit outside them: '$(12.50)' or '(12.50) USD'
_PAREN = re.compile(r"([^\d\s.,+\-()]*)\s*\(([^()]*)\)\s*([^\d\s.,+\-()]*)")
# 1 to 3 letters, spaces, then a currency symbol: 'US $12.50' is the marker 'US$'
_LETTERS_SYMBOL = re.compile(r"(?<![A-Za-z])([A-Za-z]{1,3})\s+(?=[^\w\s])(\S)")
# apostrophe (' or U+2019) as thousands mark, in correct groups only
_APOS_GROUPS = re.compile(r"(?<![\d.,'’])(\d{1,3}(?:['’]\d{3})+)(?!\d)")
# spaces as thousands separators: 1 to 3 digits, then groups of one space (regular, no-break or
# narrow no-break) and exactly 3 digits, not touching other digits or a decimal mark before it
_SPACE_GROUPS = re.compile(r"(?<![\d.,])(\d{1,3}(?:[ \u00A0\u202F]\d{3})+)(?!\d)")
_THOUSANDS = {",": re.compile(r"\d{1,3}(,\d{3})+"), ".": re.compile(r"\d{1,3}(\.\d{3})+")}
# Indian lakh grouping (1,23,456 and 12,34,567): last group 3 digits, the others 2; dot style only
_LAKH = re.compile(r"\d{1,2}(,\d{2})+,\d{3}")

# Three-letter currency codes that count as a marker: the ISO 4217 codes in use. A made-up word
# such as FEE or ABC is not a currency, so a cell like '12.50 FEE' stays unreadable.
# SCR (Seychelles rupee) is left out so a stray 'SCR' suffix is not read as money; no supported bank
# exports it.
_ISO_CURRENCIES = frozenset("""
AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN BWP BYN
BZD CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS
GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW
KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD
NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SDG SEK SGD SHP
SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS VES VND
VUV WST XAF XCD XOF XPF YER ZAR ZMW ZWL
""".split())
# a closed list of local currency words (any case), before or after the number
_LOCAL_WORDS = frozenset({"rm", "zł", "kč", "kr", "ft", "rs"})


def _is_marker(m: str) -> bool:
    """A currency symbol (Unicode category Sc), an ISO 4217 code (USD, EUR), 1 to 2 ASCII letters
    followed by a symbol (US$, C$, R$), an ISO code followed by a symbol (CAD$, USD$), or one of the
    local words RM, zł, Kč, kr, Ft and Rs."""
    if len(m) == 1:
        return unicodedata.category(m) == "Sc"
    if m.isalpha():
        if len(m) == 3 and m.isascii() and m.upper() in _ISO_CURRENCIES:
            return True
        return m.casefold() in _LOCAL_WORDS
    if not (m[:-1].isascii() and m[:-1].isalpha() and unicodedata.category(m[-1]) == "Sc"):
        return False
    return len(m) in (2, 3) or (len(m) == 4 and m[:3].upper() in _ISO_CURRENCIES)


def _amount_shape(cell: str) -> tuple[str | None, bool]:
    """(number core, is negative) for a well-formed money cell, else (None, False)."""
    if not isinstance(cell, str):
        return None, False
    t = cell.strip()
    if len(t) > _MAX_CELL:
        return None, False
    if len(t) >= 2 and t[0] == t[-1] and t[0] in "\"'":  # one matching pair of outer quotes
        t = t[1:-1].strip()
    t = t.replace("\u2212", "-")
    t = _RS_TRAIL.sub(r"\1", _RS_LEAD.sub(r"\1 ", t))  # keep the matched word: kr. stays kr
    if not t or t[0] in "=@" or _SCI.search(t):
        return None, False
    cr = False
    found = 0
    while True:  # at most one trailing CR, DR, DB or D; a repeated or mixed suffix is unreadable
        if _CR.search(t):
            t, cr = _CR.sub("", t).strip(), True
        elif _DR.search(t):
            t = _DR.sub("", t).strip()
        else:
            break
        found += 1
        if found > 1:
            return None, False
    neg = cr
    paren = _PAREN.fullmatch(t)
    if paren:  # '(12.50)', '($12.50)', '$(12.50)', '(12.50) USD'; two markers fail the marker check
        lead, inner, trail = paren.groups()
        t, neg = " ".join(x for x in (lead, inner.strip(), trail) if x), True
    t = _LETTERS_SYMBOL.sub(lambda g: g.group(1) + g.group(2)
                            if unicodedata.category(g.group(2)) == "Sc" else g.group(0), t)
    t = _SPACE_GROUPS.sub(lambda g: re.sub(r"[ \u00A0\u202F]", "", g.group(1)), t)
    t = _APOS_GROUPS.sub(lambda g: re.sub(r"['’]", "", g.group(1)), t)
    m = _SHAPE.fullmatch(t)
    if not m:
        return None, False
    s1, m1, s2, core, s3, m2, s4 = m.groups()
    signs = [x for x in (s1, s2, s3, s4) if x]
    markers = [x for x in (m1, m2) if x]
    if len(signs) > 1 or len(markers) > 1 or not all(_is_marker(x) for x in markers):
        return None, False
    if re.search(r"[.,]{2}", core):
        return None, False
    if core.endswith(".") and "." in core[:-1]:  # '5.' or '1,234.': a trailing point, no other dot
        return None, False
    # a trailing '.' stays on the core; to_number allows it in dot style only
    return core, neg or "-" in signs


def _grouping_ok(core: str, decimal: str) -> bool:
    """Right thousands grouping for the column's decimal style, and at most one decimal mark."""
    thousands = "," if decimal == "." else "."
    if core.count(decimal) > 1:
        return False
    whole, _, frac = core.partition(decimal)
    if thousands in frac:
        return False
    if thousands not in whole or _THOUSANDS[thousands].fullmatch(whole):
        return True
    return decimal == "." and bool(_LAKH.fullmatch(whole))  # lakh grouping, dot style only


def to_number(s: pd.Series, strict: bool = False) -> pd.Series:
    """Parse money strings to floats: '$1,234.56', '(12.00)', '-12', '12.00 CR', '1234.56-',
    '€-5,00', '-1.234,56', 'USD 12.50'.

    A cell must be a well-formed amount, otherwise it is NaN (and shows as an unreadable amount):
    [sign] [marker] [sign] digits [sign] [marker] [sign], with at most one sign (+ or -) and at most
    one marker, on one side only. A marker is a currency symbol ($, €, £), an ISO 4217 code (USD,
    EUR; a made-up word like FEE is unreadable), a code plus symbol (CAD$) or a local word (RM, zł,
    Kč, kr, Ft, Rs). Indian lakh grouping ('1,23,456.78') reads in a dot-style column. Digits may hold ',' and '.' but never two in a row. A trailing 'CR' ('Cr.'
    too, but not glued to letters as in 'USDCR') or wrapping parentheses mean negative (an unmatched
    parenthesis is unreadable; a marker may sit outside them: '$(12.50)', '(12.50) USD'). A trailing 'DR'
    is allowed and ignored (it does not change the sign), as are 'DB' and 'D' (one suffix only: 'DR DR'
    and CR with any D suffix are unreadable). A single
    space, no-break space or narrow no-break space may separate thousands ('1 234,56'), only in
    groups of exactly 3 digits after 1 to 3 leading digits. Scientific notation
    ('1e5'), formulas (a leading '=' or '@'), and letters mixed into the digits ('0x10', '12abc34')
    are unreadable. Thousands groups must be exactly 3 digits ('1,23,4.56' is unreadable).
    An apostrophe (' or U+2019) may separate thousands in correct groups ("1'234.50"). A marker may
    also be 1 to 2 letters plus a symbol (US$, C$) or the words kr and Rs / Rs. ('Rs. 500'). One pair
    of surrounding quotes is stripped. A trailing decimal point is allowed in dot style ('5.',
    '1,234.') but unreadable in a comma-style column. A cell over 64 characters is unreadable.

    The decimal convention is decided ONCE per column, from the whole column:
      - dot evidence: a cell ends in '.' + 1 or 2 digits ('12.50', '1,234.5'), or has repeated
        comma groups ('1,234,567').
      - comma evidence: a cell ends in ',' + 1 or 2 digits ('5,00', '1.234,5'), or has repeated
        dot groups ('1.234.567').
      Only dot evidence, or no evidence: dot style, where the comma is a thousands separator
      ('1,000' is 1000, '12,345' is 12345; no 2-decimal currency writes 1,000 to mean 1.000).
      Only comma evidence: comma style ('1.234,56' is 1234.56, '-5,00' is -5.0).
      Both kinds of evidence: mixed. No evidence but a cell like '1.234' (a dot, then exactly 3
      digits): ambiguous, since it could be a European thousands value. A cell that would read as
      a 3-digit decimal under the column's own style (for example '1.234' beside '12.50', or
      '1,234' beside '5,00') also counts as mixed.
    Once the style is known, a cell with a misplaced thousands mark or a second decimal mark is NaN.
    A negative is a leading or trailing '-', parentheses, or a 'CR' suffix.

    strict=False (detection, guessing, counting): never raises; mixed and ambiguous columns fall
    back to dot style. strict=True (normalize): raises AmountFormatError on mixed or ambiguous.
    """
    txt = s.astype(str).str.strip()
    parsed = [_amount_shape(c) for c in txt]
    core = pd.Series([c if c is not None else "" for c, _ in parsed], index=txt.index, dtype=object)
    trail = core.str.endswith(".")  # trailing decimal point: valid in dot style only
    core = core.str.replace(r"\.$", "", regex=True)
    negative = pd.Series([n for _, n in parsed], index=txt.index, dtype=bool)
    valid = pd.Series([c is not None for c, _ in parsed], index=txt.index, dtype=bool)

    dot_ev = valid & (core.str.contains(_DOT_END) | core.str.fullmatch(r"\d{1,3}(,\d{3}){2,}")
                      | core.str.fullmatch(_LAKH.pattern))
    comma_ev = valid & (core.str.contains(_COMMA_END) | core.str.fullmatch(r"\d{1,3}(\.\d{3}){2,}"))
    group = valid & core.str.fullmatch(_GROUP_ONE)
    group_dot = group & core.str.contains(".", regex=False)
    group_comma = group & core.str.contains(",", regex=False)

    flagged = None  # cells to name if the column can't be read safely
    if dot_ev.any() and comma_ev.any():
        decimal, flagged = ".", pd.concat([comma_ev[comma_ev], dot_ev[dot_ev]])
        problem = "mix"
    elif dot_ev.any():
        decimal, problem = ".", ("mix" if group_dot.any() else None)
        if problem:
            flagged = pd.concat([dot_ev[dot_ev], group_dot[group_dot]])
    elif comma_ev.any():
        decimal, problem = ",", ("mix" if group_comma.any() else None)
        if problem:
            flagged = pd.concat([comma_ev[comma_ev], group_comma[group_comma]])
    elif group_dot.any():
        decimal, problem, flagged = ".", "ambiguous", group_dot[group_dot]
    else:
        decimal, problem = ".", None

    if problem and strict:
        name = cell_preview(s.name if s.name is not None else "amount")
        # first cell of each kind, then the rest in file order, at most 3 in all
        picks: list = []
        for kind in ([comma_ev, dot_ev] if problem == "mix" else [group]):
            first = kind[kind].index[:1]
            picks += [i for i in first if i not in picks]
        picks += [i for i in flagged.index if i not in picks]
        # spreadsheet numbering: header is row 1, so the first data row is row 2
        shown = ", ".join(f"row {_row(i)}: '{cell_preview(txt[i])}'" for i in picks[:3])
        if problem == "mix":
            raise AmountFormatError(
                f"Amounts in '{name}' mix decimal styles ({shown}). "
                "Use one style for every amount (a dot or a comma before the cents), then upload again.")
        raise AmountFormatError(
            f"Amounts in '{name}' can't be read safely ({shown}): a comma or dot here could mean a "
            "decimal point or a thousands separator. Add the cents (for example 1,234.00) to every "
            "amount, then upload again.")

    thousands = "," if decimal == "." else "."
    plain = core.str.replace(thousands, "", regex=False).str.replace(decimal, ".", regex=False)
    grouped = pd.Series([v and _grouping_ok(c, decimal) and not (t and decimal == ",")
                         for v, c, t in zip(valid, core, trail)], index=txt.index, dtype=bool)
    nums = pd.to_numeric(plain.where(grouped), errors="coerce")
    nums = nums.where(nums.abs() <= MAX_AMOUNT)  # absurd amounts read as unreadable
    return nums.where(~negative, -nums.abs()).astype(float)


def guess_purchases_negative(df: pd.DataFrame, m: ColumnMap) -> bool:
    """True if purchases are stored as negative numbers (Chase, most banks).
    False if purchases are positive (Amex, Discover)."""
    if m.amount is None:
        return False
    vals = to_number(df[m.amount]).dropna()
    return bool((vals < 0).sum() > (vals > 0).sum())


class DateFormatError(ValueError):
    """A date column mixes day-first and month-first dates, so no single reading fits."""


# numeric dates a/b/yyyy, a-b-yyyy, a.b.yyyy (2- or 4-digit year), optionally followed by a time
_NUMERIC_DATE = r"^\s*(\d{1,2})[/.\-](\d{1,2})[/.\-](?:\d{4}|\d{2})(?:[ T].*)?$"


def date_convention(s: pd.Series, strict: bool = True) -> str:
    """Decide ONCE, from the whole column, how numeric dates (3/4/2026) are read.

    Looks only at dates shaped a/b/yyyy, a-b-yyyy or a.b.yyyy. A first part over 12 means
    day-first; a second part over 12 means month-first; both is a mixed column and raises
    DateFormatError (strict=False returns 'assumed month-first' instead); neither is ambiguous,
    so the answer is 'assumed month-first' (the default). ISO and month-name dates don't vote."""
    txt = s.astype(str)
    parts = txt.str.extract(_NUMERIC_DATE).astype(float)
    first_big, second_big = parts[0] > 12, parts[1] > 12
    if first_big.any() and second_big.any():
        if not strict:
            return "assumed month-first"
        name = cell_preview(s.name if s.name is not None else "date")
        picks = list(first_big[first_big].index[:1]) + list(second_big[second_big].index[:1])
        picks += [i for i in list(first_big[first_big].index) + list(second_big[second_big].index)
                  if i not in picks]
        shown = ", ".join(f"row {_row(i)}: '{cell_preview(txt[i].strip())}'" for i in picks[:3])
        raise DateFormatError(
            f"Dates in '{name}' mix day-first and month-first ({shown}). "
            "Use one order for every date (day first or month first), then upload again.")
    if first_big.any():
        return "day-first"
    if second_big.any():
        return "month-first"
    return "assumed month-first"


_OFFSET = r"(?<=:\d{2})(\.\d+)?\s*(?:Z|[+\-]\d{2}(?::?\d{2})?)$"
_SERIAL = r"^\s*\d{5}(?:\.\d+)?\s*$"  # Excel date serial such as 46085


def _strip_offset(s: pd.Series) -> pd.Series:
    """Drop a trailing UTC offset ('Z', '-05:00') from timestamps, keeping the wall-clock time as
    written, so naive and offset values never mix."""
    return s.astype(str).str.strip().str.replace(_OFFSET, r"\1", regex=True).where(s.notna())


def _parse_dates(s: pd.Series, dayfirst: bool | None) -> pd.Series:
    """Parse a date column with one convention for every row (None: decide from the column)."""
    s = _strip_offset(s)
    serial = s.astype(str).str.match(_SERIAL)
    s = s.where(~serial)  # Excel serials are never read as dates (normalize explains)
    if dayfirst is None:
        dayfirst = date_convention(s) == "day-first"
    else:
        date_convention(s)  # still refuses a column that mixes both orders
    # year-first (ISO) dates would flip day and month under dayfirst, so read them on their own
    iso = s.notna() & s.astype(str).str.match(r"^\s*\d{4}[-/.]\d{1,2}[-/.]\d{1,2}")
    out = pd.to_datetime(s.where(~iso), errors="coerce", format="mixed", dayfirst=dayfirst)
    if iso.any():
        out = out.where(~iso, pd.to_datetime(s.where(iso), errors="coerce", format="mixed"))
    # dates before 1990 or more than a year ahead are typos, not purchases: unreadable
    latest = pd.Timestamp.today().normalize() + pd.DateOffset(years=1)
    return out.where((out >= MIN_DATE) & (out <= latest))


def normalize(df: pd.DataFrame, m: ColumnMap, purchases_negative: bool,
              dayfirst: bool | None = None) -> pd.DataFrame:
    """Return only spending rows in the standard schema. Refunds, deposits and
    card payments received are dropped (they are not spending).

    dayfirst=None decides the date order from the whole column (date_convention); True or False
    forces it for columns whose numeric dates are ambiguous (03/04/2026)."""
    if not m.is_complete():
        raise ValueError("Column mapping needs a date, a description and an amount (or debit) column.")

    dates = df[m.date].dropna().astype(str)
    if dates.str.match(_SERIAL).any():
        raise DateFormatError(
            f"The Date column holds numbers like {cell_preview(dates[dates.str.match(_SERIAL)].iloc[0].strip())} "
            "(Excel date serials). Format that column as dates in your spreadsheet, save as CSV, "
            "and upload again.")
    out = pd.DataFrame()
    out["date"] = _parse_dates(df[m.date], dayfirst).dt.normalize()
    out["description"] = df[m.description].fillna("(no description)").astype(str).str.strip().replace("", "(no description)")

    if m.debit is not None:
        spend = to_number(df[m.debit], strict=True).fillna(0).abs()
        if m.credit is not None:
            # a row with only a credit is income or a refund; zero it out
            spend = spend.where(to_number(df[m.credit], strict=True).fillna(0) == 0, 0.0)
    else:
        raw = to_number(df[m.amount], strict=True)
        spend = -raw if purchases_negative else raw

    out["amount"] = spend.round(2)
    out["bank_category"] = df[m.category].fillna("").astype(str).str.strip() if m.category else ""

    out = out.dropna(subset=["date", "amount"])
    out = out[out["amount"] > 0]
    return out.sort_values("date").reset_index(drop=True)


SKIP_REASONS = ("refund or credit", "zero amount", "unreadable date", "unreadable amount")


def _skip_reasons(df: pd.DataFrame, m: ColumnMap, purchases_negative: bool,
                  dayfirst: bool | None) -> pd.Series:
    """One reason per row that normalize() drops, '' for rows it keeps. Same parsing as
    normalize, so loaded rows + skipped rows = raw rows."""
    reason = pd.Series("", index=df.index, dtype=object)
    date_bad = _parse_dates(df[m.date], dayfirst).isna()
    if m.debit is not None:
        debit = to_number(df[m.debit])
        credit = to_number(df[m.credit]) if m.credit is not None else pd.Series(float("nan"), index=df.index)
        amount_bad = debit.isna() & credit.isna()
        spend = debit.fillna(0).abs()
        if m.credit is not None:
            spend = spend.where(credit.fillna(0) == 0, 0.0)
        credit_only = credit.fillna(0) != 0
    else:
        raw = to_number(df[m.amount])
        amount_bad = raw.isna()
        spend = -raw if purchases_negative else raw
        credit_only = pd.Series(False, index=df.index)
    spend = spend.round(2)
    reason[credit_only & (spend <= 0)] = "refund or credit"
    reason[(reason == "") & (spend < 0)] = "refund or credit"
    reason[(reason == "") & (spend == 0)] = "zero amount"
    reason[amount_bad] = "unreadable amount"
    reason[date_bad] = "unreadable date"
    return reason


def skip_report(df: pd.DataFrame, m: ColumnMap, purchases_negative: bool,
                dayfirst: bool | None = None) -> dict:
    """Why normalize() drops rows. Returns {reason: {"count": n, "examples": [...]}} for each of
    'refund or credit', 'zero amount', 'unreadable date' and 'unreadable amount'. Each row has
    one reason (an unreadable date wins over an unreadable amount). Examples are the first 3
    rows per reason: {"row": spreadsheet row (header = 1), "date", "description", "amount"} with
    the raw cells as text."""
    report = {r: {"count": 0, "examples": []} for r in SKIP_REASONS}
    if not m.is_complete():
        return report
    df = df.dropna(how="all")
    reason = _skip_reasons(df, m, purchases_negative, dayfirst)
    money_cols = [c for c in (m.amount, m.debit, m.credit) if c is not None]
    for label, why in reason.items():
        if not why:
            continue
        entry = report[why]
        entry["count"] += 1
        if len(entry["examples"]) < 3:
            row = df.loc[label]
            cell = lambda c: "" if pd.isna(row[c]) else clip(row[c])
            entry["examples"].append({
                "row": _row(label),
                "date": cell(m.date),
                "description": cell(m.description),
                "amount": " / ".join(cell(c) for c in money_cols),
            })
    return report


def all_unreadable_message(report: dict, n_rows: int) -> str | None:
    """A markdown-safe error for a file where EVERY row was skipped as an unreadable date or amount,
    naming the first few bad rows (spreadsheet row numbers and the raw cell). None otherwise, so
    the caller keeps its own message for the other empty cases (for example only refunds)."""
    unreadable = report["unreadable date"]["count"] + report["unreadable amount"]["count"]
    if n_rows == 0 or unreadable != n_rows:
        return None
    examples = sorted(
        [(ex["row"], "date", ex["date"]) for ex in report["unreadable date"]["examples"]]
        + [(ex["row"], "amount", ex["amount"]) for ex in report["unreadable amount"]["examples"]])
    shown = "; ".join(f"row {row}: {what} '{cell_preview(cell)}'" for row, what, cell in examples[:3])
    plural = "s" if n_rows != 1 else ""
    return (f"None of the {n_rows:,} row{plural} could be read: every date or amount cell is unreadable "
            f"({shown}). Check the Date and Amount columns above, or fix those cells in your file, "
            "then upload again.")


def count_unreadable(df: pd.DataFrame, m: ColumnMap, dayfirst: bool | None = None) -> int:
    """Rows that normalize() drops because the date or amount can't be parsed. Rows dropped on
    purpose (refunds, deposits, zero amounts) are not counted."""
    rep = skip_report(df, m, False, dayfirst)
    return rep["unreadable date"]["count"] + rep["unreadable amount"]["count"]
