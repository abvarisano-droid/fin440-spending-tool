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


LINE_KEYS = ["welcome", "paths", "files", "best", "pdf", "playground", "help_open", "help_ask", "help_steps", "faq",
             "outro"]


def _record_body():
    src = _landing_src()
    return src[src.index("def record("):src.index("def shrink(")]


def test_landing_lines_are_a_short_script():
    lines = narration.LANDING_LINES
    assert list(lines) == LINE_KEYS
    assert 100 <= _words(lines) <= 150, _words(lines)    # about 55 s of voice, under about 75 s with the cards
    joined = " ".join(lines.values()).lower()
    for needle in ("welcome", "upload your bank file", "playground", "practice money", "what files work",
                   "best way to use it", "need help", "faq", "verified", "steps"):
        assert needle in joined, needle
    assert chr(8212) not in joined and "nothing is sent" not in joined and "luck" not in joined
    assert not re.search(r"\d", joined), joined          # no figures in the voice
    assert "never saved" in lines["outro"].lower()       # the truthful privacy line stays
    assert len(lines["outro"].split()) <= 9              # the end card is about 3 s


def test_no_line_or_caption_has_an_em_dash():
    for text in list(narration.LANDING_LINES.values()) + list(_captions().values()):
        assert chr(8212) not in text and chr(8211) not in text, text


def test_every_line_key_has_a_scene_cue_in_the_recorder_in_script_order():
    rec = _record_body()
    positions = []
    for key in LINE_KEYS:
        cue = f'd.line("{key}"'
        assert rec.count(cue) == 1, (key, rec.count(cue))
        positions.append(rec.index(cue))
    assert positions == sorted(positions)
    for cue in re.findall(r'd\.line\("(\w+)"', rec):
        assert cue in narration.LANDING_LINES, cue


def test_scene_waits_come_from_the_clip_durations_not_fixed_sleeps():
    rec = _record_body()
    assert "time.sleep" not in rec
    assert rec.count("d.wait_out()") >= len(LINE_KEYS) - 1      # each line plays out before the next scene
    assert "page.wait_for_timeout(" not in rec.replace("page.wait_for_timeout(400)", "").replace(
        "page.wait_for_timeout(250)", "").replace("page.wait_for_timeout(int(", "")


def test_landing_script_matches_the_home_playground_help_and_faq_pages():
    lines = narration.LANDING_LINES
    assert "upload your bank file" in lines["paths"].lower() and "playground" in lines["paths"].lower()
    assert "csv" in lines["files"].lower()
    assert "typed amounts" in lines["playground"].lower() and "practice money" in lines["playground"].lower()
    assert "need help" in lines["help_open"].lower()
    assert "starter" in lines["help_ask"].lower()
    assert "faq" in lines["faq"].lower() and "top menu" in lines["faq"].lower() and "under start" not in lines["faq"].lower()
    caps = _captions()
    assert caps["playground"] == "Playground: for typed amounts, with practice money"
    assert "faq" in caps["faq"].lower()


def test_landing_recorder_walks_home_playground_help_popover_and_faq_page():
    rec = _record_body()
    for needed in (".st-key-home_paths", ".st-key-home_path_file", ".st-key-home_best", ".st-key-home_upload",
                   ".st-key-home_playground", ".st-key-need_help", ".st-key-need_help_ai_starter_0",
                   ".st-key-faq_search", 'd.go("FAQ", "FAQ", slug="faq")', 'slug="playground"', "Explore"):
        assert needed in rec, needed
    # Home first, then the Playground page, then the help popover, then the FAQ page
    assert rec.index('d.line("best")') < rec.index('slug="playground"') < rec.index('d.line("help_open"') \
        < rec.index(".st-key-need_help_ai_starter_0") < rec.index('slug="faq"')
    assert "api" not in rec.lower().replace("capture", "")      # the starter uses the keyword answer, no API call


def test_landing_recorder_uploads_the_sample_pdf_and_spotlights_the_note_and_download_button():
    src = _landing_src()
    rec = _record_body()
    assert "tests\", \"fixtures\", \"sample_statement.pdf\"" in src and (ROOT / "tests/fixtures/sample_statement.pdf").exists()
    scene = rec[rec.index('d.go("Upload"'):rec.index('slug="playground"')]
    assert 'slug="upload"' in scene and "set_input_files(SAMPLE_PDF)" in scene
    assert ".st-key-pdf_csv_download" in scene and 'stAlert' in scene and 'd.line("pdf")' in scene
    assert "click" not in scene.replace("d.clicked", "")      # the download button is spotlighted, never clicked
    assert rec.index('d.line("best")') < rec.index('d.go("Upload"') < rec.index('slug="playground"')
    pdf = narration.LANDING_LINES["pdf"].lower()
    assert "pdf" in pdf and "csv" in pdf and "download" in pdf
    assert "pdf" in _captions()["pdf"].lower() and "csv" in _captions()["pdf"].lower()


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


def test_landing_recorder_drops_the_api_key_from_the_server_env():
    src = _landing_src()
    assert 'pop("ANTHROPIC_API_KEY"' in src
    assert "env=" in src[src.index("subprocess.Popen"):]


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


def test_landing_recorder_no_longer_uses_the_amount_card_or_the_old_pages():
    src = _landing_src()
    for gone in ("home_amount", "home_monthly", 'slug="roth"', 'slug="shadow"', "category_editor"):
        assert gone not in src, gone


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
