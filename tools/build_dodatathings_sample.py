"""Build the committed ~500-row stratified sample from the two external DoDataThings files.

Run by hand: `python tools/build_dodatathings_sample.py` after tools/fetch_dodatathings.py.
Takes 15 rows per source category from v1 and 15 per source category from v2 (fixed seed),
strips the v2 `[debit]`/`[credit]` prefix, and writes
tests/fixtures/categorize_dodatathings_sample.csv with columns source,description,source_label.
Each external file is checked against the pinned SHA256 (from fetch_dodatathings) before it is read.
The app never imports this file.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

from fetch_dodatathings import FILES, ChecksumError, verify_sha256

ROOT = Path(__file__).resolve().parent.parent
EXT = ROOT / "tests" / "fixtures" / "external"
OUT = ROOT / "tests" / "fixtures" / "categorize_dodatathings_sample.csv"
PER_CATEGORY = 15
SEED = 440
PREFIX = re.compile(r"^\[(?:debit|credit)\]\s*", re.IGNORECASE)


def check_external(path: Path, name: str) -> None:
    """Raise ChecksumError unless `path` matches the SHA256 pinned for `name` in FILES."""
    verify_sha256(path, FILES[name][1])


def main() -> None:
    parts = []
    for source in ("v1", "v2"):
        name = f"dodatathings_{source}.csv"
        path = EXT / name
        try:
            check_external(path, name)
        except ChecksumError as e:
            sys.exit(f"Stopped before reading {path}: {e}")
        df = pd.read_csv(path, keep_default_na=False)
        df["description"] = df["description"].map(lambda s: PREFIX.sub("", s).strip())
        picked = (df.groupby("category", group_keys=False)
                    .sample(n=PER_CATEGORY, random_state=SEED)
                    .sort_values("category", kind="stable"))
        parts.append(pd.DataFrame({"source": source,
                                   "description": picked["description"].to_numpy(),
                                   "source_label": picked["category"].to_numpy()}))
    out = pd.concat(parts, ignore_index=True)
    out.to_csv(OUT, index=False, lineterminator="\n")
    print(f"wrote {len(out)} rows to {OUT}")


if __name__ == "__main__":
    main()
