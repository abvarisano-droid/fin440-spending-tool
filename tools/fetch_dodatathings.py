"""Download the two pinned DoDataThings synthetic transaction sets (MIT licence).

Run by hand only: `python tools/fetch_dodatathings.py`. The app never imports it, and the
files it writes go to tests/fixtures/external/, which is gitignored and never committed.
Each download is checked against a pinned SHA256 before it gets its final name.
"""

from __future__ import annotations

import hashlib
import http.client
import os
import sys
import urllib.error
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


class ChecksumError(Exception):
    """A file's SHA256 does not match the pinned value."""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_sha256(path: Path, expected: str) -> None:
    """Raise ChecksumError unless the file at `path` hashes to `expected`."""
    digest = sha256_file(path)
    if digest != expected:
        raise ChecksumError(
            f"SHA256 mismatch for {path.name}: expected {expected}, got {digest}. "
            "The file is not the pinned dataset; re-run tools/fetch_dodatathings.py.")


def fetch_one(url: str, dest: Path, expected_sha: str, opener=urllib.request.urlopen) -> str:
    """Download `url` to `dest` only if its SHA256 matches `expected_sha`.

    The bytes go to `<dest>.part` first. On a match the part file is renamed to `dest`
    (os.replace). On a mismatch, or any error, the part file is deleted and `dest` is
    never created or touched. Returns the verified digest.
    """
    dest = Path(dest)
    part = dest.with_name(dest.name + ".part")
    try:
        with opener(url, timeout=60) as resp:
            data = resp.read()
        part.write_bytes(data)
        verify_sha256(part, expected_sha)
        os.replace(part, dest)
    finally:
        if part.exists():
            part.unlink()
    return expected_sha


def main(opener=urllib.request.urlopen, dest: Path = DEST) -> int:
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for name, (url, expected) in FILES.items():
        try:
            fetch_one(url, dest / name, expected, opener=opener)
        except ChecksumError as e:
            print(f"FAILED: {e}", file=sys.stderr)
            print(f"No file was written for {name}.", file=sys.stderr)
            return 1
        except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
            # URLError, socket timeouts and TimeoutError are OSError subclasses.
            print(f"FAILED: could not download {name}: {str(e)[:120]}", file=sys.stderr)
            return 1
        print(f"{name}: sha256 {expected} (OK)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
