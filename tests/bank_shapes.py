"""Invented bank export shapes, as CSV text. Every merchant, amount and date is made up; the card
field is a fake 0000. The layouts imitate the public export formats of common banks so the load
path (read_csv, detect_columns, guess_purchases_negative, normalize) is exercised on the amount
text each one writes (quotes, $ signs, negatives, thousands commas). Kept as Python text because
.gitignore blocks .csv files on purpose.

Each entry in SHAPES: name -> (csv text, expected spending total, expected loaded rows)."""

CHASE_CHECKING = """Details,Posting Date,Description,Amount,Type,Balance,Check or Slip #
DEBIT,05/03/2026,ACME GROCERY #12,-45.20,DEBIT_CARD,1954.80,
DEBIT,05/04/2026,PIXEL COFFEE,-4.75,DEBIT_CARD,1950.05,
CREDIT,05/05/2026,EXAMPLE CO PAYROLL,2500.00,ACH_CREDIT,4450.05,
DEBIT,05/06/2026,RIVERSIDE RENT,"-1,250.00",ACH_DEBIT,"3,200.05",
DEBIT,05/07/2026,BLUE LINE TRANSIT,-19.99,DEBIT_CARD,"3,180.06",
"""

CHASE_CARD = """Transaction Date,Post Date,Description,Category,Type,Amount,Memo
05/02/2026,05/03/2026,MAPLE BOOKSHOP,Shopping,Sale,-12.50,
05/04/2026,05/05/2026,NORTHWIND GAS,Gas,Sale,-33.10,
05/06/2026,05/06/2026,PAYMENT THANK YOU,,Payment,200.00,
05/07/2026,05/08/2026,MAPLE BOOKSHOP,Shopping,Return,8.00,
05/09/2026,05/10/2026,LAKESIDE FURNITURE,Home,Sale,"-1,024.37",
"""

AMEX = """Date,Description,Amount
05/02/2026,HARBOR DINER,22.40
05/03/2026,CITY PARKING,7.15
05/05/2026,SUMMIT ELECTRONICS,"1,100.00"
05/06/2026,ONLINE PAYMENT RECEIVED,-35.00
"""

DISCOVER = """Trans. Date,Post Date,Description,Amount,Category
05/01/2026,05/02/2026,CORNER PIZZA,$18.25,Restaurants
05/03/2026,05/04/2026,GREENLEAF MARKET,$64.90,Supermarkets
05/05/2026,05/06/2026,INTERNET PAYMENT - THANK YOU,-$100.00,Payments and Credits
05/07/2026,05/08/2026,OAK STREET CAFE,$5.05,Restaurants
"""

# summary lines above the header, with more fields in the body than in the first line
BOFA_CHECKING = """Description,,Summary Amt.
Beginning balance as of 05/01/2026,,"2,000.00"
Total credits,,"2,500.00"
Total debits,,"-1,100.00"
Ending balance as of 05/31/2026,,"3,400.00"

Date,Description,Amount,Running Bal.
05/03/2026,GREENLEAF MARKET,-60.00,"1,940.00"
05/04/2026,EXAMPLE CO PAYROLL,"2,500.00","4,440.00"
05/05/2026,LAKESIDE FURNITURE,"-1,040.00","3,400.00"
"""

# the same file with the summary block removed (what the table below the header looks like)
BOFA_CHECKING_TABLE_ONLY = """Date,Description,Amount,Running Bal.
05/03/2026,GREENLEAF MARKET,-60.00,"1,940.00"
05/04/2026,EXAMPLE CO PAYROLL,"2,500.00","4,440.00"
05/05/2026,LAKESIDE FURNITURE,"-1,040.00","3,400.00"
"""

BOFA_CREDIT = """Posted Date,Reference Number,Payee,Address,Amount
05/02/2026,00000000000000001,NORTHWIND GAS,"SPRINGFIELD, ST",-23.45
05/03/2026,00000000000000002,CORNER PIZZA,"SPRINGFIELD, ST",-8.90
05/05/2026,00000000000000003,PAYMENT - THANK YOU,,150.00
05/06/2026,00000000000000004,SUMMIT ELECTRONICS,"SPRINGFIELD, ST","-1,200.00"
"""

CAPITAL_ONE = """Transaction Date,Posted Date,Card No.,Description,Category,Debit,Credit
2026-05-01,2026-05-02,0000,HARBOR DINER,Dining,15.00,
2026-05-03,2026-05-04,0000,CITY PARKING,Travel,42.37,
2026-05-05,2026-05-06,0000,CAPITAL PAYMENT,Payment,,250.00
2026-05-07,2026-05-08,0000,SUMMIT ELECTRONICS,Shopping,"1,050.00",
"""

# no header row at all: date, amount, "*", blank, description
WELLS_FARGO = """\"05/03/2026\",\"-45.20\",\"*\",\"\",\"ACME GROCERY\"
\"05/04/2026\",\"-4.75\",\"*\",\"\",\"PIXEL COFFEE\"
\"05/05/2026\",\"2500.00\",\"*\",\"\",\"EXAMPLE CO PAYROLL\"
\"05/06/2026\",\"-1250.00\",\"*\",\"\",\"RIVERSIDE RENT\"
"""

# name -> (csv text, expected total spending, expected loaded rows) for the shapes that load
SHAPES = {
    "chase_checking": (CHASE_CHECKING, 1319.94, 4),
    "chase_card": (CHASE_CARD, 1069.97, 3),
    "amex": (AMEX, 1129.55, 3),
    "discover": (DISCOVER, 88.20, 3),
    "bofa_checking_table_only": (BOFA_CHECKING_TABLE_ONLY, 1100.00, 2),
    "bofa_credit": (BOFA_CREDIT, 1232.35, 3),
    "capital_one": (CAPITAL_ONE, 1107.37, 3),
}
