"""tools/check_video.py: the pure parsers and the verdict, tested on sample ffprobe / ffmpeg text.
No ffmpeg, no real media."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import check_video as cv  # noqa: E402  (stdlib only at import time)


def _probe(avg="30/1", real="30/1", frames=1800, duration=60.0):
    return json.dumps({"streams": [{"avg_frame_rate": avg, "r_frame_rate": real, "nb_read_frames": str(frames),
                                    "duration": f"{duration:.6f}"}],
                       "format": {"duration": f"{duration:.6f}"}})


def _verdict(text, freezes=()):
    return cv.problems(cv.parse_ffprobe_json(text), list(freezes))


# --- parsers -----------------------------------------------------------------------------------------

def test_rate_fractions_parse_and_a_zero_rate_is_zero():
    assert cv.parse_rate("30/1") == 30.0
    assert cv.parse_rate("30000/1001") == pytest.approx(29.97, abs=0.001)
    assert cv.parse_rate("0/0") == 0.0
    assert cv.parse_rate("25") == 25.0


def test_ffprobe_json_gives_duration_frames_and_both_rates():
    info = cv.parse_ffprobe_json(_probe(avg="30/1", real="30/1", frames=1800, duration=60.0))
    assert info == {"duration": 60.0, "frames": 1800, "avg_fps": 30.0, "real_fps": 30.0}


def test_ffprobe_json_without_a_video_stream_fails_loudly():
    with pytest.raises(ValueError):
        cv.parse_ffprobe_json(json.dumps({"streams": [], "format": {"duration": "3"}}))


FREEZE_LOG = """\
[freezedetect @ 0000020a] lavfi.freezedetect.freeze_start: 10.5
[freezedetect @ 0000020a] lavfi.freezedetect.freeze_duration: 3.04
[freezedetect @ 0000020a] lavfi.freezedetect.freeze_end: 13.54
frame=  900 fps=0.0 q=-0.0 size=N/A time=00:00:30.00 bitrate=N/A speed=40x
"""


def test_freezedetect_log_gives_start_and_length():
    assert cv.parse_freezedetect(FREEZE_LOG, duration=60.0) == [(10.5, pytest.approx(3.04))]


def test_a_freeze_that_runs_to_the_end_has_no_end_line_and_is_measured_to_the_clip_end():
    log = "[freezedetect @ 1] lavfi.freezedetect.freeze_start: 57.0\n"
    assert cv.parse_freezedetect(log, duration=60.0) == [(57.0, pytest.approx(3.0))]


def test_no_freeze_lines_means_no_freezes():
    assert cv.parse_freezedetect("frame=  10 fps=0.0\n", duration=5.0) == []


def test_ffmpeg_banner_is_enough_when_ffprobe_is_missing():
    banner = ("  Duration: 00:01:00.03, start: 0.000000, bitrate: 500 kb/s\n"
              "  Stream #0:0: Video: h264 (High), yuv420p, 1280x720, 480 kb/s, 30 fps, 30 tbr, 15360 tbn\n")
    info = cv.parse_ffmpeg_banner(banner)
    assert info["duration"] == pytest.approx(60.03)
    assert info["avg_fps"] == 30.0 and info["real_fps"] == 30.0


def test_frame_total_is_the_last_frame_counter_in_the_ffmpeg_log():
    log = "frame=  100 fps=0.0 q=-0.0\nframe= 1802 fps=0.0 q=-0.0 Lsize=N/A\n"
    assert cv.parse_frame_total(log) == 1802


def test_tile_plan_one_frame_every_two_seconds():
    assert cv.tile_plan(60.0, every=2, cols=5) == (30, 6)
    assert cv.tile_plan(61.0, every=2, cols=5) == (31, 7)
    assert cv.tile_plan(1.0, every=2, cols=5) == (1, 1)


# --- the verdict -------------------------------------------------------------------------------------

def test_a_clean_30_fps_clip_under_90_seconds_passes():
    assert _verdict(_probe()) == []


def test_a_25_fps_clip_is_flagged():
    out = _verdict(_probe(avg="25/1", real="25/1", frames=1500))
    assert any("30" in p and "fps" in p for p in out), out


def test_a_variable_frame_rate_clip_is_flagged_even_if_it_averages_30():
    out = _verdict(_probe(avg="30/1", real="60/1", frames=1800))
    assert any("variable" in p.lower() for p in out), out


def test_a_95_second_clip_is_flagged():
    out = _verdict(_probe(frames=2850, duration=95.0))
    assert any("90" in p for p in out), out


def test_a_three_second_freeze_is_flagged_and_a_two_second_one_is_not():
    out = _verdict(_probe(), [(10.5, 3.0)])
    assert any("freeze" in p.lower() and "10.5" in p for p in out), out
    assert _verdict(_probe(), [(10.5, 2.0)]) == []


def test_dropped_frames_show_up_as_a_sign_but_do_not_fail_a_cfr_clip():
    info = cv.parse_ffprobe_json(_probe(frames=1700, duration=60.0))      # 100 frames short of 60 x 30
    assert cv.drift_signs(info["frames"], info["duration"])
    assert cv.problems(info, []) == []
    assert cv.drift_signs(1800, 60.0) == []


def test_main_needs_two_arguments(capsys):
    assert cv.main([]) == 2
    assert "usage" in capsys.readouterr().err.lower()
