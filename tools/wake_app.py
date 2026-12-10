"""Wake the Streamlit Community Cloud app if it has gone to sleep.

Loads the app URL in headless Chromium, clicks the sleep page's wake button if it
is there, then waits until the app's own content shows up. Exit 0 if the app
loaded, 1 if it never did. No secrets, no data written.

Usage: python tools/wake_app.py [URL]
"""

import sys
import time

DEFAULT_URL = "https://fin440-spending-to-uaoynqbehwjlulmegnfrpf.streamlit.app/"
WAKE_TEXT = "Yes, get this app back up!"
APP_TEXT = "Spend Shadow"
TIMEOUT_S = 180
POLL_S = 2
RECLICK_S = 20


def _app_loaded(page):
    """The app runs in an iframe on streamlit.app, so look in the child frames only."""
    for frame in page.frames:
        if frame is page.main_frame:
            continue
        if frame.get_by_text(APP_TEXT).count() > 0:
            return True
    return False


def wake(page, timeout=TIMEOUT_S, poll=POLL_S, clock=time.monotonic, sleep=time.sleep):
    """Click the wake button when present; True once the app content appears, False on timeout."""
    start = clock()
    deadline = start + timeout
    last_click = None
    while True:
        # The click reloads the page, so Playwright calls can raise mid-poll: treat as "not yet".
        try:
            button = page.get_by_text(WAKE_TEXT)
            if button.count() > 0:
                now = clock()
                if last_click is None or now - last_click >= RECLICK_S:
                    button.first.click()
                    last_click = now
            elif _app_loaded(page):
                return True
        except Exception:
            pass
        if clock() >= deadline:
            return False
        sleep(poll)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    url = argv[0] if argv else DEFAULT_URL
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            ok = wake(page)
        finally:
            browser.close()
    print("App is awake." if ok else f"App did not load within {TIMEOUT_S} s.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
