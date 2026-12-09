"""The "Ask a question" block in the Need help panel. No real network, no real key.

The key is a test string given through at.secrets; core.help_ai.make_client is swapped for a fake
that records what would have been sent."""
import json
import sys
from types import SimpleNamespace

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from core import help_ai
from core import state

QUESTION = "what is annuity due"
FORM_KEY = "need_help_ai_form"
TEXT_KEY = "need_help_ai_question"
SUBMIT_KEY = "need_help_ai_submit"
SAMPLE_WORDS = ("STARBUCKS", "TRADER JOE", "NETFLIX", "TICKETMASTER", "KROGER")


class FakeClient:
    def __init__(self, text="It is the start-of-period annuity formula.", error=None):
        self.calls = []
        self._text, self._error = text, error
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        return SimpleNamespace(content=[SimpleNamespace(text=self._text)])


def _boom(*_a, **_k):
    raise AssertionError("the help panel must never fetch prices")


def _fake_series(ticker, start):
    return pd.Series(100.0 + pd.RangeIndex(0, 3000).to_numpy() * 0.01,
                     index=pd.bdate_range(start, periods=3000), dtype=float)


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    from core import prices
    monkeypatch.setattr(prices, "fetch_adjusted_close", _fake_series)
    monkeypatch.setattr(prices, "fetch_many", lambda tickers, start: {t: _fake_series(t, start) for t in tickers})
    monkeypatch.setattr(prices, "fetch_history",
                        lambda ticker, years=10: _fake_series(ticker, pd.Timestamp.today() - pd.DateOffset(years=years)))
    monkeypatch.setitem(sys.modules, "yfinance", None)
    st.cache_data.clear()
    yield
    st.cache_data.clear()


@pytest.fixture
def fake(monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(help_ai, "make_client", lambda key: client)
    return client


def _app(key="test-key", **state_values):
    at = AppTest.from_file("../streamlit_app.py", default_timeout=90)
    if key:
        at.secrets["ANTHROPIC_API_KEY"] = key
    for k, v in state_values.items():
        at.session_state[k] = v
    return at.run()


def _ask(at, question=QUESTION):
    at.text_area(key=TEXT_KEY).set_value(question)
    at.button(key=SUBMIT_KEY).click().run()
    assert not at.exception, at.exception
    return at


def _panel_text(at):
    block = at.get_by_key("need_help")
    return "\n".join(m.value for m in block.markdown) + "\n" + "\n".join(c.value for c in block.caption)


def _ai_keys(at):
    return [w.key for kind in ("text_area", "button") for w in getattr(at, kind) if (w.key or "").startswith("need_help_ai_")]


STARTERS = ["How do I cancel a subscription?", "Can I try it without a file?", "Is my data saved?"]


def _starter(at, i):
    return at.button(key=f"need_help_ai_starter_{i}")


def _history_order(text, *needles):
    return [text.index(n) for n in needles]


def test_no_key_draws_nothing_new(fake):
    at = _app(key=None)
    assert not at.exception
    assert TEXT_KEY not in _ai_keys(at) and SUBMIT_KEY not in _ai_keys(at)  # no Ask box without a key
    assert "questions left" not in _panel_text(at)
    assert [_starter(at, i).label for i in range(3)] == STARTERS  # starters show without a key
    assert at.get_by_key("need_help_faq_link")
    assert fake.calls == []


def test_no_key_starter_gives_the_built_in_answer(fake):
    at = _app(key=None)
    _starter(at, 1).click().run()
    assert not at.exception, at.exception
    text = _panel_text(at)
    assert STARTERS[1] in text
    from core import help as helpmod
    entry_text = helpmod.answer(STARTERS[1], {})[0][1]
    assert helpmod._numbered_lines(helpmod._bubble_text(entry_text)) in text  # the entry text, no title run-on
    assert fake.calls == []
    assert "questions left" not in text


def test_no_key_starter_steps_are_separate_lines(fake):
    at = _app(key=None)
    _starter(at, 0).click().run()
    assert not at.exception, at.exception
    text = _panel_text(at)
    assert "?." not in text
    lines = [ln.strip() for ln in text.splitlines()]
    assert any(ln.startswith("1. ") for ln in lines)
    assert any(ln.startswith("2. ") for ln in lines)


def _flow(at):
    """The need_help block in page order: (kind, text) for markdown, caption, button and divider."""
    out = []

    def walk(block):
        for child in block.children.values():
            if hasattr(child, "children"):
                walk(child)
            elif child.type in ("markdown", "caption"):
                out.append((child.type, child.value))
            elif child.type == "button":
                out.append(("button", child.label))
            elif child.type == "divider":
                out.append(("divider", ""))
    walk(at.get_by_key("need_help"))
    return out


def _pos(flow, pred):
    return [i for i, (k, v) in enumerate(flow) if pred(k, v)]


def test_answer_comes_before_starters_and_counter(fake):
    at = _ask(_app())
    flow = _flow(at)
    ans = _pos(flow, lambda k, v: k == "markdown" and "start-of-period annuity formula" in v)[0]
    counter = _pos(flow, lambda k, v: k == "caption" and "questions left" in v)[0]
    assert ans < counter
    assert not _pos(flow, lambda k, v: k == "button" and v in STARTERS)  # key + history: starters hidden


def test_no_key_answer_comes_before_starters(fake):
    at = _app(key=None)
    _starter(at, 1).click().run()
    flow = _flow(at)
    q = _pos(flow, lambda k, v: k == "markdown" and STARTERS[1] in v)[0]
    btn = _pos(flow, lambda k, v: k == "button" and v in STARTERS)
    assert btn and q < min(btn)


def test_oldest_exchange_first_newest_last_no_divider(fake):
    at = _ask(_app(), "what is annuity due")
    _ask(at, "what is xirr")
    flow = _flow(at)
    new = _pos(flow, lambda k, v: "what is xirr" in v)[0]
    old = _pos(flow, lambda k, v: "what is annuity due" in v)[0]
    assert old < new  # chronological: the thread is scrolled to the newest at the bottom
    assert not _pos(flow, lambda k, v: k == "divider")


def test_user_and_answer_bubbles_have_their_own_keys(fake):
    at = _ask(_app(), "what is annuity due")
    _ask(at, "what is xirr")
    assert at.get_by_key("need_help_thread")
    assert "what is annuity due" in at.get_by_key("need_help_msg_user_0").markdown[0].value
    assert "what is xirr" in at.get_by_key("need_help_msg_user_1").markdown[0].value
    assert at.get_by_key("need_help_msg_answer_0").markdown[0].value.strip()
    assert at.get_by_key("need_help_msg_answer_1").markdown[0].value.strip()


def test_bubble_text_is_escaped(fake):
    at = _ask(_app(), "<b>hi</b> & <script>x</script>")
    bubble = at.get_by_key("need_help_msg_user_0").markdown[0].value
    assert "<script>" not in bubble and "<b>" not in bubble


def test_sources_are_one_line_under_the_answer(fake):
    fake._text = "Annuity due is the start-of-period annuity formula."
    at = _ask(_app())
    meta = at.get_by_key("need_help_msg_meta_0")
    assert any(c.value.startswith("Sources:") for c in meta.caption)
    assert "Sources:" not in at.get_by_key("need_help_msg_answer_0").markdown[0].value


def test_builtin_label_sits_under_the_answer_bubble(fake):
    at = _app(key=None)
    _starter(at, 1).click().run()
    meta = at.get_by_key("need_help_msg_meta_0")
    assert any(c.value == "From the built-in help, not AI." for c in meta.caption)


def test_two_starters_give_two_chronological_exchanges(fake):
    at = _app(key=None)
    _starter(at, 0).click().run()
    _starter(at, 1).click().run()
    assert not at.exception, at.exception
    flow = _flow(at)
    first = _pos(flow, lambda k, v: STARTERS[0] in v)[0]
    second = _pos(flow, lambda k, v: STARTERS[1] in v)[0]
    assert first < second


def test_no_key_starter_answer_is_labelled_built_in(fake):
    at = _app(key=None)
    _starter(at, 1).click().run()
    flow = _flow(at)
    assert _pos(flow, lambda k, v: k == "caption" and v == "From the built-in help, not AI.")


def test_ai_answer_is_not_labelled_built_in(fake):
    flow = _flow(_ask(_app()))
    assert not _pos(flow, lambda k, v: "built-in help" in v)


def test_blank_key_draws_nothing_new(fake):
    at = _app(key="   ")
    assert TEXT_KEY not in _ai_keys(at)


def test_key_shows_the_form_above_the_search(fake):
    at = _app()
    assert not at.exception
    assert TEXT_KEY in _ai_keys(at) and SUBMIT_KEY in _ai_keys(at)
    assert at.text_area(key=TEXT_KEY).max_chars == 500
    assert "30 of 30 questions left" in _panel_text(at)
    assert fake.calls == []


def test_only_cited_sources_are_returned():
    client = FakeClient(text="Annuity due means payments at the start of each period.")
    out = help_ai.ask("what is annuity due", {}, client=client)
    assert out["sources"] and all(s.lower() in out["text"].lower() for s in out["sources"])
    assert len(out["sources"]) < len(out["hits"])  # retrieved but not named: dropped


def test_no_sources_when_answer_names_none():
    out = help_ai.ask("what is annuity due", {}, client=FakeClient(text="Payments at the start of the period."))
    assert out["sources"] == []


def test_sources_line_skipped_when_answer_has_one(fake):
    fake._text = "Annuity due pays at the start.\nSources: Annuity due"
    text = _panel_text(_ask(_app()))
    assert text.count("Sources:") == 1


def test_question_is_answered_with_sources(fake):
    fake._text = "Annuity due is the start-of-period annuity formula."
    at = _ask(_app())
    assert len(fake.calls) == 1
    text = _panel_text(at)
    assert "Annuity due is the start-of-period annuity formula." in text
    assert "Sources:" in text and "Annuity due" in text
    assert "29 of 30 questions left" in text


def _blocks(block):
    out = []
    for child in block.children.values():
        if hasattr(child, "children"):
            out.append(child)
            out += _blocks(child)
    return out


def test_input_clears_after_ask(fake):
    # The browser does the clearing; AppTest keeps the typed value. So check the form asks for it.
    at = _ask(_app())
    forms = [b for b in _blocks(at.main) if b.type == "form" and FORM_KEY in b.proto.form.form_id]
    assert forms and all(f.proto.form.clear_on_submit for f in forms)


def test_two_questions_show_oldest_first(fake):
    at = _ask(_app(), "what is annuity due")
    _ask(at, "what is xirr")
    text = _panel_text(at)
    assert "what is xirr" in text and "what is annuity due" in text
    new, old = _history_order(text, "what is xirr", "what is annuity due")
    assert old < new
    assert len(fake.calls) == 2
    assert "28 of 30 questions left" in text


def test_starter_buttons_are_shown(fake):
    at = _app()
    assert [_starter(at, i).label for i in range(3)] == STARTERS


def test_starter_asks_and_adds_to_history(fake):
    at = _app()
    _starter(at, 1).click().run()
    assert not at.exception, at.exception
    text = _panel_text(at)
    assert STARTERS[1] in text
    assert "It is the start-of-period annuity formula." in text
    assert len(fake.calls) == 1
    assert "29 of 30 questions left" in text


def test_starter_and_typed_question_both_stay_in_history(fake):
    at = _app()
    _starter(at, 2).click().run()
    _ask(at, "what is xirr")
    text = _panel_text(at)
    assert STARTERS[2] in text and "what is xirr" in text
    assert "28 of 30 questions left" in text


def test_limit_message_keeps_history_visible(fake):
    at = _ask(_app(**{help_ai.QUESTION_COUNT_KEY: 29}), "what is xirr")
    assert "0 of 30 questions left" in _panel_text(at)
    _ask(at, "one more")
    text = _panel_text(at)
    assert "You have used all 30 questions for this session." in text
    assert "what is xirr" in text
    assert len(fake.calls) == 1


def test_answer_survives_a_rerun(fake):
    at = _ask(_app())
    at.run()
    assert not at.exception
    assert "It is the start-of-period annuity formula." in _panel_text(at)
    assert len(fake.calls) == 1


def test_empty_question_is_ignored(fake):
    at = _ask(_app(), "   ")
    assert fake.calls == []
    assert "30 of 30 questions left" in _panel_text(at)
    assert help_ai.QUESTION_COUNT_KEY not in at.session_state


def test_31st_question_is_refused(fake):
    at = _ask(_app(**{help_ai.QUESTION_COUNT_KEY: 30}))
    assert fake.calls == []
    assert "You have used all 30 questions for this session. The FAQ still works." in _panel_text(at)


def test_30th_question_still_goes_through(fake):
    at = _ask(_app(**{help_ai.QUESTION_COUNT_KEY: 29}))
    assert len(fake.calls) == 1
    assert "0 of 30 questions left" in _panel_text(at)


def test_api_error_falls_back_to_keyword_hits(monkeypatch):
    client = FakeClient(error=RuntimeError("boom"))
    monkeypatch.setattr(help_ai, "make_client", lambda key: client)
    at = _ask(_app())
    text = _panel_text(at)
    assert len(client.calls) == 1
    assert "The AI answer is not available right now." in text
    assert "boom" not in text
    assert "Annuity due" in text  # a keyword hit drawn with _show
    assert "Source: `core/tvm.py (fv_annuity, due)`" in text


def test_earlier_exchanges_stay_drawn_while_the_model_answers(monkeypatch):
    from core import help as helpmod
    drawn, seen_during_ask = [], []
    real_bubble = helpmod._bubble

    def spy_bubble(kind, n, text, raw=False):
        drawn.append((kind, n, text))
        return real_bubble(kind, n, text, raw=raw)

    def slow_ask(question, ctx, **_k):
        seen_during_ask.extend(drawn)  # what is already on screen when the model call starts
        return {"text": "A new answer.", "fallback": False, "hits": [], "sources": []}

    monkeypatch.setattr(helpmod, "_bubble", spy_bubble)
    monkeypatch.setattr(help_ai, "ask", slow_ask)
    old = {"question": "what is xirr", "text": "An old answer.", "fallback": False, "hits": [], "sources": []}
    at = _app(**{helpmod.AI_HISTORY_KEY: [old]})
    drawn.clear()
    _ask(at, "what is annuity due")
    kinds = [(k, n) for k, n, _t in seen_during_ask]
    assert ("user", 0) in kinds and ("answer", 0) in kinds  # the old exchange is still there
    assert ("user", "pending") in kinds  # plus the pending question


def test_sample_statement_text_never_reaches_the_request(fake):
    at = _app()
    at.switch_page("app_pages/upload.py").run()
    at.button(key="use_sample").click().run()
    assert not at.exception, at.exception
    assert at.session_state[state.TX_KEY] is not None  # the fictional sample is loaded
    _ask(at)
    assert len(fake.calls) == 1
    sent = json.dumps(fake.calls[0]).upper()
    for word in SAMPLE_WORDS:
        assert word not in sent, word
