"""The 40 second landing video (PR V): constants, honest narration, recorder guards, and the pages
rendering with or without the media files. Source checks only for the recorder (it needs a browser)."""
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
    assert state.TUTORIAL_VIDEO == state.DEMO_VIDEO      # one 40 s video replaces the 2 minute tutorial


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


def test_landing_lines_are_a_40_second_script():
    lines = narration.LANDING_LINES
    assert 5 <= len(lines) <= 7
    assert 85 <= _words(lines) <= 120, _words(lines)
    joined = " ".join(lines.values()).lower()
    for needle in ("welcome", "upload your bank file", "sample statement", "practice money", "proof"):
        assert needle in joined, needle
    assert "8 of 8" in joined or "eight of eight" in joined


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
    assert "finally:" in src
    tail = src[src.index("finally:"):]
    assert "terminate()" in tail and "wait(timeout=20)" in tail and "kill()" in tail
    assert tail.index("terminate()") < tail.index("wait(timeout=20)") < tail.index("kill()")


def test_landing_recorder_finds_the_home_link_by_href_not_by_text():
    # the nav link's textContent is "homeHome" (icon ligature plus label), so a whitespace text regex never matches
    src = _landing_src()
    assert "has_text" not in src
    assert "href='{URL}/'" in src


def test_landing_recorder_writes_the_expected_files_at_720p_with_aac_and_crf_30():
    src = _landing_src()
    assert "landing-howto.mp4" in src and "landing-howto-poster.png" in src
    assert "1280" in src and "720" in src and '"aac"' in src and "30" in src
    assert "tempfile" in src
    assert "uv run --with playwright --with edge-tts --with imageio-ffmpeg python tools/record_landing.py" in src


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
    assert "Under a minute on a fictional statement" in text and "two minutes" not in text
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
