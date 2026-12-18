"""Spend Shadow: FIN 440. Run with `streamlit run streamlit_app.py`.

Visual design (theme, fonts, layout, custom CSS) lives in DESIGN.md, .streamlit/config.toml and
styles.css, owned by the designer. This file and the pages only hold structure and logic.
"""

import streamlit as st

# A hosted process can keep an old core module after a deploy while running new page files.
from core.freshness import reload_stale_modules

reload_stale_modules()

from core.state import load_styles  # noqa: E402

st.set_page_config(page_title="Spend Shadow", page_icon=":material/savings:", layout="wide", menu_items={"About": "Made by Ashton Capes-Varisano"})
load_styles()

# Eight pages would wrap the top bar, so they sit in three sections: one row, three menus.
page = st.navigation(
    {
        "Start": [
            st.Page("app_pages/home.py", title="Home", icon=":material/home:", default=True),
            st.Page("app_pages/guide.py", title="How to use", icon=":material/menu_book:"),
            st.Page("app_pages/upload.py", title="Upload", icon=":material/upload:"),
        ],
        "Your money": [
            st.Page("app_pages/spending.py", title="Spending breakdown", icon=":material/pie_chart:"),
            st.Page("app_pages/shadow.py", title="Shadow portfolio", icon=":material/trending_up:"),
            st.Page("app_pages/roth.py", title="Roth calculator", icon=":material/savings:"),
        ],
        "Explore": [
            st.Page("app_pages/playground.py", title="Playground", icon=":material/sports_esports:"),
            st.Page("app_pages/proof.py", title="Proof", icon=":material/verified:"),
        ],
        # A section keyed "" renders as a plain top-level menu item, last in the bar.
        "": [
            st.Page("app_pages/faq.py", title="FAQ", icon=":material/quiz:"),
        ],
    },
    position="top",
)
# One help button for every page, defined once here. Its content is in core/help.py.
from core.help import render_panel  # noqa: E402

with st.container(key="need_help_bar", horizontal=True, horizontal_alignment="right"):
    with st.popover("Need help?", icon=":material/help:", key="need_help"):
        render_panel()

page.run()
