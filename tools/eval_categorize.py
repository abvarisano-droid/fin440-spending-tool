"""Evaluate core.categorize.categorize_one against labelled description sets.

Importable (load_labelled, evaluate, merchant_token) and a CLI:
    python tools/eval_categorize.py
    python tools/eval_categorize.py --file PATH --map PATH [--strip-prefix] [--collapse PATH]

The sets used here are synthetic or invented. The numbers are NOT real-world accuracy.
Dev tool only; the app never imports it.
"""

from __future__ import annotations

import argparse
import io
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.categorize import ALL_CATEGORIES, categorize_one  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"
EXTERNAL = FIXTURES / "external"
INVENTED = FIXTURES / "categorize_invented.csv"
SAMPLE = FIXTURES / "categorize_dodatathings_sample.csv"
LABEL_MAP = FIXTURES / "dodatathings_label_map.csv"
COLLAPSE = FIXTURES / "dodatathings_prediction_collapse.csv"
COLLAPSE_NOTE = "Coffee scored as Dining, Gas as Transport (source has no such labels)"
EXCLUDE = "EXCLUDE"

_PREFIX = re.compile(r"^\s*\[(?:debit|credit)\]\s*", re.IGNORECASE)
_PROCESSORS = re.compile(
    r"^\s*(?:SQ\s*\*|TST\s*\*|POS\s+DEBIT|DEBIT\s+CARD\s+PURCHASE|PAYPAL\s*\*)\s*",
    re.IGNORECASE)
_TOKEN = re.compile(r"[A-Za-z]{3,}")


def load_label_map(path) -> dict[str, str]:
    """Read a source_label,our_label CSV into a dict."""
    df = pd.read_csv(path, keep_default_na=False)
    return dict(zip(df["source_label"], df["our_label"]))


def load_collapse(path) -> dict[str, str]:
    """Read an our_prediction,scored_as CSV into a dict. For sources whose label set is
    coarser than ours: each of our predictions is mapped through it before scoring."""
    df = pd.read_csv(path, keep_default_na=False)
    return dict(zip(df["our_prediction"], df["scored_as"]))


def load_labelled(path, label_map=None, strip_prefix=False, with_source=False):
    """Read a labelled CSV. Leading lines starting with `#` are skipped (by hand, because
    descriptions can contain `#`). The file needs a `description` column and either `label`
    (our category names) or `source_label` (translated through label_map; a bare `category`
    column is treated as source_label). EXCLUDE rows are dropped. strip_prefix removes a
    leading [debit]/[credit]. Returns (descriptions, labels), plus a sources list when
    with_source is True (the `source` column, or empty strings if the file has none)."""
    lines = Path(path).read_text(encoding="utf-8").splitlines(keepends=True)
    start = 0
    while start < len(lines) and lines[start].startswith("#"):
        start += 1
    df = pd.read_csv(io.StringIO("".join(lines[start:])), keep_default_na=False, dtype=str)
    if "label" in df.columns:
        labels = df["label"]
    else:
        col = "source_label" if "source_label" in df.columns else "category"
        if col not in df.columns:
            raise ValueError("file needs a label or source_label column")
        if label_map is None:
            raise ValueError("source_label column needs a label_map")
        missing = sorted(set(df[col]) - set(label_map))
        if missing:
            raise ValueError(f"no map row for source labels: {missing}")
        labels = df[col].map(label_map)
    descriptions = df["description"]
    if strip_prefix:
        descriptions = descriptions.map(lambda s: _PREFIX.sub("", s))
    keep = (labels != EXCLUDE).to_numpy()
    descs = descriptions[keep].tolist()
    labs = labels[keep].tolist()
    if with_source:
        srcs = df["source"][keep].tolist() if "source" in df.columns else [""] * len(descs)
        return descs, labs, srcs
    return descs, labs


def evaluate(descriptions, labels, collapse=None) -> dict:
    """Score categorize_one. Returns n, accuracy, per_category {cat: {precision, recall,
    support}} (None where undefined, e.g. precision with no predictions), confusion
    {true: {predicted: count}} and other_share (share of rows predicted Other). collapse is an
    optional {our_prediction: scored_as} dict applied to each prediction before scoring, so
    categories that only exist before the collapse drop out of the table."""
    preds = [categorize_one(d) for d in descriptions]
    if collapse:
        preds = [collapse.get(p, p) for p in preds]
    n = len(preds)
    cats = [c for c in ALL_CATEGORIES if not (collapse and c in collapse and c != collapse[c])]
    for x in list(labels) + preds:
        if x not in cats:
            cats.append(x)
    confusion = {t: {p: 0 for p in cats} for t in cats}
    for t, p in zip(labels, preds):
        confusion[t][p] += 1
    per = {}
    for c in cats:
        tp = confusion[c][c]
        support = sum(confusion[c].values())
        predicted = sum(confusion[t][c] for t in cats)
        per[c] = {"precision": tp / predicted if predicted else None,
                  "recall": tp / support if support else None,
                  "support": support}
    correct = sum(1 for t, p in zip(labels, preds) if t == p)
    return {"n": n,
            "accuracy": correct / n if n else None,
            "per_category": per,
            "confusion": confusion,
            "other_share": sum(1 for p in preds if p == "Other") / n if n else None}


def merchant_token(description: str) -> str:
    """Rough merchant key: strip a leading [debit]/[credit], drop processor prefixes
    (SQ *, TST*, POS DEBIT, DEBIT CARD PURCHASE, PAYPAL *), then return the first
    alphabetic token of 3 or more letters, uppercased ("" if none)."""
    s = _PREFIX.sub("", description)
    while True:
        t = _PROCESSORS.sub("", s, count=1)
        if t == s:
            break
        s = t
    m = _TOKEN.search(s)
    return m.group(0).upper() if m else ""


def _fmt(x) -> str:
    return "  n/a" if x is None else f"{x:5.3f}"


def format_report(title: str, result: dict, note: str = "") -> str:
    out = [f"=== {title} ==="]
    if note:
        out.append(note)
    out += [
           f"rows: {result['n']}   accuracy: {_fmt(result['accuracy'])}   "
           f"share predicted Other: {_fmt(result['other_share'])}"]
    if not result["n"]:
        return "\n".join(out)
    per = result["per_category"]
    shown = [c for c in per if per[c]["support"] or
             any(result["confusion"][t][c] for t in per)]
    out.append(f"{'category':<22}{'prec':>7}{'recall':>8}{'support':>9}")
    for c in shown:
        out.append(f"{c:<22}{_fmt(per[c]['precision']):>7}{_fmt(per[c]['recall']):>8}"
                   f"{per[c]['support']:>9}")
    cm = pd.DataFrame(result["confusion"]).T.loc[shown, shown]
    cm.index.name = "true / predicted"
    out.append("confusion matrix (rows true, columns predicted):")
    out.append(cm.to_string())
    return "\n".join(out)


def report(title, descriptions, labels, collapse=None) -> dict:
    result = evaluate(descriptions, labels, collapse)
    print(format_report(title, result, COLLAPSE_NOTE if collapse else ""))
    print()
    return result


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--file", help="labelled CSV to score instead of the built-in sets")
    ap.add_argument("--map", help="label map CSV (source_label,our_label)")
    ap.add_argument("--strip-prefix", action="store_true")
    ap.add_argument("--collapse", help="prediction collapse CSV (our_prediction,scored_as); "
                                       "default is the DoDataThings one for its reports")
    args = ap.parse_args(argv)

    print("NOTE: these sets are synthetic or invented. The numbers are NOT real-world accuracy.\n")
    label_map = load_label_map(args.map or LABEL_MAP)
    collapse = load_collapse(args.collapse or COLLAPSE)
    if args.file:
        d, l = load_labelled(args.file, label_map, args.strip_prefix)
        report(f"custom file {args.file}", d, l, collapse if args.collapse else None)
        return

    d, l = load_labelled(INVENTED)
    report("invented set (tests/fixtures/categorize_invented.csv)", d, l)

    d, l, s = load_labelled(SAMPLE, label_map, with_source=True)
    for src in ("v1", "v2"):
        idx = [i for i, x in enumerate(s) if x == src]
        report(f"DoDataThings sample, {src} part",
               [d[i] for i in idx], [l[i] for i in idx], collapse)

    v1p, v2p = EXTERNAL / "dodatathings_v1.csv", EXTERNAL / "dodatathings_v2.csv"
    v1 = v2 = None
    if v1p.exists():
        v1 = load_labelled(v1p, label_map)
        report("full v1 (synthetic, all rows)", *v1, collapse)
    if v2p.exists():
        v2 = load_labelled(v2p, label_map, strip_prefix=True)
        report("full v2 (synthetic, same generator as v1, not merchant-disjoint)", *v2, collapse)
    if v1 and v2:
        seen = {merchant_token(x) for x in v1[0]}
        idx = [i for i, x in enumerate(v2[0]) if merchant_token(x) not in seen]
        report("v2 merchant-disjoint (merchant_token never appears in v1)",
               [v2[0][i] for i in idx], [v2[1][i] for i in idx], collapse)


if __name__ == "__main__":
    main()
