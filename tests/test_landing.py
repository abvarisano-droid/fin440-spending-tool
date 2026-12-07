"""Headless tests for the landing pages (Home, How to use) and the amount-first flow.

Prices are faked, so none of these need the network. The same fake feeds every page, which lets the
tests compare Home with the Playground (the same price path) without a live Yahoo call.
"""
import base64
import re
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import core.prices as prices
from core import invest, playground as pg, state, tvm
from core.suggest import suggest_monthly

HOME = "app_pages/home.py"
GUIDE = "app_pages/guide.py"
UPLOAD = "app_pages/upload.py"

TRUST_LINE = "Your file is held only for this session and never saved."     # beside the Upload button
PRIVACY_NOTE = ("Your file is kept in this session's memory on the server and is never saved. Only fund tickers "
                "and dates go to Yahoo Finance for prices. Fonts load from Google Fonts.")     # the footer, in full
SAMPLE_LABEL = "Use the sample statement"
CARD_TITLE = "Or try it with practice money"
ROOT = Path(__file__).resolve().parent.parent
DISCLAIMER = ("A FIN 440 class project, for learning only. Not financial advice. Past returns don't promise "
              "future ones.")
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")


@pytest.fixture
def fake_prices(monkeypatch):
    def fake(ticker, start):
        slope = {"VOO": 0.05, "QQQ": 0.07, "BND": 0.01}.get(ticker, 0.02)
        return pd.Series(100.0 + pd.RangeIndex(0, 2000).to_numpy() * slope,
                         index=pd.bdate_range(start, periods=2000), dtype=float)

    monkeypatch.setattr(prices, "fetch_adjusted_close", fake)
    monkeypatch.setattr(prices, "fetch_history",
                        lambda t, years: fake(t, pd.Timestamp.today() - pd.DateOffset(years=years)))


def _app(timeout=90):
    return AppTest.from_file("../streamlit_app.py", default_timeout=timeout).run()


def _metrics(at):
    return {m.label: m.value for m in at.metric}


def _text(at):
    return " ".join(m.value for m in list(at.markdown) + list(at.caption) + list(at.subheader))


def _labels(at, kind):
    return [e.proto.label for e in at.get(kind)]


def _home_with_sample():
    at = _app()
    at.button(key="home_sample").click().run()
    assert not at.exception and "transactions" in at.session_state
    at.switch_page(HOME).run()       # the sample button opens Spending; the tests below start back on Home
    assert not at.exception
    return at


# --- the two new pages render ---------------------------------------------------------------------

def test_home_is_the_default_page_and_renders(fake_prices):
    at = _app()
    assert not at.exception and not at.error, [e.value for e in at.error]
    assert [t.value for t in at.title] == ["Welcome to Spend Shadow"]
    assert not [b for b in at.button if b.key == "use_sample"]      # that button lives on Upload now
    assert {"Go to Upload", "Try the Playground", "See the Proof page"} <= set(_labels(at, "page_link"))


def test_home_has_exactly_one_primary_button_and_it_uploads(fake_prices):
    at = _app()
    primaries = [b.label for b in at.button if b.proto.type == "primary"]
    assert primaries == ["Upload your bank file"]
    at.button(key="home_upload").click().run()
    assert not at.exception
    assert [t.value for t in at.title] == ["Upload your transactions"]


def test_sample_statement_button_loads_the_fictional_sample_and_opens_spending(fake_prices):
    at = _app()
    sample = next(b for b in at.button if b.key == "home_sample")
    assert sample.label == SAMPLE_LABEL and sample.proto.type != "primary"
    sample.click().run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    assert at.session_state["source_name"] == "Sample data (fictional)"
    assert at.session_state["is_builtin_sample"] is True
    assert [t.value for t in at.title] == ["Spending breakdown"]


def test_home_and_upload_name_the_sample_button_the_same(fake_prices):
    at = _app()
    home = [b.label for b in at.button if b.key == "home_sample"]
    at.switch_page(UPLOAD).run()
    upload = [b.label for b in at.button if b.key == "use_sample"]
    assert home == upload == [SAMPLE_LABEL]


def test_card_is_titled_practice_money_and_the_old_title_is_gone(fake_prices):
    at = _app()
    assert CARD_TITLE in [s.value for s in at.subheader]
    assert "Just enter an amount" not in [s.value for s in at.subheader]


def test_home_shows_the_trust_line_the_privacy_note_and_the_disclaimer(fake_prices):
    text = _text(_app())
    assert TRUST_LINE in text
    assert PRIVACY_NOTE in text
    assert DISCLAIMER in text
    assert "nothing is sent" not in text.lower()    # tickers go to Yahoo Finance, so that would be false


def test_how_to_use_renders_steps_files_faq_and_links():
    at = _app()
    at.switch_page(GUIDE).run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    text = _text(at)
    heads = [s.value for s in at.subheader if s.value.startswith(("Pick", "Load", "Read", "See", "Check"))]
    assert len(heads) >= 5
    assert not any("Step " in h for h in heads)     # the CSS badge draws the number
    for word in ("1.234,56", "Bank of America", "Wells Fargo", "skipped"):
        assert word in text
    for q in ("No bank file?", "Is my data saved?", "Where do prices come from?", "NOT RUN"):
        assert any(q in e.label for e in at.expander), q
    assert {"Home", "Upload", "Playground", "Proof"} <= set(_labels(at, "page_link"))


def test_how_to_use_hosts_the_one_howto_video_and_upload_no_longer_does(monkeypatch, tmp_path):
    clip = tmp_path / "landing-howto.mp4"
    clip.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    monkeypatch.setattr(state, "TUTORIAL_VIDEO", clip)
    at = _app()
    at.switch_page(GUIDE).run()
    assert len(at.get("video")) == 1
    at.switch_page(UPLOAD).run()
    assert not at.exception and not at.get("video")


def test_guide_shows_a_screenshot_only_when_the_file_exists(monkeypatch, tmp_path):
    (tmp_path / "step-1.png").write_bytes(PNG_1X1)
    monkeypatch.setattr(state, "GUIDE_DIR", tmp_path)
    monkeypatch.setattr(state, "TUTORIAL_VIDEO", tmp_path / "none.mp4")    # the real clip and its poster are not under test here
    at = _app()
    at.switch_page(GUIDE).run()
    assert not at.exception
    assert len(at.get("image")) == 1
    # a caption becomes the img alt text (CSS hides the visible caption), so no screenshot has an empty alt
    assert at.get("image")[0].proto.imgs[0].caption == "Screenshot: Pick a start"
    # Streamlit renders alt="0" (the index), so a small script copies the caption into the alt
    assert any("stImageCaption" in h.proto.body and h.proto.unsafe_allow_javascript for h in at.get("html"))


@pytest.mark.parametrize("n", [1, 2, 3, 4, 5])
def test_guide_step_screenshots_are_1280_by_800_pngs(n):
    import struct
    head = (ROOT / "assets" / "guide" / f"step-{n}.png").read_bytes()[:24]
    assert head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR"
    assert struct.unpack(">II", head[16:24]) == (1280, 800)


# --- the hero media ---------------------------------------------------------------------------------

def test_demo_video_is_muted_and_plays_once_only_when_half_in_view(monkeypatch, tmp_path):
    clip = tmp_path / "landing-demo.mp4"
    clip.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    monkeypatch.setattr(state, "DEMO_VIDEO", clip)
    at = _app()
    assert not at.exception
    video = at.get("video")
    assert len(video) == 1
    assert video[0].proto.muted and not video[0].proto.loop and not video[0].proto.autoplay
    # st.video cannot set playsinline (iPhones would open it full screen) or start at 50% in view,
    # so a small script does both
    scripts = [h.proto for h in at.get("html") if "playsInline" in h.proto.body]
    assert len(scripts) == 1 and scripts[0].unsafe_allow_javascript
    body = scripts[0].body
    assert "home_media" in body and ".play()" in body
    assert "IntersectionObserver" in body and "threshold: 0.5" in body
    assert "loop = true" not in body and "autoplay = true" not in body


def test_hero_draws_the_poster_after_the_video_for_reduced_motion(monkeypatch, tmp_path):
    clip = tmp_path / "landing-demo.mp4"
    clip.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    (tmp_path / "poster.png").write_bytes(PNG_1X1)
    monkeypatch.setattr(state, "DEMO_VIDEO", clip)
    monkeypatch.setattr(state, "LANDING_POSTER", tmp_path / "poster.png")
    at = _app()
    assert not at.exception
    assert len(at.get("video")) == 1 and len(at.get("image")) == 1
    assert at.get("image")[0].proto.imgs[0].caption == "Still from the demo"     # the img alt text
    assert any("stImageCaption" in h.proto.body and h.proto.unsafe_allow_javascript for h in at.get("html"))


def test_alt_script_only_touches_the_landing_images_and_stops_observing_when_done():
    js = state.ALT_FROM_CAPTION_JS
    assert "st-key-home_media" in js and "st-key-guide_step_" in js      # scoped to our own images
    assert "querySelectorAll('[data-testid=\"stImage\"]')" not in js     # never every image on the page
    assert "disconnect()" in js                                          # stops once the alts are set
    assert "window.__ssAlt" in js                                        # the window guard stays


def test_alt_script_guard_is_its_own_watcher_so_an_old_timeout_cannot_clear_a_newer_one():
    js = state.ALT_FROM_CAPTION_JS
    assert "window.__ssAlt = watcher" in js                              # the guard is this watcher
    assert "window.__ssAlt = true" not in js                             # never a bare flag
    assert "if (window.__ssAlt === watcher) window.__ssAlt = null;" in js  # reset only when still current
    assert js.index("watcher.disconnect()") < js.index("window.__ssAlt === watcher")  # always disconnects


def test_playsinline_script_does_not_stack_observers_on_a_revisit(monkeypatch, tmp_path):
    clip = tmp_path / "landing-demo.mp4"
    clip.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    monkeypatch.setattr(state, "DEMO_VIDEO", clip)
    body = next(h.proto.body for h in _app().get("html") if "playsInline" in h.proto.body)
    assert "window.__ssInline" in body        # one observer per tab, however often Home is visited


def test_playsinline_script_gives_the_demo_video_an_accessible_name(monkeypatch, tmp_path):
    clip = tmp_path / "landing-demo.mp4"
    clip.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    monkeypatch.setattr(state, "DEMO_VIDEO", clip)
    body = next(h.proto.body for h in _app().get("html") if "playsInline" in h.proto.body)
    assert "How Spend Shadow works: a short video, about a minute and a half, muted until you tap it" in body and "aria-label" in body


PREVIEW_CAPTION = "Preview: an example, not your numbers"


def test_stylesheet_keeps_the_delta_on_one_line_on_a_phone():
    css = (Path(__file__).resolve().parent.parent / "styles.css").read_text(encoding="utf-8")
    phone = css[css.index("@media (max-width: 640px)"):]
    assert 'stMetricDelta"]' in phone and "white-space: nowrap" in phone


def test_preview_label_is_no_overlay_on_the_video_frame():
    css = (Path(__file__).resolve().parent.parent / "styles.css").read_text(encoding="utf-8")
    assert "Preview" not in css
    assert not re.search(r"home_media[^{]*::(before|after)", css)


def test_home_shows_the_preview_sentence_as_a_caption_under_the_video(monkeypatch, tmp_path):
    clip = tmp_path / "landing-demo.mp4"
    clip.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    monkeypatch.setattr(state, "DEMO_VIDEO", clip)
    at = _app()
    assert not at.exception
    assert PREVIEW_CAPTION in [c.value for c in at.caption]


def _path_to_caption(block, text, path=()):
    key = getattr(block, "key", None)
    here = path + ((key,) if key else ())
    for child in getattr(block, "children", {}).values():
        if getattr(child, "value", None) == text and getattr(child, "type", "") == "caption":
            return here
        found = _path_to_caption(child, text, here)
        if found is not None:
            return found
    return None


def test_preview_caption_sits_beside_the_frame_not_inside_it(monkeypatch, tmp_path):
    clip = tmp_path / "landing-demo.mp4"
    clip.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    monkeypatch.setattr(state, "DEMO_VIDEO", clip)
    at = _app()
    path = _path_to_caption(at.main, PREVIEW_CAPTION)
    assert path is not None
    assert "home_media_col" in path and "home_below" in path
    assert "home_media" not in path    # a sibling after the frame, not a child of the 16:9 box


def test_home_media_children_are_not_flexed_or_padded_so_the_clip_fills_the_frame():
    css = (Path(__file__).resolve().parent.parent / "styles.css").read_text(encoding="utf-8")
    assert ".st-key-home_media > [data-testid=\"stElementContainer\"]:has" not in css    # no caption carve-out inside the frame
    start = css.index('.st-key-home_media > [data-testid="stElementContainer"] {')
    rule = css[start:css.index("}", start)]
    assert "flex" not in rule and "height: 100%" in rule


def test_preview_caption_is_small_and_muted_under_the_frame():
    css = (Path(__file__).resolve().parent.parent / "styles.css").read_text(encoding="utf-8")
    start = css.index('.st-key-home_media_note [data-testid="stCaptionContainer"] {')
    rule = css[start:css.index("}", start)]
    assert "var(--ss-muted)" in rule and "font-size: 0.85rem" in rule


def test_home_has_no_preview_caption_without_the_video(monkeypatch, tmp_path):
    monkeypatch.setattr(state, "DEMO_VIDEO", tmp_path / "none.mp4")
    monkeypatch.setattr(state, "LANDING_POSTER", tmp_path / "none.png")
    assert PREVIEW_CAPTION not in [c.value for c in _app().caption]


def test_step_links_are_a_44px_flex_row_at_every_width():
    css = (Path(__file__).resolve().parent.parent / "styles.css").read_text(encoding="utf-8")
    start = css.index('\n[class*="st-key-home_step_"] a {')    # at line start: a top-level rule, not inside @media
    rule = css[start:css.index("}", start)]
    assert "display: flex" in rule and "align-items: center" in rule and "min-height: 44px" in rule


def test_hero_shows_no_video_and_no_big_tutorial_when_the_files_are_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(state, "DEMO_VIDEO", tmp_path / "none.mp4")
    monkeypatch.setattr(state, "LANDING_POSTER", tmp_path / "none.png")
    at = _app()
    assert not at.exception
    assert not at.get("video") and not at.get("image")


def test_hero_shows_the_poster_when_there_is_no_video(monkeypatch, tmp_path):
    (tmp_path / "poster.png").write_bytes(PNG_1X1)
    monkeypatch.setattr(state, "DEMO_VIDEO", tmp_path / "none.mp4")
    monkeypatch.setattr(state, "LANDING_POSTER", tmp_path / "poster.png")
    at = _app()
    assert not at.get("video") and len(at.get("image")) == 1


# --- the amount card, no file ---------------------------------------------------------------------

def test_typed_amount_in_funds_gives_a_projection_and_is_remembered(fake_prices):
    at = _app()
    assert at.number_input(key="home_once").value == 1000 and at.number_input(key="home_monthly").value == 100
    assert not any("Suggested from your file" in c.value for c in at.caption)     # no file, no suggestion
    at.number_input(key="home_once").set_value(2000).run()
    at.number_input(key="home_monthly").set_value(50).run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    assert at.session_state["amount_once"] == 2000 and at.session_state["amount_monthly"] == 50
    assert at.session_state["amount_touched"] is True
    n = len(pg.practice_buys(pg.start_date(5), pd.Timestamp.today().normalize(), 2000, 50)) - 1
    m = _metrics(at)
    assert m["You put in"] == f"${2000 + 50 * n:,.0f}"
    assert m["Worth today"].startswith("$") and m["Worth today"] != "$0"
    assert not any("Suggested from your file" in c.value for c in at.caption)


def test_funds_result_says_it_is_a_look_back_with_plain_dates(fake_prices):
    at = _app()
    note = next(c.value for c in at.caption if "Priced as of" in c.value)
    assert "look-back" in note and "not a forecast" in note
    assert note.endswith("Past returns don't promise future ones.")
    assert re.search(r"Priced as of [A-Z][a-z]{2} [1-9]\d?, \d{4}", note)          # Dec 2, never Dec 02
    put_in = next(m for m in at.metric if m.label == "You put in")
    assert not re.search(r" 0\d,", put_in.help or "")


def test_amount_card_does_not_repeat_the_hero_lede(fake_prices):
    assert not any("No file needed" in c.value for c in _app().caption)


def test_home_funds_result_matches_the_playground_price_path(fake_prices):
    at = _app()                                    # untouched: $1,000 once + $100 a month, VOO, 5 years
    home = _metrics(at)
    at.switch_page("app_pages/playground.py").run()
    play_put_in = next(m.value for m in at.metric if m.label == "You put in")     # the ETF row comes first
    assert home["You put in"] == play_put_in
    assert home["Worth today"] == _metrics(at)["In VOO"]


def test_home_roth_uses_the_roth_engine_and_states_the_assumptions(fake_prices):
    at = _app()
    at.number_input(key="home_once").set_value(500).run()
    at.number_input(key="home_monthly").set_value(150).run()
    at.session_state["home_into"] = "Roth"
    at.run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    proj = tvm.roth_projection(21, 65, 150.0, 0.07, 500.0)
    m = _metrics(at)
    assert m["At 65"] == f"${proj['balance'].iloc[-1]:,.0f}"
    assert m["You put in"] == f"${proj['total_contributed'].iloc[-1] + 500:,.0f}"
    text = _text(at).replace("\\$", "$")
    assert "assumed" in text.lower() and "7%" in text
    assert "$7,500" in text and "$8,600" in text and "IRS Notice 2025-67" in text


def test_home_roth_applies_the_ira_cap(fake_prices):
    at = _app()
    at.number_input(key="home_monthly").set_value(2000).run()
    at.session_state["home_into"] = "Roth"
    at.run()
    proj = tvm.roth_projection(21, 65, 2000.0, 0.07, 1000.0)           # the engine caps it at $625
    assert _metrics(at)["At 65"] == f"${proj['balance'].iloc[-1]:,.0f}"


# --- the amount carries across pages --------------------------------------------------------------

def test_typed_amount_prefills_playground_and_roth_own_numbers(fake_prices):
    at = _app()
    at.number_input(key="home_once").set_value(2000).run()
    at.number_input(key="home_monthly").set_value(50).run()
    at.switch_page("app_pages/playground.py").run()
    assert at.number_input(key="play_lump").value == 2000 and at.number_input(key="play_monthly").value == 50
    at.switch_page("app_pages/roth.py").run()
    assert not at.exception and not at.error
    assert at.number_input(key="roth_start").value == 2000 and at.number_input(key="roth_monthly").value == 50


def test_amount_typed_on_the_playground_comes_back_on_home(fake_prices):
    at = _app()
    at.switch_page("app_pages/playground.py").run()
    at.number_input(key="play_monthly").set_value(75).run()
    assert at.session_state["amount_monthly"] == 75
    at.switch_page(HOME).run()
    assert at.number_input(key="home_monthly").value == 75


def test_without_a_typed_amount_the_other_pages_keep_their_own_defaults(fake_prices):
    at = _app()
    at.switch_page("app_pages/roth.py").run()
    assert at.number_input(key="roth_monthly").value == 200 and at.number_input(key="roth_start").value == 0


# --- with a file: suggestion first, the typed amount wins ---------------------------------------------

def test_with_a_file_the_monthly_starts_at_the_suggestion_until_touched(fake_prices):
    at = _home_with_sample()
    assert suggest_monthly(3684.72 / 6).monthly == 150            # the fictional sample's wants
    assert at.number_input(key="home_monthly").value == 150
    assert any(c.value == "Suggested from your file" for c in at.caption)
    assert "amount_touched" not in at.session_state
    at.number_input(key="home_monthly").set_value(40).run()
    assert at.session_state["amount_touched"] is True
    assert not any("Suggested from your file" in c.value for c in at.caption)
    assert at.number_input(key="home_monthly").value == 40        # not overwritten by the suggestion


def test_typed_monthly_beats_the_suggestion_on_home_roth_playground_and_shadow(fake_prices):
    at = _home_with_sample()
    at.number_input(key="home_monthly").set_value(40).run()
    n = len(pg.practice_buys(pg.start_date(5), pd.Timestamp.today().normalize(), 1000, 40)) - 1
    assert _metrics(at)["You put in"] == f"${1000 + 40 * n:,.0f}"
    at.switch_page("app_pages/roth.py").run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    assert at.radio(key="roth_invest_mode").value == invest.DOLLARS
    assert at.number_input(key="roth_invest_dollars").value == 40
    at.radio(key="roth_mode").set_value("Enter my own").run()
    assert at.number_input(key="roth_monthly").value == 40
    at.switch_page("app_pages/shadow.py").run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    assert at.radio(key="shadow_invest_mode").value == invest.DOLLARS
    assert at.number_input(key="shadow_invest_dollars").value == 40
    assert at.metric[0].label == "You put in" and at.metric[0].value == "$240.00"      # six months of $40
    at.switch_page("app_pages/playground.py").run()
    assert at.number_input(key="play_monthly").value == 40


def test_typed_amount_survives_loading_a_file_afterwards(fake_prices):
    at = _app()
    at.number_input(key="home_monthly").set_value(40).run()
    at.button(key="home_sample").click().run()                    # new data refills the suggestion...
    at.switch_page(HOME).run()                                    # (the button opened Spending)
    assert at.number_input(key="home_monthly").value == 40        # ...but never over a typed number
    at.switch_page("app_pages/shadow.py").run()
    assert at.number_input(key="shadow_invest_dollars").value == 40


def test_playground_with_a_file_prefills_the_suggestion_and_says_so(fake_prices):
    at = _home_with_sample()
    at.switch_page("app_pages/playground.py").run()
    assert at.number_input(key="play_monthly").value == 150
    assert any(c.value == "Suggested from your file" for c in at.caption)


def test_home_sample_button_loads_the_same_data_as_upload(fake_prices):
    at = _home_with_sample()
    assert at.session_state["source_name"] == "Sample data (fictional)"
    assert at.session_state["is_builtin_sample"] is True
    assert any(c.value.startswith("Loaded: Sample data") for c in at.caption)


def test_amount_inputs_stay_editable_on_roth_with_data_loaded(fake_prices):
    at = _home_with_sample()
    at.switch_page("app_pages/roth.py").run()
    at.radio(key="roth_mode").set_value("Enter my own").run()
    assert not at.exception and at.number_input(key="roth_monthly") and at.number_input(key="roth_start")


# --- wording ----------------------------------------------------------------------------------------

def test_upload_lede_matches_where_the_file_really_lives():
    at = _app()
    at.switch_page(UPLOAD).run()
    text = _text(at)
    assert "browser session" not in text
    assert "Load a bank file if you have one, or enter an amount on Home." in text
    assert "kept in this session's memory on the server" in text
    assert "never saved" in text
    assert "only downloads fund prices" in text and "go to Yahoo Finance" in text


def _text_files():
    """Every app and doc file a visitor or grader can read. tools/narration.py is left out until PR V."""
    files = sorted((ROOT / "app_pages").glob("*.py")) + sorted((ROOT / "core").glob("*.py"))
    files += [ROOT / "streamlit_app.py", ROOT / "README.md", ROOT / "DEPLOY.md", ROOT / "docs" / "WRITEUP.md"]
    return files


def test_no_file_says_nothing_is_sent_anywhere():
    for f in _text_files():
        assert "nothing is sent anywhere" not in f.read_text(encoding="utf-8").lower(), f.name


def test_the_practice_money_path_is_never_called_fake_money():
    for f in _text_files():
        assert "fake money" not in f.read_text(encoding="utf-8").lower(), f.name


def test_the_old_button_names_are_gone_from_the_app_and_docs():
    for f in _text_files():
        text = f.read_text(encoding="utf-8")
        assert "Use sample data" not in text and "Load my bank file" not in text, f.name


def test_one_shared_maximum_for_the_amount_inputs():
    assert invest.MAX_ONCE == 10_000_000 and invest.MAX_MONTHLY == 10_000
    root = Path(__file__).resolve().parent.parent
    for page in ("home", "playground", "roth"):
        src = (root / "app_pages" / f"{page}.py").read_text(encoding="utf-8")
        assert "1_000_000" not in src and "10_000_000" not in src, page    # no private caps left


def test_five_million_typed_on_roth_survives_a_visit_to_home_and_back(fake_prices):
    at = _app()
    at.switch_page("app_pages/roth.py").run()
    at.number_input(key="roth_start").set_value(5_000_000).run()
    assert at.session_state["amount_once"] == 5_000_000
    at.switch_page(HOME).run()
    assert at.number_input(key="home_once").value == 5_000_000
    at.switch_page("app_pages/playground.py").run()
    assert at.number_input(key="play_lump").value == 5_000_000
    at.switch_page("app_pages/roth.py").run()
    assert not at.exception and at.number_input(key="roth_start").value == 5_000_000
    assert at.session_state["amount_once"] == 5_000_000


def test_shared_amounts_are_rounded_not_truncated_on_the_way_in(fake_prices):
    at = _app()
    at.session_state["amount_once"], at.session_state["amount_monthly"] = 1234.6, 49.6
    at.session_state["amount_touched"] = True
    at.run()
    assert at.number_input(key="home_once").value == 1235 and at.number_input(key="home_monthly").value == 50
    at.switch_page("app_pages/playground.py").run()
    assert at.number_input(key="play_lump").value == 1235 and at.number_input(key="play_monthly").value == 50


SET_FROM_HOME = "Set from the amount you typed. Switch back to Percent of wants anytime."


def _has_set_from_home(at):
    return any(c.value == SET_FROM_HOME for c in at.caption)


def test_shadow_and_roth_say_when_exact_dollars_came_from_home(fake_prices):
    at = _home_with_sample()
    at.number_input(key="home_monthly").set_value(40).run()
    at.switch_page("app_pages/shadow.py").run()
    assert at.radio(key="shadow_invest_mode").value == invest.DOLLARS and _has_set_from_home(at)
    at.switch_page("app_pages/roth.py").run()
    assert at.radio(key="roth_invest_mode").value == invest.DOLLARS and _has_set_from_home(at)


def test_no_set_from_home_note_without_a_typed_monthly(fake_prices):
    at = _home_with_sample()
    for page in ("app_pages/shadow.py", "app_pages/roth.py"):
        at.switch_page(page).run()
        assert not _has_set_from_home(at), page
    at.switch_page(HOME).run()                      # the one-time amount alone never switches the mode
    at.number_input(key="home_once").set_value(3000).run()
    at.switch_page("app_pages/shadow.py").run()
    assert not _has_set_from_home(at)


def test_set_from_home_note_goes_away_when_the_visitor_picks_the_mode(fake_prices):
    at = _home_with_sample()
    at.number_input(key="home_monthly").set_value(40).run()
    at.switch_page("app_pages/shadow.py").run()
    at.radio(key="shadow_invest_mode").set_value(invest.PERCENT).run()
    assert not _has_set_from_home(at)
    at.switch_page("app_pages/roth.py").run()
    assert not _has_set_from_home(at)


def test_every_page_still_renders_through_the_new_navigation(fake_prices):
    at = _home_with_sample()
    for page in (HOME, GUIDE, UPLOAD, "app_pages/spending.py", "app_pages/shadow.py", "app_pages/roth.py",
                 "app_pages/playground.py", "app_pages/proof.py"):
        at.switch_page(page).run()
        assert not at.exception, (page, at.exception)
        assert not at.error, (page, [e.value for e in at.error])


def test_no_file_says_nothing_from_your_file_is_sent_in_app_or_docs():
    files = _text_files() + sorted((ROOT / "docs").glob("*.md"))
    for f in files:
        assert "nothing from your file is sent" not in f.read_text(encoding="utf-8").lower(), f.name


def test_upload_lede_and_readme_name_exactly_what_goes_to_yahoo():
    up = (ROOT / "app_pages" / "upload.py").read_text(encoding="utf-8")
    assert ("The app only downloads fund prices. Only fund tickers and a start date (your earliest purchase date) "
            "go to Yahoo Finance; no amounts or merchants are sent.") in up
    assert "No amounts, merchants or other rows from your file are sent." in (ROOT / "README.md").read_text(
        encoding="utf-8")


def test_playsinline_script_sets_the_poster_from_the_still_before_the_reduced_motion_return():
    src = (ROOT / "app_pages" / "home.py").read_text(encoding="utf-8")
    js = src[src.index('PLAYSINLINE_JS = """'):src.index("</script>")]
    assert "setAttribute('poster'" in js and ".st-key-home_media" in js and "querySelector('img')" in js
    assert "!v.getAttribute('poster')" in js or "!v.poster" in js    # only when it has none yet
    assert js.index("setAttribute('poster'") < js.index("if (still ||")    # before the reduced-motion return
    assert js.index("setAttribute('poster'") < js.index("v.dataset.inline) return")    # and the revisit return


def test_home_demo_frame_is_16_by_9_so_the_720p_clip_is_not_cropped():
    css = (ROOT / "styles.css").read_text(encoding="utf-8")
    rule = css[css.index(".st-key-home_media {"):]
    rule = rule[:rule.index("}")]
    assert "aspect-ratio: 16 / 9;" in rule and "16 / 10" not in rule
    assert "16:9" in (ROOT / "DESIGN.md").read_text(encoding="utf-8")


def test_guide_player_gets_the_poster_image_and_a_script_that_sets_it_without_autoplay(monkeypatch, tmp_path):
    clip = tmp_path / "landing-howto.mp4"
    clip.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    (tmp_path / "poster.png").write_bytes(PNG_1X1)
    monkeypatch.setattr(state, "TUTORIAL_VIDEO", clip)
    monkeypatch.setattr(state, "LANDING_POSTER", tmp_path / "poster.png")
    at = _app()
    at.switch_page(GUIDE).run()
    assert not at.exception and not at.error
    assert len(at.get("video")) == 1 and not at.get("video")[0].proto.autoplay
    stills = [i for i in at.get("image") if i.proto.imgs[0].caption == "Still from the demo"]
    assert len(stills) == 1       # the poster, hidden by CSS; the script hands its src to the player
    scripts = [h.proto for h in at.get("html") if "setAttribute('poster'" in h.proto.body and "guide_video" in h.proto.body]
    assert len(scripts) == 1 and scripts[0].unsafe_allow_javascript
    body = scripts[0].body
    assert "setAttribute('poster'" in body and "querySelector('img')" in body and "playsinline" in body
    assert ".play()" not in body and "autoplay" not in body.lower()
    css = (ROOT / "styles.css").read_text(encoding="utf-8")
    assert re.search(r"\.st-key-guide_video[^{]*\[data-testid=\"stImage\"\][^{]*\{[^}]*display:\s*none", css)


def test_guide_has_no_poster_image_or_script_when_the_poster_is_missing(monkeypatch, tmp_path):
    clip = tmp_path / "landing-howto.mp4"
    clip.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    monkeypatch.setattr(state, "TUTORIAL_VIDEO", clip)
    monkeypatch.setattr(state, "LANDING_POSTER", tmp_path / "none.png")
    at = _app()
    at.switch_page(GUIDE).run()
    assert not at.exception and not at.error
    assert len(at.get("video")) == 1
    assert not [i for i in at.get("image") if i.proto.imgs[0].caption == "Still from the demo"]
    assert not [h for h in at.get("html") if "setAttribute('poster'" in h.proto.body and "guide_video" in h.proto.body]


def test_amount_result_area_reserves_height_so_the_card_does_not_jump_while_prices_load():
    css = (ROOT / "styles.css").read_text(encoding="utf-8")
    src = (ROOT / "app_pages" / "home.py").read_text(encoding="utf-8")
    phone_at = css.rindex("@media (max-width: 640px)")
    for view in ("funds", "roth"):    # each view reserves its own loaded height, desktop and phone
        sel = rf"\.st-key-home_amount_result_{view}\s*\{{([^}}]*)\}}"
        base = re.search(sel, css[:phone_at])
        assert base and "min-height" in base.group(1), f"{view}: no desktop min-height"
        phone = re.search(sel, css[phone_at:])
        assert phone and "min-height" in phone.group(1), f"{view}: no phone min-height"
        assert f'key="home_amount_result_{view}"' in src


def test_all_three_step_links_are_plain_text_links_with_a_44px_tap_height():
    css = (ROOT / "styles.css").read_text(encoding="utf-8")
    rule = re.search(r"\.st-key-home_steps \[data-testid=\"stPageLink-NavLink\"\]\s*\{([^}]*)\}", css)
    assert rule, "step links need their own scoped rule"
    body = rule.group(1)
    assert "border: none" in body and "min-height: 44px" in body


def test_step_drop_cap_never_matches_the_page_link_label():
    css = (Path(__file__).resolve().parent.parent / "styles.css").read_text(encoding="utf-8")
    selectors = [s for s in re.findall(r"([^{}]+)::first-letter", css) if "home_step" in s]
    assert selectors, "the step number styling should exist"
    for sel in selectors:
        assert ":not(a *)" in sel, f"{sel.strip()} also matches the st.page_link label"
