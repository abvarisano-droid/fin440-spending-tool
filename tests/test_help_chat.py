"""The help chat must ground every common question in a sensible entry (offline), and its prompt must
carry the app map and the question but never a transaction. No network, no key."""
import csv
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import help as helpmod
from core import help_ai

ROOT = Path(__file__).resolve().parent.parent
CTX = {"proof": None, "prices_seen": {}}

HOW_CANCEL = "How do I cancel a subscription?"
PLAYGROUND = "How do I use the Playground with no file?"
FILES = "Which bank files work?"
NOT_RUN = "What does NOT RUN mean?"
WANT_NEED = "What is a want vs a need?"
SHADOW = "What is the Shadow portfolio?"
SAVED = "Is my data saved?"
START = "Where do I start?"
ALL_WANTS = "What is the \"all of your wants\" number?"
FUNDS = "What are VOO and BND?"
EXCEL = "How do I download the Excel workbook?"
CATEGORY = "How do I change a category?"
VERIFIED = "How is this verified?"
PRICES = "When were prices last updated?"
SIXTY_FORTY = "Diversification and 60/40"
COMPOUND = "Time value of money"

# (question, titles of which one must be in the top 3 grounding hits)
PROBES = [
    ("what is a shadow portfolio", {SHADOW}),
    ("how do I upload my bank statement", {FILES, START}),
    ("what file types work", {FILES}),
    ("why is my number different from VOO", {FUNDS, SHADOW}),
    ("what does 60/40 mean", {SIXTY_FORTY}),
    ("how do I cancel a subscription", {HOW_CANCEL}),
    ("what is a want vs a need", {WANT_NEED}),
    ("how are checks verified", {VERIFIED}),
    ("what does the playground do", {PLAYGROUND}),
    ("where do I start", {START}),
    ("how do I change a category", {CATEGORY}),
    ("what is opportunity cost", {SHADOW}),
    ("is my data saved", {SAVED}),
    ("what does NOT RUN mean", {NOT_RUN}),
    ("how do I download the excel", {EXCEL}),
    ("what is compounding", {COMPOUND}),
    ("explain the all of your wants number", {ALL_WANTS}),
    ("what does BND mean", {FUNDS}),
    ("how do I enter an amount without a file", {PLAYGROUND}),
    ("why did prices change today", {PRICES}),
]


def _top3(question: str) -> list[str]:
    return [t for t, _x, _s in help_ai._grounding(question, CTX)[:3]]


def test_there_are_twenty_probe_questions():
    assert len(PROBES) == 20


@pytest.mark.parametrize("question,expected", PROBES)
def test_probe_question_grounds_in_a_relevant_entry(question, expected):
    top = _top3(question)
    assert expected & set(top), f"{question!r}: wanted one of {sorted(expected)}, got {top}"


def test_the_failing_example_question_finds_cancel_first():
    q = "how do I cancel a subscription and see what it would have grown to?"
    assert _top3(q)[0] == HOW_CANCEL


def test_cancel_entry_names_the_exact_path():
    text = next(t for ti, t, _s in help_ai._grounding("cancel a subscription", CTX) if ti == HOW_CANCEL)
    assert "Your money" in text and "Spending breakdown" in text and "Cancel a subscription" in text


def test_how_to_questions_rank_how_to_above_proof_rows():
    titles = [t for t, _x, _s in helpmod.answer("how can I download the excel file", CTX)]
    proof_rows = {e["title"] for e in helpmod.verify_entries(CTX)[1:]}
    assert titles[0] == EXCEL
    assert not proof_rows & set(titles[:3])


def test_what_does_bnd_mean_puts_the_fund_entry_first():
    assert helpmod.answer("what does BND mean", CTX)[0][0] == "What are VOO and BND?"


def test_what_does_60_40_mean_puts_diversification_first():
    assert helpmod.answer("what does 60/40 mean", CTX)[0][0] == "Diversification and 60/40"


def test_verify_words_still_bring_proof_rows_up():
    top = helpmod.answer("which proof check covers the annuity", CTX)[0]
    assert top[2] == "core/proof.py" or "verif" in top[0].lower()


def test_search_box_still_finds_old_entries():
    assert helpmod.answer("annuity due", CTX)[0][0] == "Annuity due"


def test_top_k_is_eight():
    assert help_ai.TOP_K == 8


# ---------- the prompt ----------

def _sample_descriptions() -> list[str]:
    with open(ROOT / "sample_data" / "sample_transactions.csv", newline="", encoding="utf-8") as f:
        return sorted({row["Description"] for row in csv.DictReader(f) if row["Description"]})


def test_app_map_is_short_and_names_the_main_tasks():
    m = help_ai.APP_MAP
    assert len(m) < 1600
    for needle in ("Your money > Spending breakdown", "Cancel a subscription", "Playground", "NOT RUN",
                   "want", "saved"):
        assert needle in m


def test_request_has_app_map_question_and_at_most_eight_entries():
    q = "how do I cancel a subscription and see what it would have grown to?"
    req = help_ai.build_request(q, {"proof": None, "prices_seen": {"VOO": "2026-12-08"}})
    content = req["messages"][0]["content"]
    assert help_ai.APP_MAP in content
    assert q in content
    assert 1 <= content.count("Source:") <= 8
    assert HOW_CANCEL in content


def test_request_never_holds_a_sample_transaction_description():
    descs = _sample_descriptions()
    assert len(descs) > 10
    ctx = {"proof": {"date": "2026-12-09", "passed": 3, "total": 3}, "prices_seen": {"VOO": "2026-12-08"},
           "transactions": [{"description": d} for d in descs], "descriptions": descs}
    for q in ("how do I cancel a subscription", "what is a want vs a need", "is my data saved"):
        blob = json.dumps(help_ai.build_request(q, ctx))
        for d in descs:
            assert d not in blob, d


def test_system_prompt_has_no_tab_name_list_and_keeps_the_refusal():
    s = help_ai.SYSTEM
    for tab in ("How do I...?", "Explain a concept", "When were prices last updated?"):
        assert tab not in s
    assert help_ai.REFUSAL in s
    assert "numbered" in s.lower()
    assert "investment advice" in s.lower()


def test_ask_sends_the_app_map_to_the_client():
    calls = []

    def create(**kw):
        calls.append(kw)
        return SimpleNamespace(content=[SimpleNamespace(text="1. Open Your money > Spending breakdown.")])

    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    out = help_ai.ask("how do I cancel a subscription", CTX, client=client)
    assert out["fallback"] is False
    assert help_ai.APP_MAP in calls[0]["messages"][0]["content"]


def test_nav_matches_streamlit_app_menu():
    import re
    src = (ROOT / "streamlit_app.py").read_text(encoding="utf-8")
    nav, section = [], None
    for line in src.splitlines():
        m = re.match(r'\s*"(Start|Your money|Explore|)": \[', line)
        if m:
            section = m.group(1)
        t = re.search(r'st\.Page\("[^"]+", title="([^"]+)"', line)
        if t and section is not None:
            nav.append((section, t.group(1)))
    assert nav == [(s, t) for s, t, _d in helpmod.NAV]
    # FAQ is its own top-level menu item, last, never inside the Start dropdown.
    assert nav[-1] == ("", "FAQ")
    assert helpmod.page_path("FAQ") == "FAQ"
