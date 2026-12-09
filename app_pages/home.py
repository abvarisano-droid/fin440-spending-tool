import streamlit as st

from core import ingest, state
from core import playground as pg

# st.video cannot set playsinline (an iPhone would open it full screen) and cannot wait until it is half in
# view, so this small script sets playsinline and plays the muted clip once when 50% of it is on screen
# (never under reduced motion, where the CSS shows the still instead). It only touches the Home demo frame.
PLAYSINLINE_JS = """<script>
(function () {
  var still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  function fix() {
    var v = document.querySelector('.st-key-home_media video');
    if (!v) return;
    if (!v.getAttribute('poster')) {     // the still shows before the clip plays, with motion allowed too
      var img = v.closest('.st-key-home_media').querySelector('img');
      if (img && img.src) v.setAttribute('poster', img.src);
    }
    if (v.dataset.inline) return;
    v.dataset.inline = '1';
    v.setAttribute('playsinline', '');
    v.setAttribute('aria-label', 'How Spend Shadow works: a short video, under a minute, muted until you tap it');
    v.playsInline = true; v.muted = true; v.loop = false;
    if (still || !('IntersectionObserver' in window)) return;    // reduced motion: the still, no autoplay
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (!e.isIntersecting) return;
        io.disconnect();
        var p = v.play(); if (p && p.catch) p.catch(function () {});
      });
    }, {threshold: 0.5});
    io.observe(v);
  }
  fix();
  if (window.__ssInline) return;      // one observer per tab, however often Home is visited
  window.__ssInline = true;
  new MutationObserver(fix).observe(document.body, {childList: true, subtree: true});
})();
</script>"""

SAMPLE_LABEL = "Use the fictional sample"
# Beside the Upload button: short and true. Tickers do go to Yahoo Finance, so it never claims "nothing is sent".
TRUST_LINE = "Your file is held only for this session and never saved."
# The footer says the rest, in full.
PRIVACY_NOTE = "Only fund tickers and dates go to Yahoo Finance for prices. Fonts load from Google Fonts."
DISCLAIMER = ("A FIN 440 class project, for learning only. Not financial advice. Past returns don't promise "
              "future ones.")

# Each line is backed by the code: type=["csv", "pdf"] and maxUploadSize = 10 (upload.py, config.toml),
# ingest.read_upload (PDF: text-based, up to 50 pages, converted to CSV in the session; Excel is refused),
# ingest.detect_columns and the Upload column mapper, ingest.read_csv (utf-8-sig then latin-1, a header under
# a summary block or none), and the export shapes in tests/bank_shapes.py.
FILES_WORK = ["CSV or text-based PDF bank files, up to 10 MB each. CSV is the most reliable.",
              "It finds the date, description and amount columns (or separate debit and credit columns). "
              "You can fix them on Upload.",
              "CSV is UTF-8 or Latin-1 text. The header row can sit under a summary block, or be missing.",
              "Tested with Chase, Bank of America, Wells Fargo, Capital One, Amex and Discover exports.",
              "Excel files are not accepted: save them as CSV. PDFs can be up to 50 pages.",
              "Screenshots and scanned PDFs are not accepted."]
PLAY_SENTENCE = "Enter an amount in the Playground to see what it could have grown to in each fund."
PLAY_RESULT = "See what it would be worth today, with real closing prices."


def play_steps():
    """The Playground card's three steps, read from the Playground's own constants (never typed lists)."""
    periods = list(pg.PERIODS)
    starts = (", ".join(periods[:-1]) + " or " + periods[-1]) if len(periods) > 1 else "".join(periods)
    funds = ", ".join(f"{t} ({n})" for t, n in pg.FUNDS.items())
    return ["Put in an amount once and, if you like, a monthly amount.",
            f"Pick a start: {starts} ago.",
            f"Race up to {pg.MAX_FUNDS} funds. {funds}."]


BEST_STEPS = ["Export 3 to 6 months of your card or checking history. CSV is best; a text-based PDF also works.",
              "Upload it and confirm the columns.",
              "Review your categories on Spending.",
              "See what it could have grown to on Shadow and Roth.",
              "Check the numbers on Proof."]

PLAYGROUND_LINE = "If using typed amounts, check out the Playground."
# (heading, text, links before the Playground line, links after it). Each link is (page, label, icon).
STEPS = [("1. Load your file", "Load a bank file, or use the fictional sample statement. "
          "Double check and make edits on the Spending Breakdown page.",
          [("app_pages/upload.py", "Go to Upload", ":material/upload:")], None),
         ("2. See it grow", "Watch it in index funds with real prices, or in a Roth IRA.",
          [("app_pages/shadow.py", "Try the Shadow Portfolio", ":material/trending_up:"),
           ("app_pages/roth.py", "Try the Roth calculator", ":material/savings:")],
          [("app_pages/playground.py", "Try the Playground", ":material/show_chart:")]),
         ("3. Check the math", "Proof recomputes formulas a second way. See the status of live checks or "
          "download an Excel file to check yourself.",
          [("app_pages/proof.py", "See the Proof page", ":material/fact_check:")], None)]

# The door: the choice above the fold, the demo beside the three steps below it.
# On a phone the order is copy, Upload, the sample link, then the quiet Playground link.
with st.container(key="home_hero"):
    with st.container(key="home_copy"):
        st.title("Welcome to Spend Shadow")
        st.write("See what your spending could have grown into. Load your bank file, or try the Playground with "
                 "practice money, and check the math behind every number.")
        tx = state.get_transactions()
        # Two paths side by side (Streamlit stacks the columns on a phone): a file, or the Playground.
        paths = st.container(key="home_paths")
        file_col, play_col = paths.columns(2, gap="medium")
        with file_col, st.container(key="home_path_file"):
            st.subheader("I have a bank or card file")
            with st.container(horizontal=True, key="home_cta"):
                if st.button("Upload your bank file", type="primary", icon=":material/upload:", key="home_upload"):
                    st.switch_page("app_pages/upload.py")
            st.caption(f":material/lock: {TRUST_LINE}")
            st.markdown("**What files work**")
            st.markdown("\n".join(f"- {line}" for line in FILES_WORK))
            if tx is None and st.button(SAMPLE_LABEL, type="tertiary", icon=":material/science:", key="home_sample"):
                state.load_sample()
                st.switch_page("app_pages/spending.py")
        with play_col, st.container(key="home_path_play"):
            st.subheader("No file? Use the Playground")
            st.write(PLAY_SENTENCE)
            st.markdown("**How it works**")
            st.markdown("\n".join(f"{i}. {line}" for i, line in enumerate(play_steps(), 1)))
            st.caption(PLAY_RESULT)
            with st.container(key="home_playground"):
                st.page_link("app_pages/playground.py", label="Try the Playground", icon=":material/show_chart:")
        if tx is not None:
            with st.container(horizontal=True, key="home_next"):
                st.markdown("**Next**")
                st.caption(f"Loaded: {ingest.cell_preview(st.session_state.get(state.SOURCE_KEY, 'your file'))}")
                st.page_link("app_pages/spending.py", label="See spending breakdown", icon=":material/pie_chart:")
                st.page_link("app_pages/shadow.py", label="See the shadow portfolio", icon=":material/trending_up:")
    with st.container(key="home_best"):
        st.subheader("Best way to use it")
        st.markdown("\n".join(f"{i}. {line}" for i, line in enumerate(BEST_STEPS, 1)))

with st.container(key="home_below"):
    # The short how-to: a muted, captioned clip, else a still, else nothing. A caption becomes the img alt text
    # (CSS hides it).
    if state.DEMO_VIDEO.exists():
        with st.container(key="home_media_col"):    # one left grid child: the frame, then its caption under it
            with st.container(key="home_media"):
                st.video(str(state.DEMO_VIDEO), muted=True)    # no loop, no autoplay here: the script plays it at 50%
                if state.LANDING_POSTER.exists():    # the still, shown by CSS only under reduced motion
                    st.image(str(state.LANDING_POSTER), caption="Still from the demo")
            with st.container(key="home_media_note"):
                st.caption("Preview: an example, not your numbers")
    elif state.LANDING_POSTER.exists():
        with st.container(key="home_media"):
            st.image(str(state.LANDING_POSTER), caption="Still from the demo")
    with st.container(key="home_steps"):
        for i, (head, body, links, after) in enumerate(STEPS, 1):
            with st.container(key=f"home_step_{i}"):
                st.markdown(f"**{head}**")
                st.caption(body)
                for page, label, icon in links:
                    st.page_link(page, label=label, icon=icon)
                if after:
                    st.caption(PLAYGROUND_LINE)
                    for page, label, icon in after:
                        st.page_link(page, label=label, icon=icon)

with st.container(key="home_trust"):
    st.caption(f":material/lock: {PRIVACY_NOTE}")
with st.container(key="home_disclaimer"):
    st.caption(DISCLAIMER)
if state.DEMO_VIDEO.exists():
    st.html(PLAYSINLINE_JS, unsafe_allow_javascript=True)    # outside the 16:9 frame, so it takes no room in it
if state.LANDING_POSTER.exists():
    st.html(state.ALT_FROM_CAPTION_JS, unsafe_allow_javascript=True)
