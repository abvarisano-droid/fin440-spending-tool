"""The under-a-minute landing video (PR V): constants, honest narration, recorder guards, and the pages
rendering with or without the media files. Source checks only for the recorder (it needs a browser)."""
import ast
import re
import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from core import state

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import narration  # noqa: E402  (stdlib only at import time; edge-tts loads when a line is spoken)

BANNED = ("nothing is sent", "stays in this browser", "use sample data")
MP4 = b"\x00\x00\x00\x18ftypmp42"


def _app():
    return AppTest.from_file("../streamlit_app.py", default_timeout=90).run()


def _words(lines):
    return sum(len(t.split()) for t in lines.values())


# --- constants --------------------------------------------------------------------------------------

def test_state_points_at_the_landing_howto_files():
    assert state.DEMO_VIDEO == ROOT / "assets" / "landing-howto.mp4"
    assert state.LANDING_POSTER == ROOT / "assets" / "landing-howto-poster.png"
    assert state.TUTORIAL_VIDEO == state.DEMO_VIDEO      # one short video replaces the 2 minute tutorial


# --- narration --------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["LINES", "LANDING_LINES"])
def test_narration_never_makes_a_false_privacy_claim_or_uses_the_old_button_name(name):
    for key, text in getattr(narration, name).items():
        for phrase in BANNED:
            assert phrase not in text.lower(), (name, key, phrase)


def test_loaded_line_tells_the_truth_and_uses_the_new_sample_label():
    text = narration.LINES["loaded"]
    assert "held only for this session and never saved" in text
    assert "Yahoo Finance" in text
    assert "Use the sample statement" in text


def test_landing_lines_are_a_short_script():
    lines = narration.LANDING_LINES
    assert 6 <= len(lines) <= 9
    assert 85 <= _words(lines) <= 135, _words(lines)     # about 55 s of voice, under 75 s with the cards
    joined = " ".join(lines.values()).lower()
    for needle in ("welcome", "upload your bank file", "sample statement", "playground", "practice money",
                   "roth", "shadow portfolio", "index fund"):
        assert needle in joined, needle
    assert "proof" not in narration.LANDING_LINES      # dropped to keep the clip under a minute
    # the Playground is the last feature, after the shadow portfolio and the Roth
    assert list(lines) == ["welcome", "steps", "upload", "spending", "shadow", "roth", "playground", "outro"]
    assert "luck" not in joined and chr(8212) not in joined and "nothing is sent" not in joined
    assert not re.search(r"\d", joined), joined          # no figures in the voice
    assert "never saved" in lines["outro"].lower()       # the truthful privacy line stays
    assert len(lines["outro"].split()) <= 9              # the end card is about 3 s


def test_landing_script_says_what_the_roth_percent_step_does_without_inventing_numbers():
    roth = narration.LANDING_LINES["roth"].lower()
    assert "percent" in roth and "wants" in roth and "roth ira" in roth
    assert "limit" in roth and "yearly" in roth
    assert not re.search(r"\d", roth), roth                  # no figures: the page shows them, the voice does not
    caption = _captions()["roth"].lower()
    assert "percent" in caption and "wants" in caption and "limit" in caption
    assert not re.search(r"\d", caption), caption


def test_landing_script_has_no_amount_card_step_and_names_the_playground_in_its_caption():
    assert "practice" not in narration.LANDING_LINES and "grow" not in narration.LANDING_LINES
    assert _captions()["playground"] == "Playground: for typed amounts, with practice money"


def test_landing_script_matches_the_changed_home_and_spending_copy():
    lines = narration.LANDING_LINES
    steps = lines["steps"].lower()
    assert "shadow portfolio" in steps and "roth calculator" in steps and "playground" in steps
    assert "typed amounts" in steps
    assert "typed amounts" in lines["playground"].lower() and "practice money" in lines["playground"].lower()
    spending = lines["spending"].lower()
    assert "double check" in spending and "categories" in spending and "edit" in spending
    caps = _captions()
    assert "typed amounts" in caps["steps"].lower() and "double check" in caps["spending"].lower()


def test_landing_recorder_shows_the_home_steps_and_categories_above_the_cancel_helper():
    rec = _landing_src()
    rec = rec[rec.index("def record("):rec.index("def shrink(")]
    # Home: the steps (with the new links) are scrolled into view, after the welcome and before the upload click
    assert rec.index('d.line("welcome")') < rec.index('d.line("steps")') < rec.index('d.line("upload")')
    steps = rec[rec.index('d.line("steps")'):rec.index('d.line("upload")')]
    assert '.st-key-home_steps' in steps
    # Spending: Your categories, then Cancel a subscription below it
    spend = rec[rec.index('d.line("spending")'):rec.index('slug="shadow"')]
    assert spend.index(".st-key-category_editor") < spend.index(".st-key-cancel_helper")


def test_narration_cli_can_pick_the_landing_script_and_keeps_the_old_usage():
    assert narration.parse_args(["out"]) == ("out", narration.LINES)
    assert narration.parse_args([]) == ("narration", narration.LINES)
    assert narration.parse_args(["--landing", "out"]) == ("out", narration.LANDING_LINES)
    assert narration.parse_args(["out", "--landing"]) == ("out", narration.LANDING_LINES)


# --- recorders (source checks) ----------------------------------------------------------------------

def test_tutorial_recorder_end_card_uses_the_new_sample_label():
    src = (ROOT / "tools" / "record_tutorial.py").read_text(encoding="utf-8")
    assert "Use sample data" not in src
    assert "Upload your CSV, or click Use the sample statement" in src


def _landing_src():
    path = ROOT / "tools" / "record_landing.py"
    assert path.exists(), "tools/record_landing.py is missing"
    return path.read_text(encoding="utf-8")


def test_landing_recorder_reuses_the_director_instead_of_copying_it():
    src = _landing_src()
    assert "record_tutorial" in src and "Director" in src
    assert not re.search(r"^class Director\b", src, re.M)
    assert "LANDING_LINES" in src


def test_landing_recorder_fails_loudly_over_four_megabytes():
    src = _landing_src()
    assert "MAX_BYTES = 4_000_000" in src
    assert re.search(r"getsize\(.*\)\s*>\s*MAX_BYTES", src) or "> MAX_BYTES" in src
    assert "raise" in src[src.index("> MAX_BYTES"):]


def test_landing_recorder_owns_its_server_and_always_stops_it():
    src = _landing_src()
    assert "subprocess.Popen" in src and "--server.port" in src and "8545" in src and "headless" in src
    assert '"--server.address", "localhost"' in src
    assert "finally:" in src
    tail = src[src.index("finally:"):]
    assert "terminate()" in tail and "wait(timeout=20)" in tail and "kill()" in tail
    assert tail.index("terminate()") < tail.index("wait(timeout=20)") < tail.index("kill()")


def test_landing_recorder_finds_the_home_link_by_href_not_by_text():
    # the nav link's textContent is "homeHome" (icon ligature plus label), so a whitespace text regex never matches
    src = _landing_src()
    assert "has_text" not in src
    assert "href='{URL}/'" in src


def test_landing_recorder_clicks_a_radio_label_by_its_inner_text_not_text_is_on_the_label():
    # the option text sits in a child element, so label:text-is(...) never matches the label (30 s click timeout)
    src = _landing_src()
    assert ":text-is" not in src
    assert "filter(has=" in src and "get_by_text(label, exact=True)" in src


def test_landing_recorder_writes_the_expected_files_at_720p_with_aac_and_crf_30():
    src = _landing_src()
    assert "landing-howto.mp4" in src and "landing-howto-poster.png" in src
    assert "1280" in src and "720" in src and '"aac"' in src and "30" in src
    assert "tempfile" in src
    assert "uv run --with playwright --with edge-tts --with imageio-ffmpeg python tools/record_landing.py" in src


def _const(src, name):
    return ast.literal_eval(re.search(rf"^{name}\s*=\s*([^\n#]+)", src, re.M).group(1).strip())


def test_no_forty_second_wording_is_left_in_the_recorder_or_narration():
    for name in ("record_landing.py", "narration.py"):
        text = (ROOT / "tools" / name).read_text(encoding="utf-8")
        assert not re.search(r"40[ -]?s(econd)?s?\b", text, re.I), name
    assert "How it works, in under a minute" in _landing_src()


def test_title_card_script_survives_a_missing_document_element():
    # init scripts can run before <html> exists (documentElement is null); the card must wait for it
    src = _landing_src()
    card = src[src.index("INIT_CARD = "):src.index("# On-screen captions")]
    assert "MutationObserver" in card and "document.documentElement" in card


def test_recording_starts_on_the_welcome_title_card_and_never_on_black():
    src = _landing_src()
    assert "Welcome to Spend Shadow" in src and "How it works, in under a minute" in src
    rec = src[src.index("def record("):src.index("def shrink(")]
    # the card is installed before any navigation, and the trim start waits until it is on screen
    assert rec.index("add_init_script(INIT_CARD)") < rec.index("page.goto(URL)")
    assert rec.index('wait_for_selector("#tut-card"') < rec.index("skip = ")
    assert rec.index("skip = ") < rec.index("DROP_CARD")
    # the card is held on screen, and the dead loading time behind it is cut out after the hold
    assert "CARD_HOLD" in rec and "cuts.append(" in rec
    # nothing black precedes it: the shared to_mp4 fade from black is switched off for this video
    assert "fade_in=0" in src
    assert "fade_in" in (ROOT / "tools" / "record_tutorial.py").read_text(encoding="utf-8")


def test_poster_is_a_frame_inside_the_title_card():
    src = _landing_src()
    at, hold = _const(src, "POSTER_AT"), _const(src, "CARD_HOLD")
    assert hold >= 1.0
    assert 0.3 <= at <= hold - 0.3, (at, hold)
    assert "POSTER_AT" in src[src.index("def make_poster("):src.index("def project_python(")]


def test_landing_captions_are_big_dark_and_at_most_two_lines():
    src = _landing_src()
    css = src[src.index("LANDING_CAPTION_CSS"):]
    css = css[:css.index('"""', css.index('"""') + 3)]
    size = int(re.search(r"font:\s*\d+\s+(\d+)px", css).group(1))
    assert size >= 44, size                      # 6% of 720 px per line, readable at about 340 px wide
    alpha = float(re.search(r"background:\s*rgba\(\s*\d+,\s*\d+,\s*\d+,\s*(\.?\d*\.?\d+)\)", css).group(1))
    assert alpha >= 0.9                          # a near-opaque dark pill
    assert "-webkit-line-clamp: 2" in css
    assert "text-align: center" in css and "bottom:" in css
    assert "rt.OVERLAY_JS = LANDING_OVERLAY_JS" in src      # the Director uses it; the old tutorial keeps its own


def _captions():
    src = _landing_src()
    start = src.index("CAPTIONS = {") + len("CAPTIONS = ")
    return ast.literal_eval(src[start:src.index("\n}", start) + 2])


def test_landing_recorder_walks_home_playground_roth_percent_and_no_longer_uses_the_amount_card():
    src = _landing_src()
    for gone in ("home_amount", "home_monthly"):
        assert gone not in src, gone
    for needed in (".st-key-home_playground", ".st-key-play_kpis", ".st-key-roth_pct", ".st-key-roth_kpis",
                   "Percent of wants", "My spending", 'slug="playground"', 'slug="roth"', "Explore", "Your money"):
        assert needed in src, needed
    rec = src[src.index("def record("):src.index("def shrink(")]
    order = [rec.index(m) for m in ('d.line("welcome")', 'd.line("steps")', 'd.line("upload")', 'd.line("spending")',
                                    'd.line("shadow")', 'd.line("roth")', 'd.line("playground")',
                                    'd.line("outro"')]
    assert 'd.line("proof")' not in rec
    assert order == sorted(order)
    # Your money > Shadow portfolio is opened by name, and its KPIs and chart are waited for (that load is cut)
    assert 'slug="shadow"' in rec and ".st-key-shadow_kpis" in rec and ".st-key-chart_shadow" in rec
    # the Playground is the last page visited, after the Roth step
    assert rec.index('slug="roth"') < rec.index('slug="playground"')


def test_home_demo_video_is_frozen_on_its_poster_in_the_recorder_only():
    src = _landing_src()
    assert "FREEZE_HOME_VIDEO" in src
    freeze = src[src.index("FREEZE_HOME_VIDEO = "):src.index("# On-screen captions")]
    assert ".st-key-home_media" in freeze and ".pause()" in freeze     # paused, never played
    assert "display: none" in freeze.replace("display:none", "display: none")    # the clip is hidden, the still shows
    assert "stImage" in freeze
    rec = src[src.index("def record("):src.index("def shrink(")]
    assert "add_init_script(FREEZE_HOME_VIDEO)" in rec
    for shipped in ("app_pages/home.py", "styles.css"):     # the shipped page is untouched by the recorder
        assert "FREEZE_HOME_VIDEO" not in (ROOT / shipped).read_text(encoding="utf-8")


def _caption_css():
    src = _landing_src()
    css = src[src.index("LANDING_CAPTION_CSS"):]
    return css[:css.index('"""', css.index('"""') + 3)]


def test_landing_motion_is_sharp_and_fast():
    css = _caption_css().replace(" ", "")
    assert "cubic-bezier(.2,.8,.2,1)" in css                  # the DESIGN.md motion token
    secs = [float(s) for s in re.findall(r"(\d*\.\d+)s(?=[a-z])", css)]
    assert secs and max(secs) <= 0.45, secs                   # nothing slow; the cursor glide is the longest
    enter = re.search(r"#tut-cap\.on\{[^}]*\}", css).group(0)
    assert re.search(r"\.(16|18|2|22)s", enter), enter        # captions enter in 160 to 220 ms
    assert "transform" in enter and "opacity" in enter
    exit_ = re.search(r"#tut-cap\{[^}]*\}", css).group(0)
    assert re.search(r"\.1[2-5]s", exit_), exit_              # and leave in 120 to 150 ms
    assert "!important" in css                                 # beats the Director's .4 s to .9 s defaults
    # the overlay is drawn above the end card, so the outro caption shows on it
    assert re.search(r"#tut-cap\{[^}]*z-index:100002", css)


def test_end_card_is_short_and_keeps_its_caption():
    src = _landing_src()
    rec = src[src.index("def record("):src.index("def shrink(")]
    tail = rec[rec.index("d.card("):]
    assert "END_CARD_MS)" in tail
    assert _const(src, "END_CARD_MS") <= 300 and _const(src, "END_TAIL_MS") <= 600     # about 3 s with the voice
    assert tail.index('d.line("outro"') > tail.index("d.card(")
    assert "transition:opacity .7s" not in src and "setTimeout(() => c.remove(), 700)" not in src


def test_landing_caption_text_is_short_enough_for_two_big_lines():
    src = _landing_src()
    caps = _captions()
    assert set(caps) == set(narration.LANDING_LINES)
    for key, text in caps.items():
        assert len(text) <= 90, (key, len(text))
        for phrase in BANNED:
            assert phrase not in text.lower(), (key, phrase)
    assert "CAPTIONS[key]" in src


# --- pages render without the media, and the guide shows the one video -------------------------------

def test_home_and_guide_render_when_the_video_files_are_absent(monkeypatch, tmp_path):
    for name in ("DEMO_VIDEO", "TUTORIAL_VIDEO"):
        monkeypatch.setattr(state, name, tmp_path / "none.mp4")
    monkeypatch.setattr(state, "LANDING_POSTER", tmp_path / "none.png")
    at = _app()
    assert not at.exception and not at.get("video") and not at.get("image")
    at.switch_page("app_pages/guide.py").run()
    assert not at.exception and not at.error
    assert not at.get("video")


def test_guide_shows_the_video_muted_with_no_autoplay_and_no_loop(monkeypatch, tmp_path):
    clip = tmp_path / "landing-howto.mp4"
    clip.write_bytes(MP4)
    monkeypatch.setattr(state, "TUTORIAL_VIDEO", clip)
    at = _app()
    at.switch_page("app_pages/guide.py").run()
    assert not at.exception and not at.error
    video = at.get("video")
    assert len(video) == 1
    assert video[0].proto.muted and not video[0].proto.autoplay and not video[0].proto.loop
    text = " ".join(c.value for c in at.caption)
    assert "Under a minute on a fictional statement: Spending, the Shadow portfolio, a Roth funded from a percent of your wants, and the Playground with practice money." in text
    assert "practice money card" not in text and "Proof" not in text and "two minutes" not in text
    assert "nothing is sent" not in text.lower()


def test_guide_heading_no_longer_promises_two_minutes(monkeypatch, tmp_path):
    clip = tmp_path / "landing-howto.mp4"
    clip.write_bytes(MP4)
    monkeypatch.setattr(state, "TUTORIAL_VIDEO", clip)
    at = _app()
    at.switch_page("app_pages/guide.py").run()
    heads = [s.value for s in at.subheader]
    assert "Watch it, in under a minute" in heads
    assert not any("two minutes" in h for h in heads)


def test_guide_no_bank_file_answer_names_only_pages_with_amount_boxes(monkeypatch, tmp_path):
    monkeypatch.setattr(state, "TUTORIAL_VIDEO", tmp_path / "none.mp4")
    at = _app()
    at.switch_page("app_pages/guide.py").run()
    assert not at.exception and not at.error
    # Step 4 also says "typed amounts" now, so pick the FAQ answer by its opening words.
    answers = [m.value for m in at.markdown if m.value.startswith("The Playground and the Roth")]
    assert len(answers) == 1, answers
    assert answers[0].startswith("The Playground and the Roth calculator both work with typed amounts.")
    assert "Home," not in answers[0]
