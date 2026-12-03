"""Record the ~40 second landing video: Home, the sample statement, Spending, the practice money card, Proof.

Dev tool only (not part of the app). It reuses the Director from tools/record_tutorial.py (captions, spotlight,
cursor, jump cuts over page loads) and the voice from tools/narration.py (LANDING_LINES, Andrew, edge-tts).
Fictional sample only. Run it alone, with no other Streamlit server or heavy job going; it starts its own
Streamlit server on port 8545 as a child process and always stops it again, even after an error.

    uv run --with playwright --with edge-tts --with imageio-ffmpeg python tools/record_landing.py

(Playwright drives the installed Chrome. Set SPEND_SHADOW_PYTHON to the project venv's python if it is not at
<repo>/.venv, or at <main checkout>/.venv when run from a worktree under .wt/.)

Writes assets/landing-howto.mp4 (1280x720 H.264 crf 30 with an AAC narration track, captions burned in; the site
plays it muted and a tap unmutes) and assets/landing-howto-poster.png (a still from the first seconds, Home's
split door). The mp4 must stay under 4 MB: the script raises the crf if it has to, and fails loudly if it
still does not fit.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import narration  # noqa: E402
import record_tutorial as rt  # noqa: E402
from record_tutorial import Director  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
PORT = 8545
URL = f"http://localhost:{PORT}"
OUT = os.path.join(ROOT, "assets", "landing-howto.mp4")
POSTER = os.path.join(ROOT, "assets", "landing-howto-poster.png")
VIEW = dict(width=1280, height=720)    # CSS pixels, and the size of the finished video
MAX_BYTES = 4_000_000                  # the site's budget for this file
POSTER_AT = 2.0                        # seconds into the finished video: Home, after the fade-in
SHRINK_CRFS = (32, 34, 36)             # tried in turn if crf 30 comes out over MAX_BYTES

# The tutorial's start-up card says "under two minutes"; this one says what this video is. It shows once per
# browser tab (sessionStorage), so a later page.goto does not cover the app again.
INIT_CARD = """if (!sessionStorage.getItem('ss-card-done')) document.addEventListener('DOMContentLoaded', () => {
  const d = document.createElement('div'); d.id = 'tut-card';
  d.style.cssText = 'position:fixed;inset:0;z-index:100001;display:flex;flex-direction:column;align-items:center;'
    + 'justify-content:center;gap:16px;color:#1A1D1B;transition:opacity .7s;'
    + 'background:radial-gradient(1200px 600px at 50% 40%,#FFFFFF 0%,#EAF4F8 55%,#DCEBF2 100%)';
  d.innerHTML = '<h1 style="font:400 64px/1.05 Georgia,serif;margin:0">Spend Shadow</h1>'
    + '<i style="width:64px;height:3px;background:#0A716C;border-radius:3px"></i>'
    + '<p style="font:400 24px/1.4 Segoe UI,Arial,sans-serif;color:#4F5752;margin:0">How it works, in about 40 seconds</p>';
  document.body.appendChild(d); });"""

DROP_CARD = """() => { sessionStorage.setItem('ss-card-done', '1'); const c = document.getElementById('tut-card');
  if (!c) return; c.style.opacity = 0; setTimeout(() => c.remove(), 700); }"""


class LandingDirector(Director):
    """The tutorial's Director, with captions from LANDING_LINES and in-session navigation by link."""

    def line(self, key):
        """Start a voice line now: caption on, cue logged (the tutorial's Director reads narration.LINES)."""
        self.wait_out()
        path, dur = self.clips[key]
        self.cues.append((time.monotonic() - self.t0, path))
        self.page.evaluate("(t) => { const c = document.getElementById('tut-cap'); c.textContent = t; "
                           "c.classList.add('on'); }", narration.LANDING_LINES[key])
        self._end = time.monotonic() + dur + rt.PAD

    def click_button(self, selector):
        """Glide to a button, press it on screen, click it. The load that follows is cut from the video."""
        self.point(selector)
        self.press()
        self.hold(200)
        self.clicked = time.monotonic() - self.t0
        self.page.click(selector)

    def go(self, title, group, slug=None):
        """Open a page from the top navigation. The link is used when it is on screen; otherwise its menu
        (group) is opened first. Home has no slug in its href, so it is found by its exact href (the site root);
        its text cannot be matched, because textContent is the icon name plus the label ("homeHome")."""
        p = self.page
        self.unspot()
        self.caption_off()
        self.chip_off()

        def find():
            if slug:
                return p.locator(f"a[href*='{slug}']").first
            return p.locator(f"a[href='{URL}/']").first

        link = find()
        if not (link.count() and link.is_visible()):
            p.get_by_text(group, exact=True).first.click()
            link = find()
            link.wait_for(state="visible", timeout=10000)
        box = link.bounding_box()
        p.evaluate("([x, y]) => { const c = document.getElementById('tut-cur'); c.style.left = x + 'px'; "
                   "c.style.top = y + 'px'; }", [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2])
        p.wait_for_timeout(950)
        self.press()
        p.wait_for_timeout(200)
        self.clicked = time.monotonic() - self.t0
        link.click()


def record(browser, video_dir, clips):
    ctx = browser.new_context(viewport=VIEW, record_video_dir=video_dir, record_video_size=VIEW)
    ctx.add_init_script(INIT_CARD)
    t0 = time.monotonic()
    page = ctx.new_page()
    d = LandingDirector(page, clips, t0)
    page.goto(URL)
    page.wait_for_selector(".st-key-home_upload button", timeout=90000)
    page.wait_for_selector(".st-key-home_amount_kpis", timeout=90000)    # the card has its first prices
    page.evaluate(rt.OVERLAY_JS)
    page.wait_for_timeout(1200)
    page.evaluate(DROP_CARD)
    page.wait_for_timeout(900)
    skip = time.monotonic() - t0      # everything before this is loading; trimmed off later

    # 1. Home, the split door
    d.line("welcome")
    d.wait_out()

    # 2. the sample statement (the fictional CSV), which opens Spending
    d.line("upload")
    d.spot(".st-key-home_cta", settle=300)
    d.point(".st-key-home_upload button")
    d.hold(500)
    d.point(".st-key-home_sample button")
    d.wait_out()
    d.unspot()
    d.click_button(".st-key-home_sample button")
    d.load(".st-key-spend_kpis")

    # 3. Spending
    d.line("spending")
    d.spot(".st-key-spend_kpis", settle=1500)
    d.spot(".st-key-chart_by_category")
    d.wait_out()

    # 4. back to Home: the practice money card
    d.go("Home", "Start")
    d.load(".st-key-home_amount_kpis")
    d.line("practice")
    d.spot(".st-key-home_amount", settle=600)
    d.point(".st-key-home_monthly input")
    d.wait_out()
    d.press()
    d.hold(150)
    d.clicked = time.monotonic() - t0
    box = page.locator(".st-key-home_monthly input")
    box.fill("250")
    box.press("Enter")
    d.unspot()
    d.load(until="() => document.querySelector('.st-key-home_monthly input').value === '250'", top=False)
    d.line("grow")
    d.spot(".st-key-home_amount_kpis", settle=1500)
    d.wait_out()

    # 5. Proof, 8 of 8
    d.go("Proof", "Explore", slug="proof")
    d.load(".st-key-proof_checks")
    d.line("proof")
    d.spot(".st-key-proof_checks", settle=2000)
    d.wait_out()

    # 6. end card
    d.unspot()
    d.caption_off()
    d.card("Try it now", "Upload your CSV, or click Use the sample statement", 600)
    d.line("outro")
    d.wait_out()
    d.hold(500)

    total = time.monotonic() - t0
    path = page.video.path()
    ctx.close()
    return path, d.cues, d.cuts, skip, total


def shrink(src, dst, crf):
    """Re-encode a finished mp4 harder (a higher crf), keeping the sound at a low bitrate."""
    import imageio_ffmpeg
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-i", src, "-c:v", "libx264", "-crf", str(crf),
                    "-preset", "slow", "-c:a", "aac", "-b:a", "48k", "-movflags", "+faststart", dst],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def fit_under_budget(path, tmp):
    """Fail loudly if the video is over MAX_BYTES after the harder re-encodes."""
    crf_used = 30
    for crf in SHRINK_CRFS:
        if os.path.getsize(path) <= MAX_BYTES:
            break
        smaller = os.path.join(tmp, f"shrunk-{crf}.mp4")
        shrink(path, smaller, crf)
        shutil.move(smaller, path)
        crf_used = crf
    size = os.path.getsize(path)
    if size > MAX_BYTES:
        raise SystemExit(f"{path} is {size} bytes, over the {MAX_BYTES} byte limit even at crf {crf_used}. "
                         "Shorten the script or the page time and record again.")
    return crf_used


def make_poster(mp4, png):
    """One frame of the finished video, so the still matches what a visitor sees."""
    import imageio_ffmpeg
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-ss", str(POSTER_AT), "-i", mp4,
                    "-frames:v", "1", png], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not os.path.exists(png):
        raise SystemExit(f"no poster written to {png}")


def project_python():
    """The project venv's python (it has Streamlit; the python running this script may be uv's bare one)."""
    candidates = [os.environ.get("SPEND_SHADOW_PYTHON", "")]
    for base in (ROOT, os.path.abspath(os.path.join(ROOT, "..", "..")), os.path.abspath(os.path.join(ROOT, ".."))):
        candidates += [os.path.join(base, ".venv", "Scripts", "python.exe"), os.path.join(base, ".venv", "bin", "python")]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    raise SystemExit("Project venv python not found. Set SPEND_SHADOW_PYTHON to its path.")


def server_up():
    try:
        with urllib.request.urlopen(f"{URL}/_stcore/health", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def wait_for_server(proc, seconds=120):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise SystemExit(f"Streamlit exited early with code {proc.returncode}.")
        if server_up():
            return
        time.sleep(1)
    raise SystemExit(f"Streamlit did not answer on port {PORT} within {seconds} s.")


def main():
    if server_up():
        raise SystemExit(f"Something already answers on port {PORT}. Stop it first: this script runs its own server.")
    py = project_python()
    tmp = tempfile.mkdtemp(prefix="spend-shadow-landing-")
    proc = None
    try:
        proc = subprocess.Popen([py, "-m", "streamlit", "run", "streamlit_app.py", "--server.headless", "true",
                                 "--server.port", str(PORT), "--browser.gatherUsageStats", "false"],
                                cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_for_server(proc)
        clips = narration.render(os.path.join(tmp, "voice"), narration.LANDING_LINES)
        rt.OUT_W, rt.OUT_H = VIEW["width"], VIEW["height"]    # to_mp4 scales to these (1280x720, crf 30, AAC 64k)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            try:
                webm, cues, cuts, skip, total = record(browser, tmp, clips)
            finally:
                browser.close()
        length = rt.to_mp4(webm, OUT, cues, cuts, skip, total)
        crf = fit_under_budget(OUT, tmp)
        make_poster(OUT, POSTER)
        print("saved", OUT, f"{os.path.getsize(OUT) / 1e6:.2f} MB, {length:.0f} s, crf {crf}, {len(cuts)} cuts")
        print("poster", POSTER)
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
