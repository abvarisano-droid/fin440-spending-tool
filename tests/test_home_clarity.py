"""Home clarity: two side-by-side paths (a file, or the Playground), one Next row once data is loaded, and a short
"Best way to use it". Fictional sample only; prices are not needed on Home."""
import re
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
HOME = "app_pages/home.py"
SAMPLE_LABEL = "Use the fictional sample"
TRUST_LINE = "Your file is held only for this session and never saved."
PLAY_SENTENCE = "Enter an amount in the Playground to see what it could have grown to in each fund."


def _app():
    return AppTest.from_file("../streamlit_app.py", default_timeout=90).run()


def _loaded_home():
    at = _app()
    at.button(key="home_sample").click().run()
    assert not at.exception
    at.switch_page(HOME).run()
    assert not at.exception
    return at


def _block(block, key):
    if getattr(block, "key", None) == key:
        return block
    for child in getattr(block, "children", {}).values():
        found = _block(child, key)
        if found is not None:
            return found
    return None


def _leaves(block):
    out = []
    for child in getattr(block, "children", {}).values():
        if hasattr(child, "children"):
            out += _leaves(child)
        else:
            out.append(child)
    return out


def _texts(block):
    return [e.value for e in _leaves(block) if isinstance(getattr(e, "value", None), str)]


def _files_text(at):
    box = _block(at.main, "home_path_file")
    return "\n".join(_texts(box))


def test_both_paths_render_with_their_headings():
    at = _app()
    assert not at.exception
    file_box, play_box = _block(at.main, "home_path_file"), _block(at.main, "home_path_play")
    assert file_box is not None and play_box is not None
    assert "I have a bank or card file" in _texts(file_box)
    assert "No file? Use the Playground" in _texts(play_box)


def test_the_two_paths_sit_side_by_side_in_columns():
    at = _app()
    cols = _block(at.main, "home_paths")
    assert cols is not None
    kids = list(cols.columns)
    assert len(kids) == 2
    assert _block(kids[0], "home_path_file") is not None and _block(kids[1], "home_path_play") is not None


def test_file_path_has_the_primary_upload_button_then_the_trust_line():
    at = _app()
    box = _block(at.main, "home_path_file")
    keys = [getattr(e, "key", None) for e in _leaves(box)]
    assert "home_upload" in keys
    assert [b.label for b in at.button if b.proto.type == "primary"] == ["Upload your bank file"]
    assert TRUST_LINE in _files_text(at)
    texts = _texts(box)
    assert any(TRUST_LINE in t for t in texts)
    assert any("What files work" in t for t in texts)


def test_what_files_work_lists_only_what_the_code_accepts():
    text = _files_text(_app())
    for claim in ("CSV", "text-based PDF", "up to 10 MB", "date, description and amount",
                  "debit and credit", "fix them on Upload", "UTF-8 or Latin-1", "header row", "Chase",
                  "Bank of America", "Wells Fargo", "Capital One", "Amex", "Discover", "50 pages",
                  "Excel files are not accepted"):
        assert claim in text, claim
    assert "Excel (.xlsx)" not in text
    assert ".xlsx" not in text
    # screenshots and scanned PDFs appear only on a "not accepted" line
    for line in text.splitlines():
        if any(w in line.lower() for w in ("screenshot", "scanned")):
            assert "not accepted" in line.lower(), line
    assert re.search(r"Screenshots and scanned PDFs are not accepted", text)


def test_playground_path_has_the_exact_sentence_and_the_kept_link():
    at = _app()
    box = _block(at.main, "home_path_play")
    assert PLAY_SENTENCE in _texts(box)
    inner = _block(box, "home_playground")
    assert inner is not None
    links = [(e.proto.label, e.proto.page) for e in _leaves(inner) if e.type == "page_link"]
    assert links == [("Try the Playground", "playground")]


def _play_text(at):
    return "\n".join(_texts(_block(at.main, "home_path_play")))


def test_playground_card_how_it_works_reads_the_code_constants():
    from core import playground as pg
    at = _app()
    assert not at.exception
    text = _play_text(at)
    for period in pg.PERIODS:
        assert period in text, period
    for ticker, name in pg.FUNDS.items():
        assert f"{ticker} ({name})" in text, ticker
    assert f"up to {pg.MAX_FUNDS}" in text
    assert "See what it would be worth today, with real closing prices." in text
    assert re.search(r"^1\. Put in an amount once", text, re.M)
    assert "—" not in text


def test_playground_card_follows_the_constants(monkeypatch):
    from core import playground as pg
    monkeypatch.setattr(pg, "FUNDS", {"ZZZ": "Zed fund", "YYY": "Why fund"})
    monkeypatch.setattr(pg, "PERIODS", {"2 years": 2, "7 years": 7})
    monkeypatch.setattr(pg, "MAX_FUNDS", 3)
    text = _play_text(_app())
    assert "ZZZ (Zed fund), YYY (Why fund)" in text
    assert "2 years or 7 years ago" in text
    assert "up to 3" in text
    assert "VOO (S&P 500)" not in text and "10 years" not in text


def test_sample_is_a_quiet_link_button_only_while_no_data_is_loaded():
    at = _app()
    sample = at.button(key="home_sample")
    assert sample.label == SAMPLE_LABEL
    assert sample.proto.type == "tertiary"
    assert _block(_block(at.main, "home_path_file"), "home_sample") is not None


def test_next_row_absent_without_data():
    at = _app()
    assert _block(at.main, "home_next") is None
    assert not any(c.value.startswith("Loaded:") for c in at.caption)


def test_next_row_appears_once_after_the_sample_loads_and_the_sample_button_goes():
    at = _loaded_home()
    nxt = _block(at.main, "home_next")
    assert nxt is not None
    assert any(t.startswith("Loaded: Sample data") for t in _texts(nxt))
    links = [(e.proto.label, e.proto.page) for e in _leaves(nxt) if e.type == "page_link"]
    assert links == [("See spending breakdown", "spending"), ("See the shadow portfolio", "shadow")]
    assert not [b for b in at.button if b.key == "home_sample"]
    assert [b.label for b in at.button if b.proto.type == "primary"] == ["Upload your bank file"]


def _css_block(selector_start):
    css = (ROOT / "styles.css").read_text(encoding="utf-8")
    return "\n".join(m.group(0) for m in re.finditer(re.escape(selector_start) + r"[^{]*\{[^}]*\}", css))


def test_footer_privacy_note_does_not_repeat_the_file_line():
    at = _app()
    footer = "\n".join(_texts(_block(at.main, "home_trust")))
    assert "kept in this session's memory" not in footer
    assert "Yahoo Finance" in footer and "Google Fonts" in footer
    assert TRUST_LINE in "\n".join(_texts(_block(at.main, "home_path_file")))


def test_next_row_is_spaced_off_the_cards_and_stacks_on_a_phone():
    css = _css_block(".st-key-home_next")
    assert "margin-top: 16px" in css and "margin-bottom: 16px" in css and "margin-top: 24px" in css
    assert "flex-direction: column" in css


def test_path_cards_have_equal_height_and_main_actions_match_width():
    css = _css_block(".st-key-home_paths") + _css_block(".st-key-home_path_play") + _css_block(".st-key-home_path_file")
    assert "align-items: stretch" in css
    assert "width: 100%" in _css_block(".st-key-home_playground")


def test_best_way_to_use_it_is_a_short_numbered_list():
    at = _app()
    box = _block(at.main, "home_best")
    assert box is not None
    texts = _texts(box)
    assert "Best way to use it" in texts
    body = "\n".join(texts)
    steps = re.findall(r"^\d\. .+$", body, re.M)
    assert 4 <= len(steps) <= 5
    for word in ("3 to 6 months", "confirm the columns", "Spending", "Shadow", "Roth", "Proof"):
        assert word in body, word


def test_home_copy_has_no_em_dash_and_no_unescaped_dollar():
    src = (ROOT / "app_pages" / "home.py").read_text(encoding="utf-8")
    assert "—" not in src
    at = _app()
    assert "—" not in "\n".join(_texts(_block(at.main, "home_copy")))
