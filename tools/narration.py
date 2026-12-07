"""Voice-over script for the landing-page tutorial, and a helper that turns it into audio.

Dev tool only. Uses edge-tts (Microsoft neural voices); only these lines of text are sent to the
voice service, never any transaction data. Voice picked by Ashton on 2026-11-19: Andrew.
    python tools/narration.py <out_dir>             # the tutorial script: one mp3 per line, prints durations
    python tools/narration.py --landing <out_dir>  # the landing script, about a minute and a half (LANDING_LINES)
"""
import asyncio
import os
import subprocess
import sys

VOICE = "en-US-AndrewMultilingualNeural"
RATE = "-4%"

LINES = {
    "intro": "Hi! This is Spend Shadow. Give me under two minutes, and I'll show you how it works.",
    "upload": "Start by downloading a CSV of your transactions from your bank or card website. "
              "Then drop it right here.",
    "columns": "Spend Shadow finds the date, merchant and amount columns for you. "
               "Give them a quick look, and hit Load transactions.",
    "loaded": "Your file is held only for this session and never saved. Only fund tickers and dates go to "
              "Yahoo Finance for prices. No file handy? Use the sample statement, it works just as well.",
    "spending": "First, your spending breakdown. What you spent, your monthly average, "
                "and how much went to wants, like dining out and shopping. "
                "You can split or rename a category, or ignore a one-off, like a gift.",
    "shadow": "Now the fun part. The shadow portfolio pretends every purchase bought an index fund "
              "that same day, and shows what it would be worth today.",
    "compare": "Tap a fund to try it, and see four mixes side by side. "
               "Every dollar you spend is a dollar you could put to work.",
    "roth": "The Roth calculator starts from your own spending. What you spent on wants becomes "
            "your starting balance. Then put in a percent of your wants, or an exact dollar amount each month.",
    "redirect": "And this is where your coffee habit turns into a retirement number.",
    "proof": "Finally, Proof. The key numbers are rechecked against independent math, "
             "and you can download the Excel workbook to check them yourself.",
    "outro": "That's it. Upload your statement, or try the sample, and see what your spending could become.",
}

# The landing video, about a minute and a half (tools/record_landing.py): Home with its practice-money card, the
# sample statement, Spending, the Playground (Test an amount in three funds, a glance at Race some ETFs), the Roth
# calculator on a percent of wants, an end card. Plain and warm; it never claims "nothing is sent" (tickers go to
# Yahoo) and states no figures the pages do not show.
LANDING_LINES = {
    "welcome": "Welcome to Spend Shadow. Let's see what your spending could have grown into.",
    "practice": "No file? Try practice money, and see what it would be worth today.",
    "upload": "Upload your bank file, or use the sample statement, a fictional file we'll use here.",
    "spending": "Every purchase is sorted into a category, so you see what went to wants.",
    "playground": "Then the Playground, with no file needed.",
    "amount": "Test an amount: type what you would put in each month, and see what it grew into.",
    "compare": "Pick a third fund, and all three sit side by side, on real prices.",
    "race": "Or race a few ETFs, to see how each one grew.",
    "roth": "The Roth calculator puts a percent of your monthly wants into a Roth IRA, "
            "capped at the yearly limit.",
    "outro": "That's it. Upload your CSV, or use the sample statement. "
             "Your file is held only for this session and never saved.",
}


async def _speak(text: str, path: str) -> None:
    import edge_tts
    for attempt in range(4):  # the voice service now and then answers with no audio; a retry fixes it
        try:
            await edge_tts.Communicate(text, VOICE, rate=RATE).save(path)
            return
        except edge_tts.exceptions.NoAudioReceived:
            if attempt == 3:
                raise
            await asyncio.sleep(2)


def duration(path: str) -> float:
    """Seconds of audio, read with the ffmpeg that ships with imageio-ffmpeg."""
    import imageio_ffmpeg
    out = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-i", path], capture_output=True, text=True).stderr
    hms = out.split("Duration: ")[1].split(",")[0]
    h, m, s = hms.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def render(out_dir: str, lines: dict[str, str] | None = None) -> dict[str, tuple[str, float]]:
    """One mp3 per line (the tutorial's LINES unless another script is passed)."""
    os.makedirs(out_dir, exist_ok=True)
    clips = {}
    for key, text in (LINES if lines is None else lines).items():
        path = os.path.join(out_dir, f"{key}.mp3")
        asyncio.run(_speak(text, path))
        clips[key] = (path, duration(path))
    return clips


def parse_args(argv: list[str]) -> tuple[str, dict[str, str]]:
    """(out_dir, script) from the command line: an optional out_dir, and --landing for LANDING_LINES."""
    rest = [a for a in argv if a != "--landing"]
    return (rest[0] if rest else "narration"), (LANDING_LINES if "--landing" in argv else LINES)


if __name__ == "__main__":
    out_dir, script = parse_args(sys.argv[1:])
    clips = render(out_dir, script)
    for k, (_, d) in clips.items():
        print(f"{k:9} {d:5.1f}s")
    print(f"total    {sum(d for _, d in clips.values()):5.1f}s")
