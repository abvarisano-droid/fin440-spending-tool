# Test fixtures for the categoriser

Used only by tests and `tools/eval_categorize.py`. None of it is shown in the app.

| File | What it is |
|---|---|
| `categorize_invented.csv` | 160 invented descriptions with the label a careful person would pick. Nothing is copied from a real statement. |
| `categorize_dodatathings_sample.csv` | 495-row stratified sample (15 rows per source category from each of v1 and v2, seed 440). Columns `source,description,source_label`. The v2 `[debit]`/`[credit]` prefix is already stripped. |
| `dodatathings_label_map.csv` | Maps DoDataThings labels to our 14 categories, or `EXCLUDE`. |
| `dodatathings_prediction_collapse.csv` | Columns `our_prediction,scored_as`: Coffee scored as Dining, Gas as Transport. See "Prediction collapse". |
| `LICENSE-DoDataThings.txt` | MIT licence text for the DoDataThings data. |
| `external/` | Full downloads (gitignored, never committed). |

Sample derived from DoDataThings/us-bank-transaction-categories (v1, rev 52c743e) and -v2 (rev 3e8d052), https://huggingface.co/DoDataThings, MIT License. Synthetic data; brand names are trademarks of their owners and appear as facts only.

Numbers on these sets are not real-world accuracy. The data is synthetic or invented.

## Full-file SHA256

- v1 (`dodatathings_v1.csv`, 16,000 rows): `52e981969f2fecfb51d8f7f3cbacd74b0bdd6ecbb746241b52bf369de6bcd376`
- v2 (`dodatathings_v2.csv`, 68,000 rows): `0424aed6e76f74a5b3b1ff61ccec43bc321622e6806da353b910b3b2c8108f6e`

## Fetch and rebuild

```
python tools/fetch_dodatathings.py          # downloads both pinned files, checks the SHA256s
python tools/build_dodatathings_sample.py   # rewrites categorize_dodatathings_sample.csv
python tools/eval_categorize.py             # prints the reports
python tools/eval_categorize.py --file PATH --map PATH [--strip-prefix] [--collapse PATH]   # any other labelled file
```

## Label map and rationale

One map covers both versions. `EXCLUDE` rows are left out of the score.

| source_label | our_label | Why |
|---|---|---|
| Healthcare | Health | Same meaning. |
| Subscription | Subscriptions | Same meaning. |
| Transportation | Transport | Same meaning. Fuel purchases in this label have no home of their own on the source side, so some are scored as Transport although we would call them Gas. |
| Income | EXCLUDE | Credits never reach the categoriser; normalize drops them. |
| Insurance | Housing & Utilities | Our rules put insurance in Housing & Utilities. |
| Restaurants | Dining | Same meaning (coffee shops land here too, so Coffee has no source label). |
| Utilities | Housing & Utilities | Our Housing & Utilities rules cover electric, water, internet and phone. |
| Entertainment | Entertainment | Same meaning. |
| Fees | Other | We have no fee category, so Other is the correct output. Scored, not excluded. |
| Groceries | Groceries | Same meaning. |
| Transfer | Transfers & Payments | Same meaning. |
| Travel | Travel | Same meaning. |
| Shopping | Shopping | Same meaning. |
| Education | Education | Same meaning. |
| Housing | Housing & Utilities | Same meaning (v1 only). |
| Mortgage | Housing & Utilities | v2 split of Housing. |
| Rent | Housing & Utilities | v2 split of Housing. |
| Personal Care | Shopping | No personal-care category; our Shopping rules already hold beauty retailers (Ulta, Sephora), the closest fit. |

## Prediction collapse

DoDataThings is coarser than our 14 categories: it has no Coffee or Gas label. Coffee shops sit under Restaurants (our Dining) and fuel under Transportation (our Transport). Without a fix, a correct Coffee or Gas prediction counts as an error and those two categories show precision 0.000 with zero support. So `evaluate(descriptions, labels, collapse)` maps each prediction through `dodatathings_prediction_collapse.csv` before scoring (Coffee to Dining, Gas to Transport). Coffee and Gas then drop out of that report's table. The CLI applies the collapse to every DoDataThings report and prints a line under each header saying so. It is not applied to the invented set, which uses our full 14 labels. `--collapse PATH` applies a collapse file to a `--file` run.

So a Coffee prediction counts as correct against a Dining (Restaurants) label, and a Gas prediction as correct against Transport.

## Verified dataset facts

- v1: 16,000 rows, columns `description,category`, 16 categories, 1,000 each, includes Housing.
- v2: 68,000 rows, columns `description,category`, 17 categories, 4,000 each (Housing split into Mortgage and Rent). Every description starts with `[debit]` (60,007 rows) or `[credit]` (7,993 rows).
