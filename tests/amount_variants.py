"""Invented amount cells in the odd shapes banks and spreadsheets write, grouped into columns so the
decimal style of each column is realistic (a dot-style column, a comma-style column, a mixed one).
Every merchant and amount is made up. Kept as Python text because .gitignore blocks .csv files on
purpose. tools/diff_ingest.py adds every upper-case string here to its corpus.

Each *_CELLS list is one amount column; the upper-case strings are the same cells as CSV text."""

import csv
import io


def _csv(cells):
    """CSV text with Date, Description, Amount: one purchase row per amount cell."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["Date", "Description", "Amount"])
    for i, cell in enumerate(cells):
        w.writerow([f"05/{i % 28 + 1:02d}/2026", f"INVENTED SHOP {i + 1}", cell])
    return out.getvalue()


# dot style: the plain cells give the column its dot evidence
DOT_CELLS = [
    "-12.50", "-3.00",
    "$(12.50)", "(12.50) USD", "US $12.50", "12.50 Cr.", "12.50 Dr.", "CAD$ 5", "USD$5",
    "RM 5", "zł 5", "5 zł", "Kč 5", "kr. 5", "5 Ft", "Rs 500", "Rs. 500",
    "1,23,456.78", "1,23,4.56",
    "100 USDCR", "100 EURCR", "100 SCR", "100 CR", "100CR",
    "12.50 FEE", "12.50 ABC", "XY 5",
    "1'234.56", "12.50*", "0x10", "12abc34",
]

# comma style: a European-looking column (comma before the cents, dots as thousands marks)
COMMA_CELLS = [
    "-12,50", "-3,00",
    "€12,50", "€ 1.234,56", "12,50 EUR", "Kč 5,00", "5,00 zł", "kr. 5,00", "5,00 Ft", "RM 5,00",
    "100,00CR", "100,00 USDCR", "12,50 FEE",
]

# a dot column with one comma-decimal cell in it: the whole column is mixed
MIXED_CELLS = ["-12.50", "-3.00", "€12,50", "-7.25"]

DOT_STYLE = _csv(DOT_CELLS)
COMMA_STYLE = _csv(COMMA_CELLS)
MIXED_STYLE = _csv(MIXED_CELLS)
