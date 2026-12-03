"""Session-only storage. Uploaded data lives in st.session_state and is never written to disk."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_CSV = ROOT / "sample_data" / "sample_transactions.csv"
STYLES_CSS = ROOT / "styles.css"

TX_KEY = "transactions"  # normalized + categorized DataFrame
SOURCE_KEY = "source_name"
SAMPLE_FLAG = "is_builtin_sample"
WANTS_MAP_KEY = "custom_wants"  # {custom category: is a want}, see core/edits.py

# Landing media. Pages read these through the module (state.DEMO_VIDEO) so a test can point them
# at a temp file. Each is optional: a missing file just means nothing is drawn.
DEMO_VIDEO = ROOT / "assets" / "landing-howto.mp4"   # the short how-to on Home: muted, captions burned in, no loop
LANDING_POSTER = ROOT / "assets" / "landing-howto-poster.png"   # its still (reduced motion, or before it plays)
GUIDE_DIR = ROOT / "assets" / "guide"   # step-1.png .. step-5.png for the How to use page
TUTORIAL_VIDEO = DEMO_VIDEO   # v7: the same short video on How to use (the 2 minute tutorial is gone)

# st.image renders alt="0" (the image index) and the caption as a sibling the CSS hides, so this script
# copies each caption into its img alt, for the Home demo still and the How to use screenshots only.
# One observer per tab at a time (window.__ssAlt); it disconnects once every one of those images has
# its alt (or after 10 s) and the next visit to the page arms it again.
ALT_FROM_CAPTION_JS = """<script>
(function () {
  var SCOPE = '.st-key-home_media, [class*="st-key-guide_step_"]';
  function fix() {
    var boxes = document.querySelectorAll(SCOPE.split(',').map(function (s) {
      return s.trim() + ' [data-testid="stImage"]';
    }).join(', '));
    var pending = false;
    boxes.forEach(function (box) {
      var cap = box.querySelector('[data-testid="stImageCaption"]'), img = box.querySelector('img');
      var text = cap && cap.textContent.trim();
      if (!img || !text) { pending = true; return; }
      if (img.alt !== text) img.alt = text;
    });
    return boxes.length > 0 && !pending;
  }
  if (fix() || window.__ssAlt) return;
  var watcher = new MutationObserver(function () { if (fix()) stop(); });
  window.__ssAlt = watcher;
  function stop() {
    watcher.disconnect();
    if (window.__ssAlt === watcher) window.__ssAlt = null;
  }
  watcher.observe(document.body, {childList: true, subtree: true});
  setTimeout(stop, 10000);
})();
</script>"""


def get_transactions() -> pd.DataFrame | None:
    return st.session_state.get(TX_KEY)


def set_transactions(df: pd.DataFrame, source_name: str, is_sample: bool | None = None) -> None:
    """is_sample: True only for the built-in sample button; None keeps the current flag (edits)."""
    if st.session_state.get(SOURCE_KEY) != source_name or is_sample is not None:
        st.session_state.pop("invest_dollars", None)  # new data: refill the suggested monthly amount
        st.session_state.pop(WANTS_MAP_KEY, None)  # and forget the old file's custom categories
    st.session_state[TX_KEY] = df
    st.session_state[SOURCE_KEY] = source_name
    if is_sample is not None:
        st.session_state[SAMPLE_FLAG] = is_sample


def clear_transactions() -> None:
    # invest_mode / invest_dollars: the shared choice from core/invest.py, refilled for the new data
    for k in (TX_KEY, SOURCE_KEY, SAMPLE_FLAG, "invest_mode", "invest_dollars", "amount_set_mode",
              WANTS_MAP_KEY):
        st.session_state.pop(k, None)


def load_sample() -> None:
    """Load the fictional sample CSV, the same way the Upload page's "Use the sample statement" does."""
    from core import ingest
    from core.categorize import categorize

    sample = ingest.read_csv(SAMPLE_CSV)
    m = ingest.detect_columns(sample)
    set_transactions(
        categorize(ingest.normalize(sample, m, ingest.guess_purchases_negative(sample, m))),
        "Sample data (fictional)",
        is_sample=True,
    )


def spending_only(df: pd.DataFrame, include_transfers: bool = False) -> pd.DataFrame:
    from core.categorize import NON_SPEND

    if "ignored" in df.columns:  # rows the user marked "Ignore" are left out of every total
        df = df[~df["ignored"].astype(bool)]
    return df if include_transfers else df[~df["category"].isin(NON_SPEND)]


def wants_map() -> dict[str, bool]:
    return dict(st.session_state.get(WANTS_MAP_KEY, {}))


def set_wants_map(m: dict[str, bool]) -> None:
    st.session_state[WANTS_MAP_KEY] = dict(m)


def discretionary_monthly(spend: pd.DataFrame) -> float:
    """Average discretionary ("wants") spending per calendar month that has any spending."""
    if spend.empty:
        return 0.0
    months = max(spend["date"].dt.to_period("M").nunique(), 1)
    return float(spend.loc[spend["discretionary"], "amount"].sum() / months)


def suggested_monthly() -> float | None:
    """The monthly amount core.suggest proposes from the loaded file's wants, or None with no
    usable spending (no file, or nothing in it to count)."""
    from core.suggest import suggest_monthly

    tx = get_transactions()
    spend = spending_only(tx) if tx is not None and not tx.empty else None
    if spend is None or spend.empty:
        return None
    return suggest_monthly(discretionary_monthly(spend)).monthly


def manual_amount_links(skip: str | None = None) -> None:
    """For a visitor with no usable bank file: links to the pages where a typed amount works.
    skip: "roth" or "playground" leaves out the link to the page you are already on.
    Draw it at most once per page (the container key is fixed)."""
    with st.container(key="manual_entry"):
        st.caption("No bank file? Type an amount instead.")
        if skip != "playground":
            st.page_link("app_pages/playground.py", label="Try an amount in funds", icon=":material/show_chart:")
        if skip != "roth":
            st.page_link("app_pages/roth.py", label="Try an amount in a Roth IRA", icon=":material/savings:")


def require_transactions() -> pd.DataFrame:
    """Stop the page with a pointer to Upload if nothing is loaded yet."""
    df = get_transactions()
    if df is None or df.empty:
        st.info("No transactions loaded yet. Upload a CSV or press Use the sample statement on Upload.")
        st.page_link("app_pages/upload.py", label="Go to Upload", icon=":material/upload:")
        manual_amount_links()
        st.stop()
    return df


def load_styles() -> None:
    """Inject styles.css if the design files have landed. No-op until then."""
    if STYLES_CSS.exists():
        st.html(f"<style>{STYLES_CSS.read_text(encoding='utf-8')}</style>")
