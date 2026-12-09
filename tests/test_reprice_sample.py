"""tools/reprice_sample.py: reprices the fictional sample with the app's own engines and rewrites
docs/PRICES-AS-OF.md plus one marked block of docs/WRITEUP.md. No network: prices are fakes."""

import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import reprice_sample as rs  # noqa: E402
from core.portfolios import PRESETS  # noqa: E402
from core.prices import SHADOW_CHIPS  # noqa: E402

ET = "America/New_York"
START, END_A, END_B = "2026-04-27", "2026-12-04", "2026-12-07"
START_MARK, END_MARK = "<!-- PRICES:START -->", "<!-- PRICES:END -->"

BEFORE = "# Write-up\n\nintro line\n\n## 5. Output\n- **Spending:** text\n"
OLD_BLOCK = (
    "- **Shadow portfolio (wants only), priced as of Dec 1, 2026 closes:** old text\n"
    "  `[ASHTON: reprice on submission day]`\n"
    "  Over a short window, which fund wins is mostly luck, so the Roth uses long-run averages.\n"
)
AFTER = "- **Roth:**\n  - kept exactly\n"


def _writeup(block=OLD_BLOCK):
    return f"{BEFORE}{START_MARK}\n{block}{END_MARK}\n{AFTER}"


def _series(seed, end, drift=0.0004):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(START, end)
    return pd.Series(100 * np.cumprod(1 + rng.normal(drift, 0.01, len(idx))), index=idx)


def make_fetcher(end):
    seeds = {"VOO": 1, "BND": 2, "SCHD": 3, "XLV": 4, "QQQ": 5, "GLD": 6}

    def fetch(ticker, start):
        return _series(seeds[ticker], end)
    return fetch


def expected_names():
    chips = [f"{t} ({label})" for t, label in SHADOW_CHIPS.items()]
    return chips + list(PRESETS) + ["Exact $150/month into VOO"]


def _wants(root):
    _, spend = rs.load_sample(root / "sample_data" / "sample_transactions.csv")
    return spend[spend["discretionary"]]


@pytest.fixture
def root(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "sample_data").mkdir()
    shutil.copy(REPO / "sample_data" / "sample_transactions.csv", tmp_path / "sample_data")
    (tmp_path / "docs" / "WRITEUP.md").write_text(_writeup(), encoding="utf-8")
    return tmp_path


NOW_LATE = pd.Timestamp("2026-12-08 20:00", tz=ET)


def _read(root, name):
    return (root / "docs" / name).read_text(encoding="utf-8")


def test_new_date_updates_both_files_and_only_the_block_changes(root):
    code = rs.run(root, fetcher=make_fetcher(END_A), now=NOW_LATE)
    assert code == 0
    prices = _read(root, "PRICES-AS-OF.md")
    assert "Priced as of Dec 4, 2026 closes" in prices
    assert "8 of 8 checks pass" in prices
    assert "tools/reprice_sample.py" in prices
    assert "Price date" in prices
    for label in expected_names():
        assert f"| {label} |" in prices
    text = _read(root, "WRITEUP.md")
    head, rest = text.split(START_MARK + "\n")
    block, tail = rest.split(END_MARK + "\n")
    assert head == BEFORE and tail == AFTER
    assert "priced as of Dec 4, 2026 closes" in block
    assert "ASHTON" not in block
    assert "docs/PRICES-AS-OF.md" in block
    assert "mostly luck" in block
    assert "60/40 VOO/BND" in block
    for t in SHADOW_CHIPS:
        assert f"{t} " in block.split("mostly luck")[1]


def test_row_names_follow_the_app_constants(root):
    rows = rs.build_rows(_wants(root), {t: _series(i + 1, END_A) for i, t in enumerate(
        ["VOO", "BND", "SCHD", "XLV", "QQQ", "GLD"])})
    assert [r["name"] for r in rows] == expected_names()
    assert all(r["price_date"] == pd.Timestamp(END_A) for r in rows)


def test_a_failed_fetch_exits_nonzero_and_writes_nothing(root, capsys):
    good = make_fetcher(END_A)

    def flaky(ticker, start):
        if ticker == "XLV":
            raise RuntimeError("Could not download prices for XLV")
        return good(ticker, start)

    w0 = (root / "docs" / "WRITEUP.md").read_bytes()
    assert rs.run(root, fetcher=flaky, now=NOW_LATE) != 0
    assert "XLV" in capsys.readouterr().out
    assert not (root / "docs" / "PRICES-AS-OF.md").exists()
    assert (root / "docs" / "WRITEUP.md").read_bytes() == w0


def test_an_empty_fetch_exits_nonzero_and_writes_nothing(root, capsys):
    good = make_fetcher(END_A)

    def empty(ticker, start):
        return good(ticker, start).iloc[0:0] if ticker == "GLD" else good(ticker, start)

    w0 = (root / "docs" / "WRITEUP.md").read_bytes()
    assert rs.run(root, fetcher=empty, now=NOW_LATE) != 0
    assert "GLD" in capsys.readouterr().out
    assert not (root / "docs" / "PRICES-AS-OF.md").exists()
    assert (root / "docs" / "WRITEUP.md").read_bytes() == w0


def test_same_date_run_leaves_both_files_byte_identical(root):
    assert rs.run(root, fetcher=make_fetcher(END_A), now=NOW_LATE) == 0
    p0 = (root / "docs" / "PRICES-AS-OF.md").read_bytes()
    w0 = (root / "docs" / "WRITEUP.md").read_bytes()
    assert rs.run(root, fetcher=make_fetcher(END_A), now=NOW_LATE) == 0
    assert (root / "docs" / "PRICES-AS-OF.md").read_bytes() == p0
    assert (root / "docs" / "WRITEUP.md").read_bytes() == w0


def test_later_date_after_a_first_run_updates_again(root):
    rs.run(root, fetcher=make_fetcher(END_A), now=NOW_LATE)
    assert rs.run(root, fetcher=make_fetcher(END_B), now=NOW_LATE) == 0
    assert "Priced as of Dec 7, 2026 closes" in _read(root, "PRICES-AS-OF.md")


def test_failed_check_exits_nonzero_and_writes_nothing(root, monkeypatch):
    real = rs.proof.run_checks

    def bad(*a, **k):
        checks = real(*a, **k)
        checks[0].app += 5.0  # break the first check
        return checks

    monkeypatch.setattr(rs.proof, "run_checks", bad)
    w0 = (root / "docs" / "WRITEUP.md").read_bytes()
    assert rs.run(root, fetcher=make_fetcher(END_A), now=NOW_LATE) == 1
    assert not (root / "docs" / "PRICES-AS-OF.md").exists()
    assert (root / "docs" / "WRITEUP.md").read_bytes() == w0


def test_missing_markers_is_an_error_and_writes_nothing(root):
    (root / "docs" / "WRITEUP.md").write_text(BEFORE + OLD_BLOCK + AFTER, encoding="utf-8")
    w0 = (root / "docs" / "WRITEUP.md").read_bytes()
    assert rs.run(root, fetcher=make_fetcher(END_A), now=NOW_LATE) == 2
    assert not (root / "docs" / "PRICES-AS-OF.md").exists()
    assert (root / "docs" / "WRITEUP.md").read_bytes() == w0


def test_todays_bar_before_the_close_is_dropped():
    s = _series(1, "2026-12-08")  # last bar is Tue Dec 8
    midday = pd.Timestamp("2026-12-08 11:00", tz=ET)
    assert rs.drop_intraday(s, midday).index[-1] == pd.Timestamp("2026-12-07")


def test_todays_bar_is_kept_after_the_close_and_older_bars_always():
    s = _series(1, "2026-12-08")
    assert rs.drop_intraday(s, pd.Timestamp("2026-12-08 16:15", tz=ET)).index[-1] == pd.Timestamp("2026-12-08")
    assert rs.drop_intraday(s, pd.Timestamp("2026-12-09 09:00", tz=ET)).index[-1] == pd.Timestamp("2026-12-08")


def test_run_drops_an_intraday_bar_so_the_date_is_the_prior_close(root):
    midday = pd.Timestamp("2026-12-07 11:00", tz=ET)
    assert rs.run(root, fetcher=make_fetcher("2026-12-07"), now=midday) == 0
    assert "Priced as of Dec 4, 2026 closes" in _read(root, "PRICES-AS-OF.md")
