"""CSS guards: nothing reads through the phone header pill, and the Home hero is the two-column split door at 1000px and up."""
import re
from pathlib import Path

CSS = (Path(__file__).resolve().parent.parent / "styles.css").read_text(encoding="utf-8")


def _block(css, opener, start=0):
    """Body of the first `opener { ... }` at or after `start`, matched by braces."""
    i = css.index(opener, start)
    j = css.index("{", i)
    depth, k = 1, j + 1
    while depth:
        depth += {"{": 1, "}": -1}.get(css[k], 0)
        k += 1
    return css[j + 1:k - 1]


def test_phone_header_pill_is_fully_opaque_so_the_list_cannot_read_through_it():
    media = _block(CSS, "@media (max-width: 900px)")
    rule = _block(media, '[data-testid="stHeader"]')
    bg = re.search(r"background:\s*([^;]+);", rule).group(1).strip()
    assert bg in ("#ffffff", "#fff", "rgb(255, 255, 255)", "rgba(255, 255, 255, 1)"), bg


def _ring(rule):
    shadow = re.search(r"box-shadow:\s*([^;]+);", rule).group(1)
    m = re.search(r"0 0 0 (\d+)px var\(--ss-paper\)", shadow)
    assert m, shadow
    return int(m.group(1)), shadow


def test_tablet_pill_has_a_paper_ring_as_wide_as_its_offset_and_keeps_its_soft_shadow():
    rule = _block(_block(CSS, "@media (max-width: 900px)"), '[data-testid="stHeader"]')
    gap, shadow = _ring(rule)
    assert gap == 16  # the pill sits 12px from the top and 16px from each side above 640px
    assert "var(--ss-hi)" in shadow and "40px -18px" in shadow


def test_phone_pill_paper_ring_covers_the_8px_gap_around_it():
    section = CSS.index("13. Tablet and phone")
    rule = _block(_block(CSS, "@media (max-width: 640px)", section), '[data-testid="stHeader"] {')
    gap, shadow = _ring(rule)
    assert gap == 8
    assert "40px -18px" in shadow


def test_home_hero_is_the_two_column_split_door_from_1000px_and_up():
    media = _block(CSS, "@media (min-width: 1000px)")
    rule = _block(media, ".st-key-home_hero {")
    assert "display: grid" in rule
    assert "grid-template-columns: minmax(0, 1fr) minmax(0, 1fr)" in rule     # copy left, practice-money card right
