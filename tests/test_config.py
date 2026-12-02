"""Checks on the design and server config files (.streamlit/config.toml, styles.css)."""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / ".streamlit" / "config.toml"
STYLES = ROOT / "styles.css"
PHONE_MEDIA = "@media (max-width: 640px)"
FULL_WIDTH_KEYS = [".st-key-proof_xlsx", ".st-key-sample_csv_download"]


def test_upload_size_cap_is_10_mb():
    with CONFIG.open("rb") as f:
        config = tomllib.load(f)
    assert config["server"]["maxUploadSize"] == 10


def _media_blocks(css, query):
    """Return the text inside each `query { ... }` block, found by brace matching."""
    blocks = []
    start = 0
    while True:
        idx = css.find(query, start)
        if idx == -1:
            return blocks
        open_brace = css.index("{", idx)
        depth = 0
        for pos in range(open_brace, len(css)):
            if css[pos] == "{":
                depth += 1
            elif css[pos] == "}":
                depth -= 1
                if depth == 0:
                    blocks.append(css[open_brace + 1 : pos])
                    start = pos + 1
                    break
        else:
            raise AssertionError("unclosed media block in styles.css")


def test_proof_hide_rule_has_selector_in_its_own_rule():
    # A browser without :has() drops a whole selector list, so the :has() selector gets its own rule.
    css = STYLES.read_text(encoding="utf-8")
    rules = {}
    for block in _media_blocks(css, PHONE_MEDIA):
        for piece in block.split("}"):
            if "{" in piece:
                selector, body = piece.split("{", 1)
                rules[" ".join(selector.split())] = " ".join(body.split())
    hide_rule = ".st-key-proof_table, .st-key-swipe_hint_proof"
    has_rule = '.st-key-proof_checks [data-testid="stElementContainer"]:has([data-testid="stDataFrame"])'
    assert rules.get(hide_rule) == "display: none !important;"
    assert rules.get(has_rule) == "display: none !important;"


def test_styles_css_phone_full_width_and_well_formed():
    css = STYLES.read_text(encoding="utf-8")
    assert css.count("{") == css.count("}")
    # Streamlit drops the whole stylesheet if a tag-like "<" appears in a comment.
    assert "<" not in css
    blocks = _media_blocks(css, PHONE_MEDIA)
    assert blocks, "no @media (max-width: 640px) block in styles.css"
    for key in FULL_WIDTH_KEYS:
        assert any(key in block for block in blocks), f"{key} not in a 640px block"


def test_header_reserves_room_for_the_wordmark():
    css = STYLES.read_text(encoding="utf-8")
    assert css.count("{") == css.count("}")
    assert "<" not in css
    # the wordmark lives in the header's ::after; the toolbar (nav row) reserves its width
    assert '[data-testid="stHeader"]::after' in css and 'content: "Spend Shadow"' in css
    assert '[data-testid="stToolbar"] {' in css
    toolbar = css[css.index('[data-testid="stToolbar"] {'):]
    toolbar = toolbar[: toolbar.index("}")]
    reserved = int(toolbar.split("padding-right:")[1].split("px")[0])
    assert reserved >= 170  # wordmark is about 150px wide plus its 26px inset
    phone = [b for b in _media_blocks(css, PHONE_MEDIA) if '[data-testid="stToolbar"]' in b]
    assert phone, "toolbar reserve is not set in a 640px block"


def test_narrow_phone_rule_for_loaded_tiles():
    css = STYLES.read_text(encoding="utf-8")
    blocks = _media_blocks(css, "@media (max-width: 360px)")
    assert blocks, "no @media (max-width: 360px) block in styles.css"
    assert any(".st-key-loaded_kpis" in b and "padding" in b and "font-size" in b for b in blocks)


def test_proof_checks_list_is_phone_only():
    css = STYLES.read_text(encoding="utf-8")
    phone = "".join(_media_blocks(css, PHONE_MEDIA))
    desktop = "".join(_media_blocks(css, "@media (min-width: 640.02px)"))
    assert ".st-key-proof_table" in phone  # table hidden on phones
    assert ".st-key-proof_list" in desktop  # list hidden on desktop


def test_proof_list_and_table_breakpoints_meet_without_gap():
    css = STYLES.read_text(encoding="utf-8")
    assert css.count("{") == css.count("}")
    assert "<" not in css
    # Find the media query that encloses the proof list rule, then check it hides the list.
    list_idx = css.index(".st-key-proof_list")
    header_idx = css.rfind("@media", 0, list_idx)
    query = css[header_idx : css.index("{", header_idx)].strip()
    assert query == "@media (min-width: 640.02px)"
    list_blocks = _media_blocks(css, query)
    assert any(".st-key-proof_list" in b and "display: none" in b for b in list_blocks)
    # The table and its swipe hint are hidden by the phone query, which meets it at 640px.
    table_blocks = _media_blocks(css, PHONE_MEDIA)
    assert any(".st-key-proof_table" in b and "display: none" in b for b in table_blocks)
