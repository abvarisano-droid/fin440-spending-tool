import streamlit as st

from core import state, ui

ui.page_header(
    "How to use Spend Shadow",
    lede="Five steps from a bank file to a number you can check. No file? Try the Playground with practice money.",
)

# (heading, text, [page links]). The screenshots are optional files in assets/guide/.
STEPS = [
    ("Pick a start", "Upload a CSV file, generate a sample statement, or plug in numbers in the Playground.",
     [("app_pages/playground.py", "Go to Playground", ":material/show_chart:")]),
    ("Load a bank file", "If uploading a bank file, upload a CSV from your bank or card, check the columns the "
     "app guessed, then press Load transactions. Or press Use the sample statement to try a fictional one.",
     [("app_pages/upload.py", "Go to Upload", ":material/upload:")]),
    ("Read the spending", "See totals, categories, months and top merchants. Fix a category, split a merchant "
     "or ignore a purchase, and every page follows.",
     [("app_pages/spending.py", "Go to Spending", ":material/pie_chart:")]),
    ("See what it could be", "The Shadow portfolio shows what your wants would be worth in a fund. The Roth page "
     "shows what part of them could grow to by retirement. If using typed amounts, check out the Playground.",
     [("app_pages/shadow.py", "Go to Shadow", ":material/trending_up:"),
      ("app_pages/roth.py", "Go to Roth calculator", ":material/savings:"),
      ("app_pages/playground.py", "Go to Playground", ":material/show_chart:")]),
    ("Check the math", "Proof recomputes the key numbers a second way and lets you download an Excel workbook "
     "with real formulas.",
     [("app_pages/proof.py", "Go to Proof", ":material/verified:")]),
]

with ui.section("guide_steps"):
    for n, (head, body, links) in enumerate(STEPS, start=1):
        with st.container(key=f"guide_step_{n}"):
            st.subheader(head)    # the CSS badge draws the step number
            st.write(body)
            shot = state.GUIDE_DIR / f"step-{n}.png"
            if shot.exists():
                st.image(str(shot), caption=f"Screenshot: {head}")    # the img alt text; CSS hides the caption
            for page, label, icon in links:
                st.page_link(page, label=label, icon=icon)

if any((state.GUIDE_DIR / f"step-{n}.png").exists() for n in range(1, len(STEPS) + 1)):
    st.html(state.ALT_FROM_CAPTION_JS, unsafe_allow_javascript=True)

with ui.section("guide_files", "Which bank files work"):
    st.markdown(
        "- **Any CSV from a bank or card site**, one row per transaction. The app finds the date, "
        "description and amount columns (or separate debit and credit columns) and lets you fix them.\n"
        "- **Both number styles**: `1,234.56` and `1.234,56`. The style is decided once per column. "
        "A file that mixes styles stops with a message naming the rows.\n"
        "- **Day-first or month-first dates**, decided once per file. If a file is ambiguous you pick.\n"
        "- **Bank of America** exports with a summary block above the table: the real header row is found "
        "and a note says how many lines were skipped.\n"
        "- **Wells Fargo** files with no header row: the first row is kept as a purchase.\n"
        "- **Rows that can't be used are skipped, not guessed**, and a skipped report counts them by reason "
        "(refund or credit, zero amount, unreadable date, unreadable amount) with examples you can check."
    )
    st.caption("Only purchases count as spending. Refunds and deposits are left out, not subtracted. "
               "Uploads are capped at 10 MB.")

with ui.section("guide_faq", "Questions"):
    with st.expander("No bank file? Use an amount."):
        st.write("The Playground and the Roth calculator both work with typed amounts. Type what you'd put "
                 "in once and each month, and the amount follows you from page to page.")
    with st.expander("Is my data saved?"):
        st.write("Your file is kept in this session's memory on the server and is never saved. Only fund tickers "
                 "and dates go to Yahoo Finance for prices. Fonts load from Google Fonts.")
    with st.expander("Where do prices come from?"):
        st.write("Yahoo Finance, as dividend-adjusted closes (dividends count as reinvested). Prices refresh "
                 "hourly. Only a ticker and a start date are sent (your earliest purchase date, or a date counted back from today on the Playground and Roth); no amounts or merchants.")
    with st.expander("Why does the workbook say NOT RUN?"):
        st.write("The Excel workbook on Proof marks a check NOT RUN when the app had nothing to check, for "
                 "example when a file has no wants spending. It never shows PASS for a check that did not run.")

# st.video has no poster argument, so a small script copies the poster still (drawn below, hidden by CSS) onto the
# player and sets playsinline. It never plays the clip: on this page you press play.
GUIDE_POSTER_JS = """<script>
(function () {
  function fix() {
    var v = document.querySelector('.st-key-guide_video video');
    if (!v) return;
    if (!v.getAttribute('poster')) {
      var img = v.closest('.st-key-guide_video').querySelector('img');
      if (img && img.src) v.setAttribute('poster', img.src);
    }
    v.setAttribute('playsinline', '');
    v.playsInline = true;
  }
  fix();
  if (window.__ssGuidePoster) return;
  window.__ssGuidePoster = true;
  new MutationObserver(fix).observe(document.body, {childList: true, subtree: true});
})();
</script>"""

if state.TUTORIAL_VIDEO.exists():
    with ui.section("guide_video", "Watch it, in under a minute"):
        st.video(str(state.TUTORIAL_VIDEO), muted=True)    # no autoplay, no loop: press play
        if state.LANDING_POSTER.exists():    # the still for the player's poster; CSS keeps it out of sight
            st.image(str(state.LANDING_POSTER), caption="Still from the demo")
        st.caption(":material/volume_up: Under a minute on a fictional statement: Spending, the Shadow portfolio, a Roth funded from a percent of your wants, and the Playground with practice money. "
                   "It plays muted with captions; turn on the sound in the player to hear it.")

if state.TUTORIAL_VIDEO.exists() and state.LANDING_POSTER.exists():
    st.html(GUIDE_POSTER_JS, unsafe_allow_javascript=True)

with st.container(key="guide_links"):
    st.caption("Jump to a page")
    with st.container(horizontal=True):
        st.page_link("app_pages/home.py", label="Home", icon=":material/home:")
        st.page_link("app_pages/upload.py", label="Upload", icon=":material/upload:")
        st.page_link("app_pages/playground.py", label="Playground", icon=":material/sports_esports:")
        st.page_link("app_pages/roth.py", label="Roth calculator", icon=":material/savings:")
        st.page_link("app_pages/proof.py", label="Proof", icon=":material/verified:")
