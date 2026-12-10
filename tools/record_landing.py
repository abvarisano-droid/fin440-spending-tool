"""Record the how-to video (under about 75 s): a title card, Home (the two paths, What files work, Best way to
use it), the Playground (one action), the Need help popover (a starter question and its stepped answer), the FAQ
page (top menu FAQ, a search), a short end card.

Dev tool only (not part of the app). It reuses the Director from tools/record_tutorial.py (captions, spotlight,
cursor, jump cuts over page loads) and the voice from tools/narration.py (LANDING_LINES, Andrew, edge-tts).
The motion is sharp: the overlay CSS below overrides the Director's slow defaults, and the LandingDirector
subclass shortens its glides and settles, without touching the tutorial recorder. Home's own demo video is
frozen on its still in the recording (the shipped page is not changed).
Fictional sample only. Run it alone, with no other Streamlit server or heavy job going; it starts its own
Streamlit server on port 8545 as a child process and always stops it again, even after an error.

    uv run --with playwright --with edge-tts --with imageio-ffmpeg python tools/record_landing.py

(Playwright drives the installed Chrome. Set SPEND_SHADOW_PYTHON to the project venv's python if it is not at
<repo>/.venv, or at <main checkout>/.venv when run from a worktree under .wt/.)

Writes assets/landing-howto.mp4 (1280x720 H.264 crf 30 with an AAC narration track, captions burned in; the site
plays it muted and a tap unmutes) and assets/landing-howto-poster.png (a frame from inside the opening title
card, so the poster and the first frame of the clip match). The clip opens on that card from its very first
frame: no fade from black, no blank page. The mp4 must stay under 4 MB: the script raises the crf if it has to,
and fails loudly if it still does not fit.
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
SAMPLE_PDF = os.path.join(ROOT, "tests", "fixtures", "sample_statement.pdf")    # fictional, from tools/make_sample_pdf.py
MAX_BYTES = 4_000_000                 # the site's budget for this file
CARD_HOLD = 1.6                        # seconds the title card is held at the start of the finished video
POSTER_AT = 0.5                        # seconds into the finished video: a frame inside the title card
SHRINK_CRFS = (32, 34, 36)             # tried in turn if crf 30 comes out over MAX_BYTES

# The opening title card (the app's light background, like the poster). It is added the moment the document
# exists, before the app draws anything, so the first recorded frame is the card and never a blank page. It shows
# once per browser tab (sessionStorage), so a later page.goto does not cover the app again.
INIT_CARD = """if (!sessionStorage.getItem('ss-card-done')) {
  const d = document.createElement('div'); d.id = 'tut-card';
  d.style.cssText = 'position:fixed;inset:0;z-index:100001;display:flex;flex-direction:column;align-items:center;'
    + 'justify-content:center;gap:16px;color:#1A1D1B;transition:opacity .15s;'
    + 'background:radial-gradient(1200px 600px at 50% 40%,#FFFFFF 0%,#EAF4F8 55%,#DCEBF2 100%)';
  d.innerHTML = '<h1 style="font:400 64px/1.05 Georgia,serif;margin:0">Welcome to Spend Shadow</h1>'
    + '<i style="width:64px;height:3px;background:#0A716C;border-radius:3px"></i>'
    + '<p style="font:400 28px/1.4 Segoe UI,Arial,sans-serif;color:#4F5752;margin:0">How it works, in under a minute</p>';
  const add = () => { if (!document.documentElement) return false; document.documentElement.appendChild(d); return true; };
  if (!add()) { const mo = new MutationObserver(() => { if (add()) mo.disconnect(); }); mo.observe(document, {childList: true}); }
}"""

# Home's own demo video must not play (or show) inside the recording: an init script, run on every page load of
# the recording browser only, hides the clip and shows the poster still (the same two rules the shipped CSS uses
# under reduced motion), and pauses any video it finds. The shipped page and styles are untouched.
FREEZE_HOME_VIDEO = """(() => {
  const css = '.st-key-home_media:has([data-testid="stImage"]) [data-testid="stElementContainer"]:has(video)'
    + ' { display: none !important; }'
    + ' .st-key-home_media:has(video) [data-testid="stElementContainer"]:has([data-testid="stImage"])'
    + ' { display: block !important; }';
  const freeze = () => {
    for (const v of document.querySelectorAll('.st-key-home_media video')) {
      if (!v.paused) v.pause();
      if (v.currentTime) v.currentTime = 0;
      if (!v.dataset.frozen) { v.dataset.frozen = '1'; v.autoplay = false; v.addEventListener('play', () => v.pause()); }
    }
  };
  const add = () => {
    if (!document.documentElement) return false;
    const s = document.createElement('style'); s.id = 'landing-freeze-css'; s.textContent = css;
    document.documentElement.appendChild(s);
    new MutationObserver(freeze).observe(document.documentElement, {childList: true, subtree: true});
    return true;
  };
  if (!add()) { const mo = new MutationObserver(() => { if (add()) mo.disconnect(); }); mo.observe(document, {childList: true}); }
})();"""

# On-screen captions for a phone: the clip is shown about 340 px wide, so the text is scaled up 3.8x. 44 px is
# 6% of the 720 px frame per line; light text on a near-opaque dark pill, two lines at most, centered at the bottom.
# Motion is sharp, with the DESIGN.md ease-out token: enters 160 to 220 ms (transform plus opacity), exits 120 to
# 150 ms; the cursor glide is the slowest at 400 ms. The !important rules beat the Director's .4 s to .9 s defaults.
LANDING_CAPTION_CSS = """
  #tut-cap { bottom: 36px; max-width: 1180px; padding: 14px 30px; border-radius: 26px;
    background: rgba(10,20,32,.96); color: #fff; font: 600 44px/1.2 Geist, "Segoe UI", Arial, sans-serif;
    text-align: center; backdrop-filter: none; display: -webkit-box; -webkit-line-clamp: 2;
    -webkit-box-orient: vertical; overflow: hidden; z-index: 100002;
    transition: opacity .13s cubic-bezier(.2,.8,.2,1), transform .13s cubic-bezier(.2,.8,.2,1) !important; }
  #tut-cap.on { opacity: 1; transform: translateX(-50%) translateY(0);
    transition: opacity .2s cubic-bezier(.2,.8,.2,1), transform .2s cubic-bezier(.2,.8,.2,1) !important;
    animation: ss-cap-in .2s cubic-bezier(.2,.8,.2,1); }
  @keyframes ss-cap-in { from { opacity: 0; transform: translateX(-50%) translateY(14px); } }
  #tut-spot { transform: scale(1); transition: left .22s cubic-bezier(.2,.8,.2,1), top .22s cubic-bezier(.2,.8,.2,1),
    width .22s cubic-bezier(.2,.8,.2,1), height .22s cubic-bezier(.2,.8,.2,1), opacity .18s cubic-bezier(.2,.8,.2,1),
    transform .2s cubic-bezier(.2,.8,.2,1) !important; }
  #tut-spot[style*="opacity: 0;"] { transform: scale(.97); transition: left .22s cubic-bezier(.2,.8,.2,1),
    top .22s cubic-bezier(.2,.8,.2,1), width .22s cubic-bezier(.2,.8,.2,1), height .22s cubic-bezier(.2,.8,.2,1),
    opacity .13s cubic-bezier(.2,.8,.2,1), transform .13s cubic-bezier(.2,.8,.2,1) !important; }
  #tut-cur { transition: left .4s cubic-bezier(.2,.8,.2,1), top .4s cubic-bezier(.2,.8,.2,1),
    transform .12s cubic-bezier(.2,.8,.2,1) !important; }
  #tut-card { transition: opacity .15s cubic-bezier(.2,.8,.2,1) !important; }
"""

LANDING_OVERLAY_JS = ("() => { (" + rt.OVERLAY_JS.strip() + ")(); "
                      "if (document.getElementById('landing-cap-css')) return; "
                      "const s = document.createElement('style'); s.id = 'landing-cap-css'; "
                      "s.textContent = `" + LANDING_CAPTION_CSS + "`; document.head.appendChild(s); }")

# The on-screen text, shorter than the spoken lines so each fits in two big lines (90 characters at most).
CAPTIONS = {
    "welcome": "Welcome to Spend Shadow. See what your spending could have grown into.",
    "paths": "Two paths: upload your bank file, or try the Playground.",
    "files": "What files work: CSV exports from your bank or card site.",
    "best": "Best way to use it: a few months of history, uploaded, then review.",
    "pdf": "A PDF works too: we turn it into a CSV you can download.",
    "playground": "Playground: for typed amounts, with practice money",
    "help_open": "Stuck? Open Need help.",
    "help_ask": "Tap a starter question.",
    "help_steps": "The answer comes back in steps.",
    "faq": "FAQ in the top menu: search it, or pick a tab.",
    "outro": "Upload your CSV or try the Playground. Held only for this session, never saved.",
}

DROP_CARD = """() => { sessionStorage.setItem('ss-card-done', '1'); const c = document.getElementById('tut-card');
  if (!c) return; c.style.opacity = 0; setTimeout(() => c.remove(), 150); }"""

PAD = 0.2             # breath after each voice line, seconds (the tutorial uses 0.35)
GLIDE_MS = 420        # the cursor glide (CSS .4 s) plus a beat to land
PRESS_MS = 120        # the press reads on screen this long before the click
SETTLE_MS = 450       # charts finish drawing after a load
END_CARD_MS = 150     # the end card fades in; the outro voice (about 3 s) and a short tail finish it
END_TAIL_MS = 450     # silence after the outro, so the closing fade does not dim the last word

# Like the Director's spot(), but the scroll takes 350 ms (ease-out) and the spotlight is placed without the
# extra 750 ms wait, so a spotlight step costs well under half a second.
SPOT_JS = """([sel, pad]) => new Promise(done => {
    const e = document.querySelector(sel); const s = document.getElementById('tut-spot');
    if (!e) { s.style.opacity = 0; return done(); }
    let box = e.parentElement;
    while (box && box !== document.body && !(box.scrollHeight > box.clientHeight + 2 &&
           /(auto|scroll)/.test(getComputedStyle(box).overflowY))) box = box.parentElement;
    const scroller = (box && box !== document.body) ? box : document.scrollingElement;
    const view = scroller === document.scrollingElement ? window.innerHeight : scroller.clientHeight;
    const r = e.getBoundingClientRect();
    const from = scroller.scrollTop;
    const max = scroller.scrollHeight - view;
    const to = Math.max(0, Math.min(max, from + r.top + r.height / 2 - view / 2 - 20));
    const dur = Math.abs(to - from) < 4 ? 0 : 350;
    const t0 = performance.now();
    const ease = t => 1 - Math.pow(1 - t, 3);
    const place = () => { const c = e.getBoundingClientRect();
        Object.assign(s.style, {left: (c.left - pad) + 'px', top: (c.top - pad) + 'px',
          width: (c.width + 2 * pad) + 'px', height: (c.height + 2 * pad) + 'px', opacity: 1}); };
    const step = now => {
        const k = dur ? Math.min(1, (now - t0) / dur) : 1;
        scroller.scrollTop = from + (to - from) * ease(k);
        if (k < 1) requestAnimationFrame(step); else { place(); setTimeout(done, 220); }
    };
    requestAnimationFrame(step);
})"""


class LandingDirector(Director):
    """The tutorial's Director, with captions from LANDING_LINES, in-session navigation by link, and shorter
    glides, settles and holds (the overlay CSS makes the matching enters and exits fast)."""

    def line(self, key, pad=PAD):
        """Start a voice line now: caption on, cue logged (the tutorial's Director reads narration.LINES).
        The caption is taken off and put back after a reflow, so each line replays its quick enter."""
        self.wait_out()
        path, dur = self.clips[key]
        self.cues.append((time.monotonic() - self.t0, path))
        self.page.evaluate("(t) => { const c = document.getElementById('tut-cap'); c.classList.remove('on'); "
                           "c.textContent = t; void c.offsetWidth; c.classList.add('on'); }", CAPTIONS[key])
        self._end = time.monotonic() + dur + pad

    def spot(self, selector, pad=10, settle=0):
        """Scroll the block to the middle in 350 ms and glide the spotlight onto it (see SPOT_JS)."""
        self.page.evaluate(SPOT_JS, [selector, pad])
        if settle:
            self.page.wait_for_timeout(settle)

    def unspot(self):
        self.page.evaluate("() => { document.getElementById('tut-spot').style.opacity = 0; }")
        self.page.wait_for_timeout(150)

    def point(self, selector, text=None):
        """Glide the cursor to an element (optionally the first whose text matches) and let it land."""
        self.page.evaluate("""([sel, text]) => {
            let e = [...document.querySelectorAll(sel)].find(x => !text || x.innerText.trim().startsWith(text));
            if (!e) return; const b = e.getBoundingClientRect(); const c = document.getElementById('tut-cur');
            c.style.left = (b.left + b.width / 2) + 'px'; c.style.top = (b.top + b.height / 2) + 'px'; }""",
                           [selector, text])
        self.page.wait_for_timeout(GLIDE_MS)

    def load(self, selector=None, until=None, top=True, timeout=60000):
        """Wait out a page load or re-render with no voice playing; that stretch is cut from the video. Same as
        the Director's, with a 150 ms first wait and a short settle for charts and fonts."""
        self.wait_out()
        start = time.monotonic() - self.t0
        if self.clicked is not None:      # cut from the click itself, so no half-drawn frame shows
            start, self.clicked = min(start, self.clicked), None
        self.page.wait_for_timeout(150)
        if until:
            self.page.wait_for_function(until, timeout=timeout)
        if selector:
            self.page.wait_for_selector(selector, timeout=timeout)
        self.page.wait_for_function("() => !document.querySelector('[data-stale=\"true\"]') && "
                                    "!document.querySelector('[data-testid=\"stSpinner\"]')", timeout=timeout)
        if top:
            self.page.evaluate("""() => { for (const el of [document.scrollingElement,
                document.querySelector('[data-testid="stMain"]'),
                document.querySelector('[data-testid="stAppViewContainer"]')]) if (el) el.scrollTop = 0; }""")
        self.page.evaluate(rt.OVERLAY_JS)
        self.page.wait_for_timeout(SETTLE_MS)
        self.cuts.append((start + 0.05, time.monotonic() - self.t0 - 0.1))

    def click_button(self, selector):
        """Glide to a button, press it on screen, click it. The load that follows is cut from the video."""
        self.point(selector)
        self.press()
        self.hold(PRESS_MS)
        self.clicked = time.monotonic() - self.t0
        self.page.click(selector)

    def choose(self, key, label):
        """Make sure a radio (by its widget key) shows the wanted option. Nothing happens when it is already
        selected; otherwise the cursor glides to it, presses it, and the rerun is cut from the video."""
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
        self.page.evaluate("([x, y]) => { const c = document.getElementById('tut-cur'); c.style.left = x + 'px'; "
                           "c.style.top = y + 'px'; }", [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2])
        self.page.wait_for_timeout(GLIDE_MS)
        self.press()
        self.hold(PRESS_MS)
        self.clicked = time.monotonic() - self.t0
        target.click()
        self.load(top=False)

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
                return p.locator(f"a[href$='/{slug}']").first    # not heading anchors (#...slug)
            return p.locator(f"a[href='{URL}/']").first

        link = find()
        if not (link.count() and link.is_visible()):
            p.get_by_text(group, exact=True).first.click()
            link = find()
            link.wait_for(state="visible", timeout=10000)
        box = link.bounding_box()
        p.evaluate("([x, y]) => { const c = document.getElementById('tut-cur'); c.style.left = x + 'px'; "
                   "c.style.top = y + 'px'; }", [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2])
        p.wait_for_timeout(GLIDE_MS)
        self.press()
        p.wait_for_timeout(PRESS_MS)
        self.clicked = time.monotonic() - self.t0
        link.click()


def record(browser, video_dir, clips):
    rt.OVERLAY_JS = LANDING_OVERLAY_JS    # the Director redraws the overlay after each load; use the big captions
    ctx = browser.new_context(viewport=VIEW, record_video_dir=video_dir, record_video_size=VIEW)
    ctx.add_init_script(INIT_CARD)
    ctx.add_init_script(FREEZE_HOME_VIDEO)    # Home's demo video stays paused, its still shows (recorder only)
    t0 = time.monotonic()
    page = ctx.new_page()
    d = LandingDirector(page, clips, t0)
    page.goto(URL)
    page.wait_for_selector("#tut-card", timeout=30000)
    page.wait_for_timeout(400)         # the card has painted; the blank page before it is trimmed off
    skip = time.monotonic() - t0       # the finished video starts here, on the title card
    page.wait_for_selector(".st-key-home_upload button", timeout=90000)
    page.wait_for_selector(".st-key-home_playground", timeout=90000)     # the quiet Playground link is drawn
    page.evaluate(rt.OVERLAY_JS)
    ready = time.monotonic() - t0
    if ready < skip + CARD_HOLD:       # the app was quick: keep showing the card for the full hold
        page.wait_for_timeout(int((skip + CARD_HOLD - ready) * 1000))
    else:                              # the app was slow: cut the card's dead waiting out after the hold
        d.cuts.append((skip + CARD_HOLD, ready))
    page.evaluate(DROP_CARD)
    page.wait_for_timeout(250)

    # 1. Home: welcome, then the two paths, the "What files work" list and "Best way to use it" (the page's own
    #    demo video is frozen on the still). Each spotlight lands while its voice line plays.
    d.line("welcome")
    d.wait_out()

    page.wait_for_selector(".st-key-home_paths", timeout=60000)
    d.line("paths")
    d.spot(".st-key-home_paths", settle=100)
    d.point(".st-key-home_upload button")          # path one: a bank file
    d.point(".st-key-home_playground a")           # path two: the Playground
    d.wait_out()

    d.line("files")
    d.spot(".st-key-home_path_file", settle=100)
    d.wait_out()

    d.line("best")
    d.spot(".st-key-home_best", settle=100)
    d.wait_out()

    # 1b. Upload: a fictional sample PDF is chosen while the page loads (that stretch is cut), then the voice line
    #     plays over the note and the Download as CSV button. The button is spotlighted, never clicked.
    d.go("Upload", "Start", slug="upload")
    d.load(".st-key-csv_file")
    d.clicked = time.monotonic() - t0
    page.locator('.st-key-csv_file input[type="file"]').set_input_files(SAMPLE_PDF)
    d.load(".st-key-pdf_csv_download", top=False)
    d.line("pdf")
    d.spot('[data-testid="stAlert"]', settle=100)
    d.point(".st-key-pdf_csv_download button")
    d.spot(".st-key-pdf_csv_download", settle=100)
    d.wait_out()

    # 2. the Playground: one short action (the first visit fetches prices, cut out)
    d.go("Playground", "Explore", slug="playground")
    d.load(".st-key-play_kpis")
    d.line("playground")
    d.spot(".st-key-play_controls", settle=100)
    d.point(".st-key-play_monthly input")
    d.wait_out()
    d.press()
    d.hold(PRESS_MS)
    d.clicked = time.monotonic() - t0
    box = page.locator(".st-key-play_monthly input")
    box.fill("300")
    box.press("Enter")
    d.unspot()
    d.load(".st-key-play_kpis",
           until="() => document.querySelector('.st-key-play_monthly input').value === '300'", top=False)

    # 3. Need help: open the popover, tap the first starter question. No key is set in the recording, so the
    #    starter shows the app's own keyword answer (this script calls no outside service for it).
    d.line("help_open")
    d.point(".st-key-need_help button")
    d.wait_out()
    d.click_button(".st-key-need_help button")
    d.load(".st-key-need_help_ai_starter_0", top=False)
    d.line("help_ask")
    d.point(".st-key-need_help_ai_starter_0 button")
    d.wait_out()
    d.click_button(".st-key-need_help_ai_starter_0 button")
    d.load(top=False)
    d.line("help_steps")
    d.spot('[data-testid="stPopoverBody"] ol', settle=100)    # scrolls the popover body so the numbered steps sit in view
    d.wait_out()
    page.keyboard.press("Escape")                  # close the popover before leaving the page

    # 4. FAQ page: Start > FAQ, type a short word in the search (typing alone reruns nothing, so it plays
    #    under the voice; Enter is the one rerun, cut from the video)
    d.go("FAQ", "FAQ", slug="faq")
    d.load(".st-key-faq_search")
    d.line("faq")
    d.spot(".st-key-faq_search", settle=100)
    d.point(".st-key-faq_search input")
    page.locator(".st-key-faq_search input").click()
    page.keyboard.type("verified", delay=50)
    d.wait_out()
    d.press()
    d.hold(PRESS_MS)
    d.clicked = time.monotonic() - t0
    page.keyboard.press("Enter")
    d.load(".st-key-faq_search", until="() => document.querySelector('.st-key-faq_search input').value === 'verified'",
           top=False)
    d.hold(350)

    # 5. end card, about 3 s: the caption shows on the card (the overlay sits above it), then a short tail
    d.unspot()
    d.caption_off()
    d.card("Try it now", "Upload your CSV, or click Use the sample statement", END_CARD_MS)
    d.line("outro", pad=0)
    d.wait_out()
    d.hold(END_TAIL_MS)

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
        env = dict(os.environ)
        env.pop("ANTHROPIC_API_KEY", None)      # the video must not need a key: the Ask box stays hidden
        proc = subprocess.Popen([py, "-m", "streamlit", "run", "streamlit_app.py", "--server.headless", "true",
                                 "--server.address", "localhost",
                                 "--server.port", str(PORT), "--browser.gatherUsageStats", "false"],
                                cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_for_server(proc)
        clips = narration.render(os.path.join(tmp, "voice"), narration.LANDING_LINES)
        rt.OUT_W, rt.OUT_H = VIEW["width"], VIEW["height"]    # to_mp4 scales to these (1280x720, crf 30, AAC 64k)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            try:
                webm, cues, cuts, skip, total = record(browser, tmp, clips)
            finally:
                browser.close()
        length = rt.to_mp4(webm, OUT, cues, cuts, skip, total, fade_in=0)    # open on the card, not from black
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
