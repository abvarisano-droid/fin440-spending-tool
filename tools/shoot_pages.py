"""Screenshots of the changed pages, from the fictional sample only.

Dev tool only (not part of the app). Starts its own Streamlit server (port 8546) from --app-dir as a child
process and always stops it again, even after an error. Run it alone, with no heavy job going. It loads the
fictional sample with the app's own sample button and never touches a bank file or the data folder.

    # the How to use screenshots: <app-dir>/assets/guide/step-1.png .. step-5.png at 1280x800
    uv run --with playwright python tools/shoot_pages.py --guide
    # full-page shots of How to use, Home, Spending and Home with the sample loaded (home-loaded) at 390 and 1280:
    # <page>-<width>.png in DIR
    uv run --with playwright python tools/shoot_pages.py --out DIR
    # a worktree: point --app-dir at it (default is this repo's root)
    uv run --with playwright python tools/shoot_pages.py --app-dir C:/path/to/worktree --guide --out DIR

Set SPEND_SHADOW_PYTHON to the project venv's python if it is not at <repo>/.venv, or at <main checkout>/.venv
when run from a worktree under .wt/. Playwright drives the installed Chrome.
"""
import argparse
import os
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import record_landing as rl  # noqa: E402  (project_python only; it starts no server on import)

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
PORT = 8546
URL = f"http://localhost:{PORT}"
GUIDE_VIEW = dict(width=1280, height=800)
WIDTHS = (390, 1280)
PAGES = {"how-to-use": "guide", "home": "", "spending": "spending"}
GUIDE_SHOTS = ["playground", "upload", "spending", "shadow", "proof"]
NAV_GROUP = {"guide": "Start", "upload": "Start", "spending": "Your money", "shadow": "Your money",
             "roth": "Your money", "playground": "Explore", "proof": "Explore"}
READY = {"spending": ".st-key-spend_kpis", "shadow": ".st-key-chart_shadow", "playground": ".st-key-play_kpis",
         "upload": ".st-key-page_head", "proof": ".st-key-page_head", "guide": ".st-key-guide_steps"}
MAX_HEIGHT = 7000     # a full-page shot is never taller than this many CSS pixels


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


def settle(page, selector=None):
    """Wait for a page to finish drawing: its marker, no stale elements, no spinner, then a short beat."""
    if selector:
        page.wait_for_selector(selector, timeout=90000)
    page.wait_for_function("() => !document.querySelector('[data-stale=\"true\"]') && "
                           "!document.querySelector('[data-testid=\"stSpinner\"]')", timeout=90000)
    page.wait_for_timeout(1500)


def load_sample(page):
    """Open Home and press the app's sample button; the app then opens Spending."""
    page.goto(URL)
    page.wait_for_selector(".st-key-home_sample button", timeout=90000)
    page.click(".st-key-home_sample button")
    settle(page, READY["spending"])


def go(page, slug):
    """Open a page from the top navigation, inside the same session (so the sample stays loaded)."""
    link = page.locator(f"a[href*='{slug}']").first
    if not (link.count() and link.is_visible()):
        page.get_by_text(NAV_GROUP[slug], exact=True).first.click()
        link = page.locator(f"a[href*='{slug}']").first
        link.wait_for(state="visible", timeout=10000)
    link.click()
    settle(page, READY[slug])


def go_home(page):
    """Open Home from the top navigation, inside the same session (so the sample stays loaded)."""
    def home_link(sidebar):      # the icon text sits inside the link, so match on its Home label, not the accessible name
        scope = "[data-testid='stSidebarNavLink']" if sidebar else "a:not([data-testid='stSidebarNavLink'])"
        return page.locator(scope).filter(has=page.get_by_text("Home", exact=True)).first

    menu = page.locator("[data-testid='stExpandSidebarButton']").first
    phone = bool(menu.count() and menu.is_visible())      # phone: the top nav is collapsed behind the Menu button
    link = home_link(phone)
    if phone:      # the slide-out nav sits in the page even while shut (off screen), so always open it
        menu.click()
        page.wait_for_timeout(600)
    elif not (link.count() and link.is_visible()):
        page.get_by_text(NAV_GROUP["guide"], exact=True).first.click()
    link.wait_for(state="visible", timeout=10000)
    link.click()
    settle(page, ".st-key-home_next, .st-key-home_loaded")  # home_loaded: the older Home, so before shots from main work too
    wait_for_demo_frame(page)
    if phone:
        close_sidebar(page)


def wait_for_demo_frame(page):
    """On Home, wait until the demo video has a decoded frame (or its poster image has loaded), so the shot
    never catches the empty frame. No-op when the page has no demo."""
    page.wait_for_function(
        "() => { const v = document.querySelector('.st-key-home_media video'); "
        "if (!v) { const i = document.querySelector('.st-key-home_media img'); return !i || i.complete; } "
        "return v.readyState >= 2; }", timeout=30000)
    page.wait_for_timeout(500)


def close_sidebar(page):
    """On a phone the slide-out nav stays open over the page after a link click; collapse it and wait until it is off screen."""
    sidebar = page.locator("[data-testid='stSidebar']").first
    if not sidebar.count():
        return
    def on_screen():
        box = sidebar.bounding_box()
        return bool(box) and box["x"] + box["width"] > 1
    if not on_screen():
        return
    close = page.locator("[data-testid='stSidebarCollapseButton'] button, [data-testid='stSidebarCollapseButton']").first
    close.click(timeout=10000)
    page.wait_for_function("() => { const s = document.querySelector('[data-testid=\"stSidebar\"]'); "
                           "if (!s) return true; const r = s.getBoundingClientRect(); return r.right <= 1; }", timeout=10000)
    page.wait_for_timeout(500)


def to_top(page):
    page.evaluate("() => { for (const el of [document.scrollingElement, document.querySelector("
                  "'[data-testid=\"stMain\"]'), document.querySelector('[data-testid=\"stAppViewContainer\"]')]) "
                  "if (el) el.scrollTop = 0; }")


def full_page_shot(page, width, path):
    """Streamlit scrolls inside its main block, so the window is made as tall as the page, then shot whole."""
    to_top(page)
    height = page.evaluate("() => { const m = document.querySelector('[data-testid=\"stMain\"]'); "
                           "return m ? m.scrollHeight : document.documentElement.scrollHeight; }")
    page.set_viewport_size({"width": width, "height": max(800, min(int(height) + 80, MAX_HEIGHT))})
    page.wait_for_timeout(800)
    page.screenshot(path=path, full_page=True)
    page.set_viewport_size({"width": width, "height": 800})


def shoot_guide(browser, app_dir):
    out = os.path.join(app_dir, "assets", "guide")
    os.makedirs(out, exist_ok=True)
    ctx = browser.new_context(viewport=GUIDE_VIEW)
    try:
        page = ctx.new_page()
        load_sample(page)
        for n, slug in enumerate(GUIDE_SHOTS, start=1):
            go(page, slug)      # always navigate: the previous step may have left us on another page
            to_top(page)
            page.screenshot(path=os.path.join(out, f"step-{n}.png"))
            print("saved", os.path.join(out, f"step-{n}.png"))
    finally:
        ctx.close()


def shoot_pages(browser, out):
    os.makedirs(out, exist_ok=True)
    for width in WIDTHS:
        ctx = browser.new_context(viewport=dict(width=width, height=800))
        try:
            page = ctx.new_page()
            for name, slug in PAGES.items():
                if name == "spending":
                    load_sample(page)
                else:
                    page.goto(f"{URL}/{slug}" if slug else URL)
                    settle(page, READY.get(slug, ".st-key-home_steps"))
                path = os.path.join(out, f"{name}-{width}.png")
                full_page_shot(page, width, path)
                print("saved", path)
                if name == "spending":
                    # the sample is loaded in this session: back to Home for the "Next" row and no sample button
                    go_home(page)
                    path = os.path.join(out, f"home-loaded-{width}.png")
                    full_page_shot(page, width, path)
                    print("saved", path)
        finally:
            ctx.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--app-dir", default=REPO, help="the app's folder (default: this repo's root)")
    ap.add_argument("--guide", action="store_true", help="write assets/guide/step-1.png .. step-5.png (1280x800)")
    ap.add_argument("--out", help="write full-page <page>-<width>.png shots of How to use, Home and Spending here")
    args = ap.parse_args()
    if not args.guide and not args.out:
        raise SystemExit("Nothing to do: pass --guide, --out DIR, or both.")
    app_dir = os.path.abspath(args.app_dir)
    if server_up():
        raise SystemExit(f"Something already answers on port {PORT}. Stop it first: this script runs its own server.")
    py = rl.project_python()
    proc = None
    try:
        proc = subprocess.Popen([py, "-m", "streamlit", "run", "streamlit_app.py", "--server.headless", "true",
                                 "--server.address", "localhost",
                                 "--server.port", str(PORT), "--browser.gatherUsageStats", "false"],
                                cwd=app_dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_for_server(proc)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            try:
                if args.guide:
                    shoot_guide(browser, app_dir)
                if args.out:
                    shoot_pages(browser, os.path.abspath(args.out))
            finally:
                browser.close()
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    main()
