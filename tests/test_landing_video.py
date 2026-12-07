"""The landing how-to video (about a minute and a half, 30 fps): constants, honest narration, recorder guards, and the
pages rendering with or without the media files. The recorder needs a browser, so it is checked from its source and
with a fake page; playwright is stubbed so the module can be imported."""
import ast
import importlib
import re
import sys
import types
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from core import state

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import narration  # noqa: E402  (stdlib only at import time; edge-tts loads when a line is spoken)

BANNED = ("nothing is sent", "stays in this browser", "use sample data")
MP4 = b"\x00\x00\x00\x18ftypmp42"
WORDING = "about a minute and a half"
STEP_KEYS = ["welcome", "practice", "upload", "spending", "playground", "amount", "compare", "race", "roth",
             "outro"]


@pytest.fixture
def tools(monkeypatch):
    """record_tutorial and record_landing imported with playwright and imageio_ffmpeg stubbed (not installed here)."""
    pw = types.ModuleType("playwright")
    sync_api = types.ModuleType("playwright.sync_api")
    sync_api.sync_playwright = lambda: None
    monkeypatch.setitem(sys.modules, "playwright", pw)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", sync_api)
    ff = types.ModuleType("imageio_ffmpeg")
    ff.get_ffmpeg_exe = lambda: "ffmpeg-stub"
    monkeypatch.setitem(sys.modules, "imageio_ffmpeg", ff)
    for name in ("record_tutorial", "record_landing"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    mods = types.SimpleNamespace(rt=importlib.import_module("record_tutorial"),
                                 rl=importlib.import_module("record_landing"))
    yield mods
    for name in ("record_tutorial", "record_landing"):
        sys.modules.pop(name, None)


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
    assert list(lines) == STEP_KEYS
    assert 100 <= _words(lines) <= 160, _words(lines)       # about 2.5 words a second keeps the clip under 90 s
    joined = " ".join(lines.values()).lower()
    for needle in ("welcome", "upload your bank file", "sample statement", "playground", "practice money",
                   "worth today", "test an amount", "third fund", "race", "roth"):
        assert needle in joined, needle
    assert "proof" not in narration.LANDING_LINES      # dropped to keep the clip short


def test_landing_script_says_what_the_roth_percent_step_does_without_inventing_numbers():
    roth = narration.LANDING_LINES["roth"].lower()
    assert "percent" in roth and "wants" in roth and "roth ira" in roth
    assert "limit" in roth and "yearly" in roth
    assert not re.search(r"\d", roth), roth                  # no figures: the page shows them, the voice does not
    caption = _captions()["roth"].lower()
    assert "percent" in caption and "wants" in caption and "limit" in caption
    assert not re.search(r"\d", caption), caption


def test_landing_script_shows_the_home_practice_money_card_right_after_the_welcome():
    keys = list(narration.LANDING_LINES)
    assert keys.index("welcome") + 1 == keys.index("practice") and keys.index("practice") < keys.index("upload")
    line, caption = narration.LANDING_LINES["practice"].lower(), _captions()["practice"].lower()
    assert "practice money" in line and "worth today" in line
    assert "practice money" in caption and "worth today" in caption
    assert not re.search(r"\d", line + caption)                 # the card shows the figures, the voice does not
    assert _captions()["playground"] == "Playground: try it with practice money"
    assert "test an amount" in _captions()["amount"].lower()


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
    assert "python tools/check_video.py assets/landing-howto.mp4 <out_dir>" in src      # the checker, in the docstring
    for needle in ("constant 30 fps", "MAX_SECONDS", "warm"):
        assert needle in src[:src.index('"""', 3)], needle


def _const(src, name):
    return ast.literal_eval(re.search(rf"^{name}\s*=\s*([^\n#]+)", src, re.M).group(1).strip())


def test_no_forty_second_wording_is_left_in_the_recorder_or_narration():
    for name in ("record_landing.py", "narration.py"):
        text = (ROOT / "tools" / name).read_text(encoding="utf-8")
        assert not re.search(r"40[ -]?s(econd)?s?\b", text, re.I), name
    assert f"How it works, in {WORDING}" in _landing_src()


def test_every_text_that_describes_the_clip_says_about_a_minute_and_a_half():
    for rel in ("tools/record_landing.py", "tools/narration.py", "app_pages/guide.py", "app_pages/home.py",
                "README.md"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "under a minute" not in text.lower() and "under-a-minute" not in text.lower(), rel
    for rel in ("tools/record_landing.py", "app_pages/guide.py", "app_pages/home.py", "README.md"):
        assert WORDING in (ROOT / rel).read_text(encoding="utf-8"), rel
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    home_row = readme[readme.index("| Home |"):readme.index("| How to use |")]
    guide_row = readme[readme.index("| How to use |"):].split("\n", 1)[0]
    for row in (home_row, guide_row):
        assert "Test an amount" in row, row[:80]
    assert "tools/check_video.py" in guide_row


def test_no_em_dash_in_the_video_tools_or_their_tests():
    dash = chr(0x2014)
    for rel in ("tools/record_landing.py", "tools/record_tutorial.py", "tools/narration.py", "tools/check_video.py",
                "tests/test_landing_video.py", "tests/test_check_video.py"):
        assert dash not in (ROOT / rel).read_text(encoding="utf-8"), rel


def test_title_card_script_survives_a_missing_document_element():
    # init scripts can run before <html> exists (documentElement is null); the card must wait for it
    src = _landing_src()
    card = src[src.index("INIT_CARD = "):src.index("# On-screen captions")]
    assert "MutationObserver" in card and "document.documentElement" in card


def test_recording_starts_on_the_welcome_title_card_and_never_on_black():
    src = _landing_src()
    assert "Welcome to Spend Shadow" in src and f"How it works, in {WORDING}" in src
    rec = src[src.index("def record("):src.index("def shrink(")]
    # the card is installed before any navigation, and the trim start waits until it is on screen
    assert rec.index("add_init_script(INIT_CARD)") < rec.index("page.goto(URL)")
    assert rec.index('wait_for_selector("#tut-card"') < rec.index("skip = ")
    assert rec.index("skip = ") < rec.index("DROP_CARD")
    # the card is held on screen, and the dead loading time behind it is cut out after the hold
    assert "CARD_HOLD" in rec and "cuts.append(" in rec    # the cut stays as the fallback for a slow first load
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


def _record_src():
    src = _landing_src()
    return src[src.index("def record("):src.index("def shrink(")]


def test_landing_recorder_walks_home_the_money_test_the_race_and_roth_percent():
    src = _landing_src()
    assert "home_playground" not in src      # the quiet Playground link is gone; the practice-money card is back
    for needed in (".st-key-home_amount_kpis", ".st-key-home_amount", ".st-key-home_upload button",
                   ".st-key-home_sample button",
                   ".st-key-play_test_controls", ".st-key-play_test_monthly input", ".st-key-play_test_funds",
                   ".st-key-play_test_results", ".st-key-play_test_results_card_2", "Race some ETFs",
                   ".st-key-play_kpis", ".st-key-roth_pct", ".st-key-roth_kpis",
                   "Percent of wants", "My spending", 'slug="playground"', 'slug="roth"', "Explore", "Your money"):
        assert needed in src, needed
    rec = _record_src()
    order = [rec.index(f'd.line("{k}")') for k in STEP_KEYS]
    assert 'd.line("proof")' not in rec
    assert order == sorted(order)
    # Home: the card and its Worth today tiles are lit before the cursor goes to the Upload button
    practice = rec[rec.index('d.line("practice")'):rec.index('d.line("upload")')]
    assert 'd.spot(".st-key-home_amount"' in practice and 'd.spot(".st-key-home_amount_kpis"' in practice
    assert ".st-key-home_upload button" not in practice
    # the title card holds until the card's tiles are drawn, so the recording never waits on prices
    assert ".st-key-home_amount_kpis" in rec[:rec.index('d.line("welcome")')]
    # the third pick is made before the three cards are shown, and the race glance comes after the money test
    assert rec.index("play_test_funds") < rec.index("play_test_results_card_2") < rec.index('d.line("race")')


def test_landing_recorder_never_reads_a_real_file():
    src = _landing_src()
    for bad in ("set_input_files", "read_csv", "sample_data", "data/", "data\\"):
        assert bad not in src, bad


def test_every_selector_the_recorder_uses_exists_in_the_app_pages():
    src = _landing_src()
    pages = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "app_pages").glob("*.py"))
    pages += (ROOT / "core" / "ui.py").read_text(encoding="utf-8")
    keys = set(re.findall(r"\.st-key-([a-z0-9_]+)", src))
    assert keys, "the recorder names no widget keys?"
    for key in keys:
        base = re.sub(r"_card_\d+$", "", key)           # compare_cards makes <key>_card_<i> in core/ui.py
        assert f'"{base}"' in pages, key
        if base != key:
            assert 'f"{key}_card_{i}"' in pages
    assert "Race some ETFs" in (ROOT / "app_pages" / "playground.py").read_text(encoding="utf-8")
    for nav in ('"Explore"', '"Your money"'):
        assert nav.strip('"') in (ROOT / "streamlit_app.py").read_text(encoding="utf-8"), nav


def test_landing_caption_text_is_short_enough_for_two_big_lines():
    src = _landing_src()
    caps = _captions()
    assert set(caps) == set(narration.LANDING_LINES)
    for key, text in caps.items():
        assert text.strip() and len(text) <= 90, (key, len(text))
        for phrase in BANNED:
            assert phrase not in text.lower(), (key, phrase)
    assert "CAPTIONS[key]" in src


def test_status_captions_for_the_waits_are_short_and_cover_every_load(tools):
    status = tools.rl.STATUS_CAPTIONS
    assert {"sample", "playground", "amount", "pick", "race", "roth", "mode"} <= set(status)
    for key, text in status.items():
        assert text.strip() and len(text) <= 90, (key, len(text))
    rec = _record_src()
    assert "settle(" in rec and "d.load(" not in rec      # the jump-cut loader is no longer the default path


# --- smooth recording: cfr 30, cache warm-up, eased cursor, holds, length -----------------------------

def test_max_seconds_is_90_and_main_checks_it_after_the_render(tools):
    assert tools.rl.MAX_SECONDS == 90
    with pytest.raises(SystemExit):
        tools.rl.check_length(90.5)
    tools.rl.check_length(89.9)
    main = _landing_src()[_landing_src().index("def main("):]
    assert main.index("to_mp4(") < main.index("check_length(")


def test_landing_encode_asks_for_constant_30_fps(tools, monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(tools.rt.subprocess, "run", lambda args, **kw: calls.append(args))
    cues = [(1.0, "a.mp3")]
    tools.rt.to_mp4("in.webm", str(tmp_path / "out.mp4"), cues, [], 0.5, 20.0, fade_in=0, cfr=True)
    args = calls[-1]
    assert args[args.index("-r") + 1] == "30"
    assert args[args.index("-fps_mode") + 1] == "cfr"
    assert "fps=30" in args[args.index("-filter_complex") + 1]
    assert "to_mp4(webm, OUT, cues, cuts, skip, total, fade_in=0, cfr=True)" in _landing_src().replace("\n", " ")


def test_other_callers_of_to_mp4_keep_their_old_encode(tools, monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(tools.rt.subprocess, "run", lambda args, **kw: calls.append(args))
    tools.rt.to_mp4("in.webm", str(tmp_path / "out.mp4"), [(1.0, "a.mp3")], [], 0.5, 20.0)
    args = calls[-1]
    assert "-fps_mode" not in args and "-r" not in args
    assert "fade=t=in" in args[args.index("-filter_complex") + 1]      # the tutorial's fade from black is untouched


def test_cache_is_warmed_before_the_recording_context_exists():
    src = _landing_src()
    main = src[src.index("def main("):]
    assert main.index("warm_cache(") < main.index("record(browser")
    warm = src[src.index("def warm_cache("):src.index("def record(")]
    assert "record_video_dir" not in warm                     # a throwaway context, nothing is recorded
    for needed in ("home_sample", "home_amount_kpis", "play_test_results", "play_test_funds", "Race some ETFs",
                   'slug="roth"'):
        assert needed in warm or needed.strip('"') in warm, needed
    assert "ctx.close()" in warm


def test_cursor_moves_are_eased_and_the_script_waits_for_them(tools):
    rl = tools.rl
    assert 600 <= rl.CURSOR_MS <= 900
    css = rl.LANDING_CAPTION_CSS
    rule = css[css.index("#tut-cur"):]
    assert "cubic-bezier(.65,0,.35,1)" in rule                # ease-in-out
    secs = float(re.search(r"left\s+(\.?\d*\.?\d+)s", rule).group(1))
    assert round(secs * 1000) == rl.CURSOR_MS
    assert "transitionend" in rl.GLIDE_JS


class FakePage:
    """Records what a Director does, in order, so the glide-then-press order can be checked."""

    def __init__(self, rl):
        self.rl, self.events = rl, []

    def evaluate(self, js, arg=None):
        if js is self.rl.GLIDE_JS:
            self.events.append(("glide", arg))
        elif "scale(.7)" in js:
            self.events.append(("press",))
        return None

    def locator(self, sel):
        return self

    @property
    def first(self):
        return self

    def bounding_box(self):
        return {"x": 100, "y": 200, "width": 40, "height": 20}

    def click(self, *a, **k):
        self.events.append(("click",))

    def wait_for_timeout(self, ms):
        self.events.append(("wait", ms))


def test_the_cursor_finishes_its_glide_before_it_presses_and_clicks(tools):
    page = FakePage(tools.rl)
    d = tools.rl.LandingDirector(page, {}, 0.0)
    d.click_button(".st-key-home_sample button")
    kinds = [e[0] for e in page.events if e[0] != "wait"]
    assert kinds == ["glide", "press", "click"], kinds
    glide = next(e for e in page.events if e[0] == "glide")
    assert glide[1] == [120.0, 210.0, tools.rl.CURSOR_MS]


def test_title_and_end_card_hold_at_most_two_and_a_half_seconds(tools):
    rl = tools.rl
    assert 1.0 <= rl.CARD_HOLD <= 2.5
    assert 1.0 <= rl.END_HOLD <= 2.5
    rec = _record_src()
    assert "d.card(" in rec and "END_HOLD" in rec[rec.index("d.card("):]
    assert rec.index('d.line("outro")') < rec.index("d.card(")      # the outro caption is on before the card ...
    assert "z-index: 100002" in rl.LANDING_CAPTION_CSS              # ... and sits above it, so the card carries it


def test_a_long_wait_is_logged_and_cut_as_the_fallback(tools):
    rl = tools.rl
    assert 3.0 <= rl.LOAD_LIMIT_S <= 4.5
    src = _landing_src()
    settle = src[src.index("def settle("):src.index("def click_button(")]
    assert "LOAD_LIMIT_S" in settle and "self.slow.append(" in settle and "self.cuts.append(" in settle
    assert "SLOW" in settle and "slow" in src[src.index("def main("):]      # the report lists every slow wait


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
    assert ("About a minute and a half on a fictional statement: Home's practice money card, Spending, the "
            "Playground (Test an amount, Race some ETFs), and a Roth funded from a percent of your wants.") in text
    assert "Proof" not in text and "two minutes" not in text
    assert "nothing is sent" not in text.lower()


def test_guide_heading_no_longer_promises_two_minutes(monkeypatch, tmp_path):
    clip = tmp_path / "landing-howto.mp4"
    clip.write_bytes(MP4)
    monkeypatch.setattr(state, "TUTORIAL_VIDEO", clip)
    at = _app()
    at.switch_page("app_pages/guide.py").run()
    heads = [s.value for s in at.subheader]
    assert f"Watch it, in {WORDING}" in heads
    assert not any("two minutes" in h for h in heads)


def test_guide_no_bank_file_answer_names_the_pages_with_amount_boxes(monkeypatch, tmp_path):
    monkeypatch.setattr(state, "TUTORIAL_VIDEO", tmp_path / "none.mp4")
    at = _app()
    at.switch_page("app_pages/guide.py").run()
    assert not at.exception and not at.error
    answers = [m.value for m in at.markdown if "typed amounts" in m.value]
    assert len(answers) == 1, answers
    assert answers[0].startswith("Home, the Playground and the Roth calculator all work with typed amounts.")
