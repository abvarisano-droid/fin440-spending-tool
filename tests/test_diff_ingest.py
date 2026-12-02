"""tools/diff_ingest.py: compares the old and new amount parsers over a corpus."""

import subprocess
import sys
from pathlib import Path

import pytest

from tools import diff_ingest

ROOT = Path(__file__).resolve().parent.parent
OLD = ROOT / ".wt" / "old-ingest"


def _dump(cells, money=("Amount",)):
    """One-file dump in the shape the driver returns."""
    return {"f.csv": {"money": list(money),
                      "cols": {"Amount": {"rows": list(range(2, 2 + len(cells[0]))), "raw": cells[0],
                                          "values": cells[1]}}}}


def test_compare_lists_old_number_new_nan_and_value_changes():
    old = _dump((["1", "2", "3"], [1.0, 2.0, 3.0]))
    new = _dump((["1", "2", "3"], [1.0, None, 4.0]))
    lost, changed = diff_ingest.compare(old, new)
    assert lost == [("f.csv", 3, "2", 2.0)]
    assert changed == [("f.csv", 4, "3", 3.0, 4.0)]


def test_compare_ignores_cells_the_old_code_did_not_read():
    old = _dump((["x"], [None]))
    new = _dump((["x"], [5.0]))
    assert diff_ingest.compare(old, new) == ([], [])


def test_compare_only_looks_at_money_columns():
    old = _dump((["a"], [1.0]), money=())
    new = _dump((["a"], [None]), money=())
    assert diff_ingest.compare(old, new) == ([], [])


def test_corpus_includes_sample_and_every_bank_shape():
    names = set(diff_ingest.corpus())
    assert "sample_data/sample_transactions.csv" in names
    assert {"bank_shapes/chase_checking", "bank_shapes/wells_fargo"} <= names
    assert {"amount_variants/dot_style", "amount_variants/comma_style",
            "amount_variants/mixed_style"} <= names


@pytest.mark.skipif(not OLD.exists(), reason="old ingest worktree not present")
def test_cli_runs_and_writes_nothing_into_the_repo():
    before = sorted(p for p in ROOT.rglob("*") if ".venv" not in p.parts and ".git" not in p.parts
                    and ".wt" not in p.parts and "__pycache__" not in p.parts)
    res = subprocess.run([sys.executable, str(ROOT / "tools" / "diff_ingest.py")], cwd=ROOT,
                         capture_output=True, text=True, timeout=300)
    after = sorted(p for p in ROOT.rglob("*") if ".venv" not in p.parts and ".git" not in p.parts
                   and ".wt" not in p.parts and "__pycache__" not in p.parts)
    assert res.returncode == 0, res.stderr
    assert "old-number / new-NaN" in res.stdout and "both-parse-different" in res.stdout
    assert before == after
