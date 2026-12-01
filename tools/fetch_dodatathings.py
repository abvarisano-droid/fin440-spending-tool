"""Download the two pinned DoDataThings synthetic transaction sets (MIT licence).

Run by hand only: `python tools/fetch_dodatathings.py`. The app never imports it, and the
files it writes go to tests/fixtures/external/, which is gitignored and never committed.
Each download is checked against a pinned SHA256.
"""

from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

DEST = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "external"

FILES = {
    "dodatathings_v1.csv": (
        "https://huggingface.co/datasets/DoDataThings/us-bank-transaction-categories/resolve/"
        "52c743e136de9fe7749183541c8e1260786c6df7/transactions-synthetic.csv",
        "52e981969f2fecfb51d8f7f3cbacd74b0bdd6ecbb746241b52bf369de6bcd376",
    ),
    "dodatathings_v2.csv": (
        "https://huggingface.co/datasets/DoDataThings/us-bank-transaction-categories-v2/resolve/"
        "3e8d052cb7b362fb1a04b6064d2331982553ea56/transactions-synthetic.csv",
        "0424aed6e76f74a5b3b1ff61ccec43bc321622e6806da353b910b3b2c8108f6e",
    ),
}


def main() -> int:
    DEST.mkdir(parents=True, exist_ok=True)
    ok = True
    for name, (url, expected) in FILES.items():
        with urllib.request.urlopen(url, timeout=60) as resp:
            data = resp.read()
        digest = hashlib.sha256(data).hexdigest()
        (DEST / name).write_bytes(data)
        status = "OK" if digest == expected else "MISMATCH"
        if digest != expected:
            ok = False
        print(f"{name}: sha256 {digest} ({status}, {len(data)} bytes)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
