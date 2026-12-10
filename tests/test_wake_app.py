"""wake_app.wake: click the sleep page's wake button if present, then wait for the app.
Uses fake page objects and a fake clock: no browser, no network, no real waiting."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import wake_app  # noqa: E402


class FakeLocator:
    def __init__(self, present_fn, on_click=None):
        self._present = present_fn
        self._on_click = on_click
        self.clicks = 0

    def count(self):
        return 1 if self._present() else 0

    @property
    def first(self):
        return self

    def click(self, **_kw):
        self.clicks += 1
        if self._on_click:
            self._on_click()


class FakeFrame:
    def __init__(self, page, text_visible_fn):
        self._page = page
        self._visible = text_visible_fn

    def get_by_text(self, text, **_kw):
        assert text == wake_app.APP_TEXT
        return FakeLocator(self._visible)


class FakePage:
    """State: button_present (sleep page) and app_loaded (app iframe has the text)."""

    def __init__(self, button_present, loads_after_click=True, loads_without_button=True):
        self.button_present = button_present
        self.app_loaded = (not button_present) and loads_without_button
        self._loads_after_click = loads_after_click
        self.main_frame = FakeFrame(self, lambda: False)
        self.child = FakeFrame(self, lambda: self.app_loaded and not self.button_present)
        self.button = FakeLocator(lambda: self.button_present, self._clicked)

    def _clicked(self):
        self.button_present = False
        self.app_loaded = self._loads_after_click

    @property
    def frames(self):
        return [self.main_frame, self.child]

    def get_by_text(self, text, **_kw):
        assert text == wake_app.WAKE_TEXT
        return self.button


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = 0

    def time(self):
        return self.now

    def sleep(self, s):
        self.sleeps += 1
        self.now += s


def _run(page, timeout=180):
    clock = FakeClock()
    ok = wake_app.wake(page, timeout=timeout, poll=2, clock=clock.time, sleep=clock.sleep)
    return ok, clock


def test_button_present_is_clicked_then_app_loads():
    page = FakePage(button_present=True)
    ok, _ = _run(page)
    assert ok is True
    assert page.button.clicks == 1


def test_button_absent_means_no_click_and_success():
    page = FakePage(button_present=False)
    ok, _ = _run(page)
    assert ok is True
    assert page.button.clicks == 0


class FlakyPage(FakePage):
    """A page whose first `failures` get_by_text calls raise (reload in progress); None = always."""

    def __init__(self, failures, **kw):
        super().__init__(**kw)
        self._failures = failures
        self.calls = 0

    def get_by_text(self, text, **_kw):
        self.calls += 1
        if self._failures is None or self.calls <= self._failures:
            raise RuntimeError("Frame was detached")
        return super().get_by_text(text)


class StickyButtonPage(FakePage):
    """After the click the button stays visible for `sticky_polls` more count() calls."""

    def __init__(self, sticky_polls):
        super().__init__(button_present=True)
        self._sticky = sticky_polls
        self.button = FakeLocator(self._visible, self._clicked_sticky)
        self._clicked_once = False

    def _visible(self):
        if self._clicked_once:
            if self._sticky > 0:
                self._sticky -= 1
                return True
            self.button_present = False
            self.app_loaded = True
            return False
        return True

    def _clicked_sticky(self):
        self._clicked_once = True


def test_early_exceptions_are_tolerated_then_app_loads():
    page = FlakyPage(failures=3, button_present=False)
    ok, _ = _run(page)
    assert ok is True


def test_every_poll_raising_returns_false_at_timeout():
    page = FlakyPage(failures=None, button_present=False)
    ok, clock = _run(page, timeout=180)
    assert ok is False
    assert clock.now <= 180 + 2


def test_button_lingering_after_click_is_clicked_once_not_every_poll():
    page = StickyButtonPage(sticky_polls=4)
    ok, _ = _run(page)
    assert ok is True
    assert page.button.clicks == 1


def test_never_loads_fails_within_the_mocked_timeout():
    page = FakePage(button_present=True, loads_after_click=False)
    ok, clock = _run(page, timeout=180)
    assert ok is False
    assert clock.now <= 180 + 2
    assert clock.sleeps > 0
