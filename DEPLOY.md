# Deploying Spend Shadow to Streamlit Community Cloud

## Before you deploy

- [ ] `python -m pytest -q` passes.
- [ ] `git ls-files '*.csv'` prints only `sample_data/sample_transactions.csv` and the four test fixtures: `tests/fixtures/categorize_dodatathings_sample.csv`, `tests/fixtures/categorize_invented.csv`, `tests/fixtures/dodatathings_label_map.csv` and `tests/fixtures/dodatathings_prediction_collapse.csv`.
- [ ] `git status` is clean and everything you want live is committed to the branch you will deploy.
- [ ] No keys, tokens or account numbers in any file (the app needs none).

## Steps

1. Create a GitHub repository and push this project to it. The repo can be private: Community
   Cloud deploys private repos once your GitHub account is connected to it.
2. Go to https://share.streamlit.io, sign in with GitHub and click "Create app".
3. Pick the repository, the branch (use `main`, or the branch you want live) and set the main
   file path to `streamlit_app.py`.
4. Open "Advanced settings" and choose Python 3.12. The pins in `requirements.txt` all have
   wheels for 3.12 on Linux.
5. Secrets may hold `ANTHROPIC_API_KEY = "..."` to turn on the help chat (the "Ask a question" box in
   the Need help panel). Leave Secrets empty to keep it off; the app needs no other secrets or keys.
6. Click "Deploy". The first build installs `requirements.txt` and takes a few minutes.
7. Open the app, click "Use the sample statement" on the Upload page, and check each page loads.

## What leaves the machine

Uploads live only in the session's memory on the server (`st.session_state`) and are never saved; the
app never writes them to disk or logs them. Outbound requests: a ticker symbol and a start date (your earliest purchase
date) to Yahoo Finance through yfinance, and the page fonts from Google Fonts in the viewer's
browser. No transaction rows, merchants or amounts are sent anywhere.

Two caveats, for honesty:
- If a page ever crashes, Streamlit prints the error traceback to the server log, which the app
  owner can read in Community Cloud. Upload errors are caught and shown only to that user, so
  this is unlikely, but "never in a log" is not a guarantee.
- Prices are cached on the server for an hour, keyed by ticker and start date, and yfinance keeps
  a small cache of ticker metadata on disk. Neither holds transaction data.

## Real data

Never commit real bank CSVs. `.gitignore` blocks every `*.csv` except the fictional sample and the four test fixtures listed above.
Upload real statements through the running app only; they are held in memory for that session.

## Updating

Pushing to the deployed branch redeploys automatically. To change a pin in `requirements.txt`,
check that the new version has a Linux wheel for your chosen Python version first.
