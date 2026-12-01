"""Tests for tools/eval_categorize.py. No network and no external files needed."""

from __future__ import annotations

import importlib.util
import textwrap
from pathlib import Path

import pandas as pd

from core.categorize import ALL_CATEGORIES

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("eval_categorize",
                                               ROOT / "tools" / "eval_categorize.py")
ev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ev)

# Floors are today's accuracy rounded DOWN to 3 decimals (1.0000 and 0.6323 on 2026-12-01 after the
# keyword pass and its round 2 tightening; sample scored with the prediction collapse). Before it: 0.8375 and 0.3441.
INVENTED_FLOOR = 1.0
SAMPLE_FLOOR = 0.632


def test_evaluate_hand_example():
    descs = ["STARBUCKS 12", "CHIPOTLE 9", "MCDONALD 4", "ZZZ QQ"]
    labels = ["Coffee", "Dining", "Coffee", "Dining"]
    # predictions: Coffee, Dining, Dining, Other
    r = ev.evaluate(descs, labels)
    assert r["n"] == 4
    assert r["accuracy"] == 0.5
    assert r["other_share"] == 0.25
    dining, coffee = r["per_category"]["Dining"], r["per_category"]["Coffee"]
    assert dining == {"precision": 0.5, "recall": 0.5, "support": 2}   # 1 of 2 predicted, 1 of 2 true
    assert coffee == {"precision": 1.0, "recall": 0.5, "support": 2}   # 1 of 1 predicted, 1 of 2 true
    assert r["per_category"]["Groceries"]["precision"] is None          # never predicted
    assert r["per_category"]["Groceries"]["recall"] is None             # no support
    assert r["confusion"]["Coffee"]["Dining"] == 1
    assert r["confusion"]["Dining"]["Other"] == 1
    assert r["confusion"]["Dining"]["Dining"] == 1


def test_collapse_scores_coffee_as_dining():
    descs, labels = ["STARBUCKS 12"], ["Dining"]
    collapse = ev.load_collapse(ev.COLLAPSE)
    assert collapse == {"Coffee": "Dining", "Gas": "Transport"}
    assert ev.evaluate(descs, labels)["accuracy"] == 0.0
    r = ev.evaluate(descs, labels, collapse)
    assert r["accuracy"] == 1.0
    assert "Coffee" not in r["per_category"]


def test_load_labelled_skips_comments_strips_prefix_drops_exclude(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text(textwrap.dedent("""\
        # comment one
        # comment two with, commas
        source,description,source_label
        v2,[debit] STARBUCKS #12,Restaurants
        v2,[credit] PAYROLL ACME,Income
        v2,[debit]NETFLIX,Subscription
        """), encoding="utf-8")
    m = {"Restaurants": "Dining", "Income": "EXCLUDE", "Subscription": "Subscriptions"}
    d, l, s = ev.load_labelled(p, m, strip_prefix=True, with_source=True)
    assert d == ["STARBUCKS #12", "NETFLIX"]
    assert l == ["Dining", "Subscriptions"]
    assert s == ["v2", "v2"]
    d2, _ = ev.load_labelled(p, m)
    assert d2[0] == "[debit] STARBUCKS #12"   # prefix kept unless asked; '#' in text survives


def test_merchant_token():
    assert ev.merchant_token("[debit] SQ *Blue Bottle 12") == "BLUE"
    assert ev.merchant_token("POS DEBIT TST* Taco Place") == "TACO"
    assert ev.merchant_token("PAYPAL *spotify 55") == "SPOTIFY"
    assert ev.merchant_token("12 34") == ""


def test_floor_invented():
    d, l = ev.load_labelled(ev.INVENTED)
    acc = ev.evaluate(d, l)["accuracy"]
    print(f"\ninvented accuracy {acc:.4f} (floor {INVENTED_FLOOR}, n={len(d)})")
    assert acc >= INVENTED_FLOOR


def test_floor_committed_sample():
    d, l = ev.load_labelled(ev.SAMPLE, ev.load_label_map(ev.LABEL_MAP))
    acc = ev.evaluate(d, l, ev.load_collapse(ev.COLLAPSE))["accuracy"]
    print(f"\nsample accuracy {acc:.4f} (floor {SAMPLE_FLOOR}, n={len(d)})")
    assert acc >= SAMPLE_FLOOR


def test_label_map_is_valid_and_covers_sample():
    m = pd.read_csv(ev.LABEL_MAP, keep_default_na=False)
    allowed = set(ALL_CATEGORIES) | {"EXCLUDE"}
    assert set(m["our_label"]) <= allowed
    assert not m["source_label"].duplicated().any()
    sample = pd.read_csv(ev.SAMPLE, keep_default_na=False)
    assert set(sample["source_label"]) <= set(m["source_label"])


# --- DoDataThings fetch and sample build: no network, fake openers and tmp files ---

import hashlib
import io
import sys


def _tools_on_path(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    for name in ("fetch_dodatathings", "build_dodatathings_sample"):
        sys.modules.pop(name, None)
    import fetch_dodatathings
    import build_dodatathings_sample
    return fetch_dodatathings, build_dodatathings_sample


def test_fetch_one_keeps_file_on_matching_hash(tmp_path, monkeypatch):
    fetch, _ = _tools_on_path(monkeypatch)
    payload = b"description,category\nSTARBUCKS 12,Restaurants\n"
    sha = hashlib.sha256(payload).hexdigest()
    dest = tmp_path / "dodatathings_v1.csv"
    fetch.fetch_one("https://example.invalid/x.csv", dest, sha,
                    opener=lambda url, timeout=60: io.BytesIO(payload))
    assert dest.read_bytes() == payload
    assert not (tmp_path / "dodatathings_v1.csv.part").exists()


def test_fetch_one_wrong_hash_leaves_no_file(tmp_path, monkeypatch):
    fetch, _ = _tools_on_path(monkeypatch)
    payload = b"not the pinned bytes"
    dest = tmp_path / "dodatathings_v1.csv"
    try:
        fetch.fetch_one("https://example.invalid/x.csv", dest, "0" * 64,
                        opener=lambda url, timeout=60: io.BytesIO(payload))
    except fetch.ChecksumError as e:
        assert "SHA256 mismatch" in str(e)
    else:
        raise AssertionError("expected ChecksumError on wrong hash")
    assert not dest.exists()
    assert not (tmp_path / "dodatathings_v1.csv.part").exists()


def test_main_network_failure_prints_one_line_and_returns_1(tmp_path, monkeypatch, capsys):
    fetch, _ = _tools_on_path(monkeypatch)
    import urllib.error

    def failing_opener(url, timeout=60):
        raise urllib.error.URLError("no network")

    assert fetch.main(opener=failing_opener, dest=tmp_path) == 1
    err_lines = [ln for ln in capsys.readouterr().err.splitlines() if ln.strip()]
    assert len(err_lines) == 1
    assert "could not download" in err_lines[0]
    assert list(tmp_path.iterdir()) == []


def test_build_check_rejects_wrong_hash(tmp_path, monkeypatch):
    fetch, build = _tools_on_path(monkeypatch)
    bad = tmp_path / "dodatathings_v1.csv"
    bad.write_bytes(b"tampered rows\n")
    try:
        build.check_external(bad, "dodatathings_v1.csv")
    except fetch.ChecksumError:
        pass
    else:
        raise AssertionError("expected ChecksumError for a file with the wrong hash")
