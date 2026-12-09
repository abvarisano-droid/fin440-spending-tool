"""UI sweep regressions: number input steppers keep their width, chart data view has a way back."""
import re
from pathlib import Path

from streamlit.testing.v1 import AppTest

CSS = (Path(__file__).resolve().parent.parent / "styles.css").read_text(encoding="utf-8")


def _rule(selector_part):
    """Body of the first rule whose selector list contains selector_part."""
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", CSS):
        if selector_part in m.group(1):
            return m.group(2)
    raise AssertionError(f"no rule for {selector_part}")


def test_rows_with_number_inputs_wrap_and_keep_140px_columns():
    # Streamlit 1.64 drops the +/- buttons when an input is under 7.5rem (120px).
    row = _rule('[data-testid="stHorizontalBlock"]:has([data-testid="stNumberInput"])')
    assert re.search(r"flex-wrap:\s*wrap", row)
    col = _rule('[data-testid="stHorizontalBlock"]:has([data-testid="stNumberInput"]) > [data-testid="stColumn"]')
    assert int(re.search(r"min-width:\s*(\d+)px !important", col).group(1)) >= 140


def test_stepper_buttons_have_a_hover_and_pressed_fill():
    assert re.search(r'stNumberInputContainer"\] button:hover[^{]*\{[^}]*background:\s*(?!transparent)', CSS)
    assert re.search(r'stNumberInputContainer"\] button:active[^{]*\{[^}]*background:\s*(?!transparent)', CSS)


def test_chart_toolbar_is_hidden_so_the_chart_data_toggle_is_the_only_control():
    assert re.search(r'stVegaLiteChart"\]\)[^{]*\[data-testid="stElementToolbar"\][^{]*\{[^}]*display:\s*none', CSS)


def test_chart_view_toggle_is_not_wrapped_in_a_glass_card():
    # The toggle's key is chart_<x>_view, which the chart-card selector would otherwise match.
    bare = [m for m in re.finditer(r'\[class\*="st-key-chart_"\](?!:not\(\[class\*="_view"\]\))', CSS)]
    assert not bare, f"{len(bare)} chart-card selectors still match the _view toggle"


def test_chart_view_toggle_buttons_are_44px_tall_with_room_above():
    # Scoped to the <key>_view control only, so the Playground segmented control keeps its 36px.
    btn = _rule('[class*="chart_"][class*="_view"] button[data-variant="segmented_control"]')
    assert int(re.search(r"min-height:\s*(\d+)px", btn).group(1)) >= 44
    row = _rule('[class*="chart_"][class*="_view"]')  # first match is the row container rule
    assert int(re.search(r"margin-top:\s*(\d+)px", row).group(1)) >= 8


def test_chart_view_toggle_is_required_so_it_cannot_be_cleared_to_none():
    import inspect
    import streamlit as st
    from core import ui
    assert "required" in inspect.signature(st.segmented_control).parameters
    src = inspect.getsource(ui.chart)
    assert "required=True" in src
    assert "above" in (ui.chart.__doc__ or "") and "under it" not in (ui.chart.__doc__ or "")


def test_spending_cards_are_explicitly_top_aligned():
    src = (Path(__file__).resolve().parent.parent / "app_pages" / "spending.py").read_text(encoding="utf-8")
    assert re.search(r"st\.columns\(\[3, 2\],\s*vertical_alignment=\"top\"\)", src)
    assert not re.search(r"under every chart", CSS)
    assert re.search(r"above every chart", CSS)


# ---- chart "Chart | Data" toggle (core/ui.chart) ----
def _loaded():
    at = AppTest.from_file("../streamlit_app.py", default_timeout=90).run()
    at = at.switch_page("app_pages/upload.py").run()
    at.button(key="use_sample").click().run()
    assert not at.exception
    return at


def _views(at):
    return [w for w in at.segmented_control if (w.key or "").endswith("_view")]


def _toggle_roundtrip(at, page):
    at.switch_page(page).run()
    assert not at.exception, at.exception
    views = _views(at)
    assert views, f"{page} has no chart view control"
    first = views[0]
    assert first.value == "Chart"
    n_frames = len(at.dataframe)
    first.set_value("Data").run()
    assert not at.exception, at.exception
    assert len(at.dataframe) == n_frames + 1
    first = _views(at)[0]
    assert first.value == "Data"
    first.set_value("Chart").run()
    assert len(at.dataframe) == n_frames
    assert _views(at)[0].value == "Chart"


def test_spending_chart_switches_to_a_data_table_and_back():
    _toggle_roundtrip(_loaded(), "app_pages/spending.py")


def test_shadow_chart_switches_to_a_data_table_and_back():
    _toggle_roundtrip(_loaded(), "app_pages/shadow.py")


def test_chart_data_table_is_formatted_and_index_free():
    from core import ui
    import altair as alt
    import pandas as pd
    df = pd.DataFrame({"category": ["Food", "Fun"], "amount": [1234.5, 99.0], "share": [0.925, 0.075]})
    c = alt.Chart(df).mark_bar().encode(
        x=alt.X("amount:Q", title="Spent ($)"), y="category:N",
        tooltip=[alt.Tooltip("category:N", title="Category"), alt.Tooltip("amount:Q", title="Spent", format="$,.2f"),
                 alt.Tooltip("share:Q", title="Share", format=".1%")])
    table = ui.chart_data_table(c)
    assert list(table.columns) == ["Category", "Spent", "Share"]
    assert table["Spent"].tolist() == ["$1,234.50", "$99.00"]
    assert table["Share"].tolist() == ["92.5%", "7.5%"]
    assert table.index.tolist() == [0, 1]


def test_need_help_panel_fits_its_content_instead_of_a_fixed_tall_glass():
    for m in re.finditer(r'\[data-testid="stPopoverBody"\]:has\(\.st-key-need_help_faq_link\)\s*\{([^{}]*)\}', CSS):
        body = m.group(1)
        assert not re.search(r"(?<![-\w])height:\s*calc", body), body
