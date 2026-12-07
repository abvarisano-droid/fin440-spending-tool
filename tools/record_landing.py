"""Record the landing how-to video (about a minute and a half): a title card, Home (the hero and the practice-money
card with its Worth today tiles), the sample statement, Spending, the Playground (Test an amount in three funds, a
glance at Race some ETFs), the Roth calculator on a percent of the monthly wants, an end card.

Dev tool only (not part of the app). It reuses the Director from tools/record_tutorial.py (captions, spotlight,
cursor) and the voice from tools/narration.py (LANDING_LINES, Andrew, edge-tts). Fictional sample only: no real
file is ever loaded, the sample button of the app is the only data source. Run it alone, with no other Streamlit server or heavy job going; it starts its
own Streamlit server on port 8545 as a child process and always stops it again, even after an error.

    uv run --with playwright --with edge-tts --with imageio-ffmpeg python tools/record_landing.py

(Playwright drives the installed Chrome. Set SPEND_SHADOW_PYTHON to the project venv's python if it is not at
<repo>/.venv, or at <main checkout>/.venv when run from a worktree under .wt/.)

How the recording stays smooth:
  * Cache warm-up first. Before recording, a throwaway browser context (nothing recorded) opens the sample, the
    Playground tabs with a third fund, and the Roth page, so every Yahoo fetch is cached on the server. The
    recording then never waits on Yahoo.
  * No jump cuts over page loads. Each load is waited out on camera (the target is on screen and no Streamlit
    spinner, stale element or running status is left) while a short caption says what is happening. If one wait runs
    past LOAD_LIMIT_S (4 s) it is logged as SLOW and that stretch is cut out as a fallback; the SLOW list is printed.
  * Eased cursor: each move is a 750 ms ease-in-out CSS transition, and the script waits for it to end before it
    presses.
  * Constant 30 fps: the finished mp4 is encoded with an fps=30 filter, -r 30 and -fps_mode cfr.
  * Length: MAX_SECONDS = 90, checked after the render; the script fails loudly if the clip is longer. The title card
    and the end card each hold at most about 2.5 s, and the end card carries a caption.

Writes assets/landing-howto.mp4 (1280x720 H.264 crf 30 with an AAC narration track, captions burned in; the site
plays it muted and a tap unmutes) and assets/landing-howto-poster.png (a frame from inside the opening title
card, so the poster and the first frame of the clip match). The clip opens on that card from its very first
frame: no fade from black, no blank page. The mp4 must stay under 4 MB: the script raises the crf if it has to,
and fails loudly if it still does not fit.

Check the result (constant 30 fps, 90 s or less, no freeze over 2 s, plus a contact sheet PNG in <out_dir>):

    uv run --with imageio-ffmpeg python tools/check_video.py assets/landing-howto.mp4 <out_dir>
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
MAX_SECONDS = 90                       # the finished clip may not be longer; checked after the render
CARD_HOLD = 2.2                        # seconds the title card is held at the start of the finished video
END_HOLD = 2.0                         # seconds the end card is held (with its caption) at the end
POSTER_AT = 0.5                        # seconds into the finished video: a frame inside the title card
CURSOR_MS = 750                        # one eased cursor move (keep in step with the #tut-cur transition below)
LOAD_LIMIT_S = 4.0                     # a wait longer than this is logged as SLOW and cut out (the fallback)
SETTLE_MS = 500                        # after a load: charts finish drawing and fonts settle (a caption is on)
SHRINK_CRFS = (32, 34, 36)             # tried in turn if crf 30 comes out over MAX_BYTES

# The opening title card (the app's light background, like the poster). It is added the moment the document
# exists, before the app draws anything, so the first recorded frame is the card and never a blank page. It shows
# once per browser tab (sessionStorage), so a later page.goto does not cover the app again.
INIT_CARD = """if (!sessionStorage.getItem('ss-card-done')) {
  const d = document.createElement('div'); d.id = 'tut-card';
  d.style.cssText = 'position:fixed;inset:0;z-index:100001;display:flex;flex-direction:column;align-items:center;'
    + 'justify-content:center;gap:16px;color:#1A1D1B;transition:opacity .7s;'
    + 'background:radial-gradient(1200px 600px at 50% 40%,#FFFFFF 0%,#EAF4F8 55%,#DCEBF2 100%)';
  d.innerHTML = '<h1 style="font:400 64px/1.05 Georgia,serif;margin:0">Welcome to Spend Shadow</h1>'
    + '<i style="width:64px;height:3px;background:#0A716C;border-radius:3px"></i>'
    + '<p style="font:400 28px/1.4 Segoe UI,Arial,sans-serif;color:#4F5752;margin:0">How it works, in about a minute and a half</p>';
  const add = () => { if (!document.documentElement) return false; document.documentElement.appendChild(d); return true; };
  if (!add()) { const mo = new MutationObserver(() => { if (add()) mo.disconnect(); }); mo.observe(document, {childList: true}); }
}"""

# On-screen captions for a phone: the clip is shown about 340 px wide, so the text is scaled up 3.8x. 44 px is
# 6% of the 720 px frame per line; light text on a near-opaque dark pill, two lines at most, centered at the bottom.
# The caption sits above the end card (z-index), so the end card carries it. The cursor glides on an ease-in-out
# curve (750 ms), which replaces the tutorial's faster ease-out.
LANDING_CAPTION_CSS = """
  #tut-cap { bottom: 36px; max-width: 1180px; padding: 14px 30px; border-radius: 26px; z-index: 100002;
    background: rgba(10,20,32,.96); color: #fff; font: 600 44px/1.2 Geist, "Segoe UI", Arial, sans-serif;
    text-align: center; backdrop-filter: none; display: -webkit-box; -webkit-line-clamp: 2;
    -webkit-box-orient: vertical; overflow: hidden; }
  #tut-cur { transition: left .75s cubic-bezier(.65,0,.35,1), top .75s cubic-bezier(.65,0,.35,1), transform .15s; }
"""

LANDING_OVERLAY_JS = ("() => { (" + rt.OVERLAY_JS.strip() + ")(); "
                      "if (document.getElementById('landing-cap-css')) return; "
                      "const s = document.createElement('style'); s.id = 'landing-cap-css'; "
                      "s.textContent = `" + LANDING_CAPTION_CSS + "`; document.head.appendChild(s); }")

# The on-screen text, shorter than the spoken lines so each fits in two big lines (90 characters at most).
CAPTIONS = {
    "welcome": "Welcome to Spend Shadow. See what your spending could have grown into.",
    "practice": "Or try it with practice money: see what it would be worth today.",
    "upload": "Upload your bank file, or use the fictional sample statement.",
    "spending": "Every purchase is sorted into a category, so you see what went to wants.",
    "playground": "Playground: try it with practice money",
    "amount": "Test an amount: type a monthly amount and see what it grew into.",
    "compare": "Pick a third fund to see all three side by side.",
    "race": "Race some ETFs: the same money in each fund, on real prices.",
    "roth": "Roth: a percent of your monthly wants goes in, up to the yearly IRA limit.",
    "outro": "Upload your CSV, or use the sample. Held only for this session, never saved.",
}

# Shown while a page load or rerun is waited out on camera (no voice): what is happening, 90 characters at most.
STATUS_CAPTIONS = {
    "sample": "Loading the fictional sample statement...",
    "playground": "Opening the Playground...",
    "amount": "Pricing your amount in each fund...",
    "pick": "Adding a third fund and getting its prices...",
    "race": "Opening the fund race...",
    "roth": "Opening the Roth calculator...",
    "mode": "Setting the Roth to a percent of your wants...",
}

DROP_CARD = """() => { sessionStorage.setItem('ss-card-done', '1'); const c = document.getElementById('tut-card');
  if (!c) return; c.style.opacity = 0; setTimeout(() => c.remove(), 700); }"""

# Move the cursor and resolve when its transition ends (a timer is the fallback when nothing moves).
GLIDE_JS = """([x, y, ms]) => new Promise(done => {
  const c = document.getElementById('tut-cur'); let over = false;
  const end = e => { if (over || (e && e.propertyName !== 'left' && e.propertyName !== 'top')) return;
    over = true; c.removeEventListener('transitionend', end); done(); };
  c.addEventListener('transitionend', end);
  setTimeout(() => end(null), ms + 150);
  c.style.left = x + 'px'; c.style.top = y + 'px';
})"""

# Streamlit is idle: no greyed-out stale element, no spinner, and the script is not running.
IDLE_JS = ("() => !document.querySelector('[data-stale=\"true\"]') && "
           "!document.querySelector('[data-testid=\"stSpinner\"]') && "
           "!document.querySelector('[data-test-script-state=\"running\"]')")

SCROLL_TOP_JS = """() => { for (const el of [document.scrollingElement, document.querySelector('[data-testid="stMain"]'),
    document.querySelector('[data-testid="stAppViewContainer"]')]) if (el) el.scrollTop = 0; }"""


def find_link(page, group, slug=None):
    """The visible top-navigation link, opening its menu (group) first when it is not on screen. Home has no slug
    in its href, so it is found by its exact href (the site root); its text cannot be matched, because textContent
    is the icon name plus the label ("homeHome")."""
    def find():
        if slug:
            return page.locator(f"a[href*='{slug}']").first
        return page.locator(f"a[href='{URL}/']").first

    link = find()
    if not (link.count() and link.is_visible()):
        page.get_by_text(group, exact=True).first.click()
        link = find()
        link.wait_for(state="visible", timeout=10000)
    return link


class LandingDirector(Director):
    """The tutorial's Director, with captions from CAPTIONS, eased cursor moves and loads waited out on camera."""

    def __init__(self, page, clips, t0):
        super().__init__(page, clips, t0)
        self.slow = []      # (what was waited for, seconds) for every wait past LOAD_LIMIT_S

    def _caption(self, text):
        self.page.evaluate("(t) => { const c = document.getElementById('tut-cap'); c.textContent = t; "
                           "c.classList.add('on'); }", text)

    def say(self, key):
        """A short status caption (no voice) that says what is happening during a wait."""
        self._caption(STATUS_CAPTIONS[key])

    def line(self, key):
        """Start a voice line now: caption on, cue logged (the tutorial's Director reads narration.LINES)."""
        self.wait_out()
        path, dur = self.clips[key]
        self.cues.append((time.monotonic() - self.t0, path))
        self._caption(CAPTIONS[key])
        self._end = time.monotonic() + dur + rt.PAD

    def glide(self, x, y):
        """Move the cursor with the eased transition and return only when it has arrived."""
        self.page.evaluate(GLIDE_JS, [x, y, CURSOR_MS])

    def point(self, selector):
        """Glide the cursor to the middle of the first element that matches."""
        box = self.page.locator(selector).first.bounding_box()
        if box is None:
            raise RuntimeError(f"point: {selector!r} is not on screen")
        self.glide(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    def settle(self, selector=None, until=None, top=True, status=None, timeout=60000):
        """Wait out a page load or rerun on camera: the target is on screen and Streamlit is idle. A status caption
        says what is happening unless a voice line is playing (its own caption stays). A wait past LOAD_LIMIT_S is
        logged as SLOW and the part past the limit is cut from the video (the fallback); returns the seconds waited."""
        if status and time.monotonic() >= self._end:
            self.say(status)
        begin = time.monotonic()
        self.page.wait_for_timeout(250)       # let Streamlit start the rerun before looking for its idle state
        if until:
            self.page.wait_for_function(until, timeout=timeout)
        if selector:
            self.page.wait_for_selector(selector, timeout=timeout)
        self.page.wait_for_function(IDLE_JS, timeout=timeout)
        if top:
            self.page.evaluate(SCROLL_TOP_JS)
        self.page.evaluate(rt.OVERLAY_JS)
        self.page.wait_for_timeout(SETTLE_MS)
        waited = time.monotonic() - begin
        if waited > LOAD_LIMIT_S:
            what = selector or until or "a page load"
            print(f"SLOW wait {waited:.1f} s for {what}: cutting the part past {LOAD_LIMIT_S:.0f} s")
            self.slow.append((what, round(waited, 1)))
            self.cuts.append((begin - self.t0 + LOAD_LIMIT_S, time.monotonic() - self.t0 - 0.1))
        return waited

    def click_button(self, selector):
        """Glide to a button, press it on screen, click it. The caller then settles the load."""
        self.point(selector)
        self.press()
        self.hold(200)
        self.page.click(selector)

    def type_into(self, selector, value):
        """Glide to a box, press it, fill it and send Enter."""
        self.point(selector)
        self.press()
        self.hold(150)
        box = self.page.locator(selector).first
        box.fill(value)
        box.press("Enter")

    def open_tab(self, label):
        """Glide to a tab (matched by its accessible name), press and click it."""
        tab = self.page.get_by_role("tab", name=label).first
        box = tab.bounding_box()
        self.glide(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        self.press()
        self.hold(200)
        tab.click()

    def choose(self, key, label):
        """Make sure a radio (by its widget key) shows the wanted option. Nothing happens when it is already
        selected; otherwise the cursor glides to it, presses it, and the rerun is waited out on camera."""
        sel = f".st-key-{key} label"
        picked = self.page.evaluate(
            "([sel, label]) => { const l = [...document.querySelectorAll(sel)].find(x => x.innerText.trim() === label);"
            " if (!l) return null; const i = l.querySelector('input'); return i ? i.checked : null; }", [sel, label])
        if picked is None:
            raise RuntimeError(f"choose: radio option {label!r} not found under .st-key-{key}")
        if picked:     # already selected: do not touch it
            return
        target = self.page.locator(sel).filter(has=self.page.get_by_text(label, exact=True)).first
        box = target.bounding_box()    # the glide ends on the very label that is clicked below
        self.glide(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        self.press()
        self.hold(200)
        target.click()
        self.settle(status="mode", top=False)

    def go(self, group, slug=None, status=None):
        """Open a page from the top navigation, with the cursor gliding to its link. The caption says where we go."""
        self.unspot()
        self.chip_off()
        if status:
            self.say(status)
        link = find_link(self.page, group, slug)
        box = link.bounding_box()
        self.glide(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        self.press()
        self.hold(200)
        link.click()


def warm_cache(browser):
    """Fill the server's price cache before recording: a throwaway context (nothing is recorded) opens the sample,
    the Playground tabs with the third fund the video picks, and the Roth page, so every Yahoo fetch is cached.
    Home comes first: its practice-money card prices VOO, and the recording shows those tiles on its first frames."""
    ctx = browser.new_context(viewport=VIEW)
    try:
        page = ctx.new_page()
        page.goto(URL)
        page.wait_for_selector(".st-key-home_amount_kpis", timeout=180000)    # the card's Worth today tiles
        page.wait_for_selector(".st-key-home_sample button", timeout=90000)
        page.click(".st-key-home_sample button")
        page.wait_for_selector(".st-key-spend_kpis", timeout=120000)
        find_link(page, "Explore", slug="playground").click()
        page.wait_for_selector(".st-key-play_test_results_card_1", timeout=180000)      # VOO and QQQ, 5 years
        page.click(".st-key-play_test_funds button:has-text('SCHD')")
        page.wait_for_selector(".st-key-play_test_results_card_2", timeout=180000)      # the third fund
        page.get_by_role("tab", name="Race some ETFs").first.click()
        page.wait_for_selector(".st-key-play_kpis", timeout=180000)
        page.wait_for_function(IDLE_JS, timeout=180000)
        find_link(page, "Your money", slug="roth").click()
        page.wait_for_selector(".st-key-roth_kpis", timeout=180000)
        page.wait_for_function(IDLE_JS, timeout=180000)
    finally:
        ctx.close()


def record(browser, video_dir, clips):
    rt.OVERLAY_JS = LANDING_OVERLAY_JS    # the Director redraws the overlay after each load; use the big captions
    ctx = browser.new_context(viewport=VIEW, record_video_dir=video_dir, record_video_size=VIEW)
    ctx.add_init_script(INIT_CARD)
    t0 = time.monotonic()
    page = ctx.new_page()
    d = LandingDirector(page, clips, t0)
    page.goto(URL)
    page.wait_for_selector("#tut-card", timeout=30000)
    page.wait_for_timeout(400)         # the card has painted; the blank page before it is trimmed off
    skip = time.monotonic() - t0       # the finished video starts here, on the title card
    page.wait_for_selector(".st-key-home_upload button", timeout=90000)
    page.wait_for_selector(".st-key-home_amount_kpis", timeout=90000)    # the practice-money card's tiles are drawn
    page.evaluate(rt.OVERLAY_JS)
    ready = time.monotonic() - t0
    if ready < skip + CARD_HOLD:       # the app was quick: keep showing the card for the full hold
        page.wait_for_timeout(int((skip + CARD_HOLD - ready) * 1000))
    else:                              # the app was slow: cut the card's dead waiting out after the hold
        d.cuts.append((skip + CARD_HOLD, ready))
    page.evaluate(DROP_CARD)

    # 1. Home, the split door (the card fades out under the first caption)
    d.line("welcome")
    d.spot(".st-key-home_hero", settle=300)
    d.wait_out()

    # 2. the practice-money card: the card, then its Worth today tiles (the prices were cached by warm_cache)
    d.line("practice")
    d.spot(".st-key-home_amount", settle=300)
    d.spot(".st-key-home_amount_kpis", settle=300)
    d.wait_out()

    # 3. the sample statement (the fictional CSV), which opens Spending
    d.line("upload")
    d.spot(".st-key-home_cta", settle=300)
    d.point(".st-key-home_upload button")
    d.hold(400)
    d.point(".st-key-home_sample button")
    d.wait_out()
    d.unspot()
    d.click_button(".st-key-home_sample button")
    d.settle(".st-key-spend_kpis", status="sample")

    # 4. Spending
    d.line("spending")
    d.spot(".st-key-spend_kpis", settle=1200)
    d.spot(".st-key-chart_by_category")
    d.wait_out()

    # 5. the Playground, Test an amount (the first tab): type a monthly amount, then a third fund, three cards
    d.go("Explore", slug="playground", status="playground")
    d.settle(".st-key-play_test_results_card_1", status="playground")
    d.line("playground")
    d.spot(".st-key-play_test_controls", settle=300)
    d.wait_out()
    d.line("amount")
    d.unspot()
    d.type_into(".st-key-play_test_monthly input", "300")
    d.settle(".st-key-play_test_results_card_1", status="amount", top=False,
             until="() => document.querySelector('.st-key-play_test_monthly input').value === '300'")
    d.spot(".st-key-play_test_results", settle=800)
    d.wait_out()
    d.line("compare")
    d.unspot()
    d.click_button(".st-key-play_test_funds button:has-text('SCHD')")
    d.settle(".st-key-play_test_results_card_2", status="pick", top=False)
    d.spot(".st-key-play_test_results", settle=1200)
    d.wait_out()

    # 6. a short glance at Race some ETFs (the next tab; the prices are cached, so it opens at once). One spotlight
    #    only: the Home card above added a step, and the clip stays under MAX_SECONDS.
    d.line("race")
    d.unspot()
    d.open_tab("Race some ETFs")
    d.settle(".st-key-play_kpis", status="race", top=False)
    d.spot(".st-key-play_kpis", settle=600)
    d.wait_out()

    # 7. the Roth calculator: a percent of the monthly wants (typing an amount above flips it to dollars,
    #    so both choices are checked and only clicked when they are not already selected)
    d.go("Your money", slug="roth", status="roth")
    d.settle(".st-key-roth_kpis", status="roth")
    d.choose("roth_mode", "My spending")
    d.choose("roth_invest_mode", "Percent of wants")
    d.line("roth")
    d.spot(".st-key-roth_pct", settle=1200)
    d.spot(".st-key-roth_inputs [data-testid='stColumn']", settle=1000)
    d.wait_out()
    d.spot(".st-key-roth_kpis", settle=600)

    # 8. end card: the outro caption is on (above the card) and the card holds only for the last END_HOLD seconds
    d.line("outro")
    lead = d._end - time.monotonic() - END_HOLD
    if lead > 0:
        page.wait_for_timeout(int(lead * 1000))
    d.unspot()
    d.card("Try it now", "Upload your CSV, or click Use the sample statement", int(END_HOLD * 1000))
    d.wait_out()

    total = time.monotonic() - t0
    path = page.video.path()
    ctx.close()
    return path, d.cues, d.cuts, skip, total, d.slow


def shrink(src, dst, crf):
    """Re-encode a finished mp4 harder (a higher crf), keeping 30 fps constant and the sound at a low bitrate."""
    import imageio_ffmpeg
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-i", src, "-c:v", "libx264", "-crf", str(crf),
                    "-r", "30", "-fps_mode", "cfr", "-preset", "slow", "-c:a", "aac", "-b:a", "48k",
                    "-movflags", "+faststart", dst],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def check_length(seconds):
    """Fail loudly if the finished clip is longer than MAX_SECONDS."""
    if seconds > MAX_SECONDS:
        raise SystemExit(f"The finished video is {seconds:.1f} s, over the {MAX_SECONDS} s limit. "
                         "Shorten a line, a hold or a spotlight and record again.")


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
    """One frame from inside the opening title card (POSTER_AT < CARD_HOLD), so the still matches the first frame."""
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
                                 "--server.address", "localhost",
                                 "--server.port", str(PORT), "--browser.gatherUsageStats", "false"],
                                cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_for_server(proc)
        clips = narration.render(os.path.join(tmp, "voice"), narration.LANDING_LINES)
        rt.OUT_W, rt.OUT_H = VIEW["width"], VIEW["height"]    # to_mp4 scales to these (1280x720, crf 30, AAC 64k)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            try:
                warm_cache(browser)       # prices cached on the server, so the recording never waits on Yahoo
                webm, cues, cuts, skip, total, slow = record(browser, tmp, clips)
            finally:
                browser.close()
        length = rt.to_mp4(webm, OUT, cues, cuts, skip, total, fade_in=0, cfr=True)    # open on the card, constant 30 fps
        check_length(length)
        crf = fit_under_budget(OUT, tmp)
        make_poster(OUT, POSTER)
        print("saved", OUT, f"{os.path.getsize(OUT) / 1e6:.2f} MB, {length:.0f} s, crf {crf}, {len(cuts)} cuts")
        print("poster", POSTER)
        print(f"{len(slow)} slow waits" + (": " + ", ".join(f"{w} ({s} s)" for w, s in slow) if slow else ""))
        print("check it: python tools/check_video.py assets/landing-howto.mp4 <out_dir>")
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
