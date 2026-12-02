"""Differential check of amount parsing: the OLD loose parser against the NEW strict one.

Runs both ingest versions over the same corpus (the bundled sample plus the invented per-bank
shapes in tests/bank_shapes.py and the odd amount cells in tests/amount_variants.py), file by file through the real load path (read_csv, then
detect_columns, then to_number on the money columns), and prints two lists:

  (a) old-number / new-NaN: a cell the old code read as a number and the new code skips.
  (b) both-parse-different: a cell both read as numbers, to different values.

Usage:  python tools/diff_ingest.py [OLD_FOLDER]     (default: .wt/old-ingest in this repo)

Each version runs in its own subprocess with that folder as cwd and on PYTHONPATH, so the two
core/ingest.py files never meet. Nothing is written to disk (no bytecode, no output files)."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OLD = ROOT / ".wt" / "old-ingest"

# Runs inside the subprocess: reads {name: csv text} on stdin, prints the dump as JSON.
_DRIVER = r"""
import io, json, sys
import pandas as pd
from core import ingest

def cell(v):
    return None if pd.isna(v) else str(v)

out = {}
for name, text in json.load(sys.stdin).items():
    entry = {"money": [], "cols": {}}
    try:
        raw = ingest.read_csv(io.BytesIO(text.encode("utf-8")))
        m = ingest.detect_columns(raw)
    except Exception as exc:
        entry["error"] = type(exc).__name__
        out[name] = entry
        continue
    entry["money"] = [c for c in (m.amount, m.debit, m.credit) if c is not None]
    for col in raw.columns:
        vals = ingest.to_number(raw[col])
        entry["cols"][col] = {
            "rows": [int(i) + 2 for i in raw.index],
            "raw": [cell(v) for v in raw[col]],
            "values": [None if pd.isna(v) else float(v) for v in vals],
        }
    strict = {}
    for col in entry["money"]:
        try:
            ingest.to_number(raw[col], strict=True)
        except Exception as exc:
            strict[col] = str(exc)
    entry["strict_errors"] = strict
    out[name] = entry
json.dump(out, sys.stdout)
"""


def corpus() -> dict[str, str]:
    """name -> CSV text: the bundled sample and every invented bank shape."""
    files = {"sample_data/sample_transactions.csv":
             (ROOT / "sample_data" / "sample_transactions.csv").read_text(encoding="utf-8")}
    for modname in ("bank_shapes", "amount_variants"):
        spec = importlib.util.spec_from_file_location(modname, ROOT / "tests" / f"{modname}.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for var in sorted(v for v in vars(mod) if v.isupper() and isinstance(getattr(mod, v), str)):
            files[f"{modname}/{var.lower()}"] = getattr(mod, var)
    return files


def dump(root: Path, files: dict[str, str]) -> dict:
    """Run the ingest found in `root` over `files`, in a subprocess started in `root`."""
    env = dict(os.environ, PYTHONPATH=str(root), PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    res = subprocess.run([sys.executable, "-c", _DRIVER], cwd=root, env=env, input=json.dumps(files),
                         capture_output=True, text=True, timeout=300)
    if res.returncode != 0:
        raise SystemExit(f"ingest in {root} failed:\n{res.stderr[-2000:]}")
    return json.loads(res.stdout)


def compare(old: dict, new: dict) -> tuple[list, list]:
    """(lost, changed). lost: (file, row, raw cell, old value) where old read a number and new is
    NaN. changed: (file, row, raw cell, old, new) where both read numbers but differ. Only money
    columns that either version detected are compared."""
    lost, changed = [], []
    for name in old:
        o, n = old[name], new.get(name, {})
        for col in dict.fromkeys(o.get("money", []) + n.get("money", [])):
            oc, nc = o.get("cols", {}).get(col), n.get("cols", {}).get(col)
            if not oc or not nc:
                continue
            for row, raw, ov, nv in zip(oc["rows"], oc["raw"], oc["values"], nc["values"]):
                if ov is None:
                    continue
                if nv is None:
                    lost.append((name, row, raw, ov))
                elif abs(ov - nv) > 1e-9:
                    changed.append((name, row, raw, ov, nv))
    return lost, changed


def report(lost: list, changed: list) -> str:
    lines = [f"(a) old-number / new-NaN: {len(lost)} cell(s)"]
    lines += [f"  {f} row {r}: {raw!r} old={ov}" for f, r, raw, ov in lost]
    lines.append(f"(b) both-parse-different: {len(changed)} cell(s)")
    lines += [f"  {f} row {r}: {raw!r} old={ov} new={nv}" for f, r, raw, ov, nv in changed]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    old_root = Path(argv[0]).resolve() if argv else DEFAULT_OLD
    if not (old_root / "core" / "ingest.py").exists():
        print(f"No core/ingest.py under {old_root}", file=sys.stderr)
        return 2
    files = corpus()
    old, new = dump(old_root, files), dump(ROOT, files)
    for label, d in (("old", old), ("new", new)):
        for name, e in d.items():
            if e.get("error"):
                print(f"note: {label} could not read {name}: {e['error']}")
            for col, msg in e.get("strict_errors", {}).items():
                print(f"note: {label} strict parse of {name} column {col!r} raises: {msg[:80]}")
    print(f"corpus: {len(files)} file(s): {', '.join(files)}")
    print(report(*compare(old, new)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
