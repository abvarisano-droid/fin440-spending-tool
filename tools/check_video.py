"""Check a finished video: is it smooth, short enough and free of frozen stretches?

Dev tool only (not part of the app). Reports duration, frame count, average and real frame rate, signs of dropped
or duplicate frames, and any frozen stretch over 2 s, and writes a contact sheet (one frame every 2 s) as a PNG.
Exits 1 when the clip is not constant 30 fps, is over 90 s, or has a freeze over 2 s; 0 when it is clean.

    uv run --with imageio-ffmpeg python tools/check_video.py assets/landing-howto.mp4 <out_dir>

ffprobe is used when it is on PATH; otherwise the ffmpeg that ships with imageio-ffmpeg is read instead. The parsing
and the verdict are pure functions (parse_*, drift_signs, tile_plan, problems), tested on sample text.
"""
import json
import math
import os
import re
import shutil
import subprocess
import sys

TARGET_FPS = 30.0
MAX_SECONDS = 90.0
MAX_FREEZE_S = 2.0
FREEZE_NOISE = "0.003"      # freezedetect n: how little the picture may change and still count as frozen
SHEET_EVERY_S = 2
SHEET_COLS = 5
FPS_TOLERANCE = 0.01
DRIFT_FRAMES = 3            # frames short or over (against duration x 30) before it is called a sign of a drop


def parse_rate(text):
    """'30/1' -> 30.0, '30000/1001' -> 29.97, '0/0' -> 0.0, '25' -> 25.0."""
    text = str(text).strip()
    if "/" in text:
        num, den = text.split("/", 1)
        return float(num) / float(den) if float(den) else 0.0
    return float(text) if text else 0.0


def parse_ffprobe_json(text):
    """Duration, frame count and both frame rates from `ffprobe -show_entries ... -of json` output."""
    data = json.loads(text)
    streams = data.get("streams") or []
    if not streams:
        raise ValueError("no video stream found")
    s = streams[0]
    duration = float(s.get("duration") or (data.get("format") or {}).get("duration") or 0)
    frames = int(s.get("nb_read_frames") or s.get("nb_frames") or 0)
    return {"duration": duration, "frames": frames,
            "avg_fps": parse_rate(s.get("avg_frame_rate", "0/0")), "real_fps": parse_rate(s.get("r_frame_rate", "0/0"))}


def parse_ffmpeg_banner(text):
    """The same facts (no frame count) from the `ffmpeg -i file` banner, for when ffprobe is missing."""
    dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if not dur:
        raise ValueError("no Duration line in the ffmpeg output")
    h, m, s = dur.groups()
    seconds = int(h) * 3600 + int(m) * 60 + float(s)
    fps = re.search(r"(\d+(?:\.\d+)?)\s+fps", text)
    tbr = re.search(r"(\d+(?:\.\d+)?)\s+tbr", text)
    return {"duration": seconds, "frames": 0, "avg_fps": float(fps.group(1)) if fps else 0.0,
            "real_fps": float(tbr.group(1)) if tbr else 0.0}


def parse_frame_total(log):
    """The last `frame=  N` counter in an ffmpeg progress log (0 when there is none)."""
    counts = re.findall(r"frame=\s*(\d+)", log)
    return int(counts[-1]) if counts else 0


def parse_freezedetect(log, duration):
    """[(start, length)] from freezedetect log lines; a freeze with no end line runs to the end of the clip."""
    freezes, start = [], None
    for line in log.splitlines():
        m = re.search(r"freezedetect\.(freeze_start|freeze_duration|freeze_end):\s*(-?\d+(?:\.\d+)?)", line)
        if not m:
            continue
        kind, value = m.group(1), float(m.group(2))
        if kind == "freeze_start":
            if start is not None:       # a start with no duration before the next one: measure it to the clip end
                freezes.append((start, max(0.0, duration - start)))
            start = value
        elif kind == "freeze_duration" and start is not None:
            freezes.append((start, value))
            start = None
    if start is not None:
        freezes.append((start, max(0.0, duration - start)))
    return freezes


def drift_signs(frames, duration, fps=TARGET_FPS):
    """Signs of dropped or duplicated frames: the frame count against duration x fps."""
    if not frames:
        return []
    expected = duration * fps
    diff = frames - expected
    if abs(diff) <= DRIFT_FRAMES:
        return []
    word = "dropped" if diff < 0 else "duplicated"
    return [f"frame count {frames} vs {expected:.0f} expected (duration x {fps:.0f}): about {abs(diff):.0f} {word}"]


def tile_plan(duration, every=SHEET_EVERY_S, cols=SHEET_COLS):
    """(frames on the contact sheet, rows) for one frame every `every` seconds."""
    count = max(1, math.ceil(duration / every))
    return count, math.ceil(count / cols)


def problems(info, freezes, max_seconds=MAX_SECONDS):
    """The reasons this clip fails (empty list: it passes). Frame drift is reported by drift_signs, not here."""
    out = []
    avg, real = info["avg_fps"], info["real_fps"]
    if abs(avg - real) > FPS_TOLERANCE:
        out.append(f"variable frame rate: average {avg:.3f} fps but real {real:.3f} fps (need constant 30 fps)")
    elif abs(avg - TARGET_FPS) > FPS_TOLERANCE:
        out.append(f"{avg:.3f} fps, need constant 30 fps")
    if info["duration"] > max_seconds:
        out.append(f"{info['duration']:.1f} s is over the {max_seconds:.0f} s limit")
    for start, length in freezes:
        if length > MAX_FREEZE_S:
            out.append(f"freeze of {length:.1f} s starting at {start:.1f} s (limit {MAX_FREEZE_S:.0f} s)")
    return out


# --- running the tools (not unit tested: needs real media) ---------------------------------------------

def _ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _run(args):
    return subprocess.run(args, capture_output=True, text=True, check=False)


def probe(path):
    """Facts about the clip: ffprobe when it is on PATH, else the ffmpeg banner plus a frame count."""
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        out = _run([ffprobe, "-v", "error", "-select_streams", "v:0", "-count_frames", "-show_entries",
                    "stream=avg_frame_rate,r_frame_rate,nb_read_frames,duration:format=duration", "-of", "json", path])
        return parse_ffprobe_json(out.stdout)
    ff = _ffmpeg()
    info = parse_ffmpeg_banner(_run([ff, "-hide_banner", "-i", path]).stderr)
    info["frames"] = parse_frame_total(_run([ff, "-hide_banner", "-i", path, "-map", "0:v:0", "-f", "null", "-"]).stderr)
    return info


def find_freezes(path, duration):
    log = _run([_ffmpeg(), "-hide_banner", "-i", path, "-vf", f"freezedetect=n={FREEZE_NOISE}:d={MAX_FREEZE_S:g}",
                "-map", "0:v:0", "-f", "null", "-"]).stderr
    return parse_freezedetect(log, duration)


def kept_by_mpdecimate(path):
    """Frames mpdecimate keeps (it drops near-identical ones): a rough duplicate-frame gauge, shown for information."""
    log = _run([_ffmpeg(), "-hide_banner", "-i", path, "-vf", "mpdecimate", "-map", "0:v:0", "-f", "null", "-"]).stderr
    return parse_frame_total(log)


def contact_sheet(path, out_dir, duration):
    count, rows = tile_plan(duration)
    png = os.path.join(out_dir, "contact-sheet.png")
    vf = f"fps=1/{SHEET_EVERY_S},scale=320:-1,tile={SHEET_COLS}x{rows}"
    _run([_ffmpeg(), "-y", "-hide_banner", "-i", path, "-vf", vf, "-frames:v", "1", png])
    return png if os.path.exists(png) else None


def main(argv):
    if len(argv) != 2:
        print("usage: python tools/check_video.py <video.mp4> <out_dir>", file=sys.stderr)
        return 2
    path, out_dir = argv
    if not os.path.isfile(path):
        print(f"no such file: {path}", file=sys.stderr)
        return 2
    os.makedirs(out_dir, exist_ok=True)
    info = probe(path)
    freezes = find_freezes(path, info["duration"])
    signs = drift_signs(info["frames"], info["duration"])
    kept = kept_by_mpdecimate(path)
    sheet = contact_sheet(path, out_dir, info["duration"])
    print(f"file        {path}")
    print(f"duration    {info['duration']:.2f} s (limit {MAX_SECONDS:.0f} s)")
    print(f"frames      {info['frames']} (expected about {info['duration'] * TARGET_FPS:.0f} at 30 fps)")
    print(f"frame rate  average {info['avg_fps']:.3f} fps, real {info['real_fps']:.3f} fps")
    print(f"mpdecimate  keeps {kept} frames (info only: near-identical frames are normal on a still page)")
    for s in signs:
        print("sign        " + s)
    for start, length in freezes:
        print(f"freeze      {length:.1f} s from {start:.1f} s")
    print(f"sheet       {sheet or 'NOT WRITTEN'}")
    fails = problems(info, freezes)
    for f in fails:
        print("FAIL        " + f)
    print("FAIL" if fails else "PASS")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
