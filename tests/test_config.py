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


def test_styles_css_phone_full_width_and_well_formed():
    css = STYLES.read_text(encoding="utf-8")
    assert css.count("{") == css.count("}")
    # Streamlit drops the whole stylesheet if a tag-like "<" appears in a comment.
    assert "<" not in css
    blocks = _media_blocks(css, PHONE_MEDIA)
    assert blocks, "no @media (max-width: 640px) block in styles.css"
    for key in FULL_WIDTH_KEYS:
        assert any(key in block for block in blocks), f"{key} not in a 640px block"
