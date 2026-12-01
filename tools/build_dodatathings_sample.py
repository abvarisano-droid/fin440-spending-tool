"""Build the committed ~500-row stratified sample from the two external DoDataThings files.

Run by hand: `python tools/build_dodatathings_sample.py` after tools/fetch_dodatathings.py.
Takes 15 rows per source category from v1 and 15 per source category from v2 (fixed seed),
strips the v2 `[debit]`/`[credit]` prefix, and writes
tests/fixtures/categorize_dodatathings_sample.csv with columns source,description,source_label.
The app never imports this file.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
EXT = ROOT / "tests" / "fixtures" / "external"
OUT = ROOT / "tests" / "fixtures" / "categorize_dodatathings_sample.csv"
PER_CATEGORY = 15
SEED = 440
PREFIX = re.compile(r"^\[(?:debit|credit)\]\s*", re.IGNORECASE)


def main() -> None:
    parts = []
    for source in ("v1", "v2"):
        df = pd.read_csv(EXT / f"dodatathings_{source}.csv", keep_default_na=False)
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
