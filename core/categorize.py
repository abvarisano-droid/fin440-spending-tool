"""Keyword categorizer. First matching rule wins, so order matters
(e.g. 'UBER EATS' must hit Dining before 'UBER' hits Transport)."""

from __future__ import annotations

import re
import unicodedata

import pandas as pd

RULES: list[tuple[str, tuple[str, ...]]] = [
    ("Transfers & Payments", ("payment thank you", "autopay", "transfer", "venmo cashout",
                              "credit card payment", "online payment", "epay", "zelle to self")),
    ("Dining", ("uber eats", "doordash", "grubhub", "postmates", "restaurant", "grill", "pizza",
                "chipotle", "mcdonald", "taco bell", "chick-fil-a", "wendy", "burger", "sushi",
                "cafe", "diner", "kitchen", "panera", " subway ", "wingstop", "raising cane")),
    ("Coffee", ("starbucks", "dunkin", "coffee", "espresso", "dutch bros", "peet")),
    ("Groceries", ("kroger", "walmart grocery", "whole foods", "trader joe", "aldi", "publix",
                   "safeway", "h-e-b", "wegmans", "costco", "sam's club", "grocery", "supermarket")),
    ("Gas", (" shell ", "exxon", "chevron", "bp ", "speedway", "marathon", "circle k", "wawa",
             "sunoco", "valero", "fuel", "gas station")),
    ("Transport", ("uber", "lyft", "transit", "parking", "metro transit", "metrorail",
                  "metro card", "metrocard", " metro ", "toll road", " tolls", " toll ", "e-zpass",
                  "ezpass", "fastrak", "sunpass", "amtrak", " bird ", "bird*", " lime ", "lime*",
                  "limebike")),
    ("Subscriptions", ("netflix", "spotify", "hulu", "disney+", "disney plus", "apple.com/bill",
                       "youtube premium", "hbo", "max.com", "paramount", "peacock", "chatgpt",
                       "openai", "adobe", "amazon prime", "patreon", "icloud", "subscription")),
    ("Entertainment", ("ticketmaster", "stubhub", "cinema", "amc ", "regal", "steam", "playstation",
                       "xbox", "nintendo", "concert", "bowling", "bar ", "brewery", "tavern")),
    ("Travel", ("airline", "delta air", "united air", "american air", "southwest", "spirit air",
                "hotel", "marriott", "hilton", "airbnb", "expedia", "booking.com")),
    ("Shopping", ("amazon", "amzn", "target", "walmart", "best buy", "nike", "apple store",
                  "etsy", "ebay", "shein", "zara", "h&m", "ulta", "sephora", "tj maxx", "marshalls")),
    ("Health", ("cvs", "walgreens", "pharmacy", "doctor", "dental", "clinic", "gym",
                "planet fitness", "hospital")),
    ("Housing & Utilities", (" rent ", "rent payment", "electric", " water ", "utility", "comcast", "xfinity",
                             "spectrum", "at&t", "verizon", "t-mobile", "internet", "insurance")),
    ("Education", ("tuition", "bookstore", "chegg", "pearson", "mcgraw", "university", "college")),
]

# Wants, not needs. The Roth page can redirect a share of these. Transport (rides, transit,
# parking, tolls) counts as a need, the same as Gas, because most of it is getting to work/class.
DISCRETIONARY = frozenset({"Dining", "Coffee", "Entertainment", "Shopping", "Subscriptions",
                           "Travel"})

# Not real spending, excluded from totals by default
NON_SPEND = frozenset({"Transfers & Payments"})

ALL_CATEGORIES = [name for name, _ in RULES] + ["Other"]


# The bank's own category label, used ONLY when our keyword rules say "Other".
# Keys are normalised labels (lowercase, "&" written as "and", single spaces).
BANK_CATEGORY_MAP: dict[str, str] = {
    "food and drink": "Dining",
    "restaurants": "Dining",
    "dining": "Dining",
    "fast food": "Dining",
    "coffee shops": "Coffee",
    "groceries": "Groceries",
    "supermarkets": "Groceries",
    "gas": "Gas",
    "gas and fuel": "Gas",
    "fuel": "Gas",
    # "automotive" left out: it mixes fuel, repairs, loans and parking, so it stays Other.
    "travel": "Travel",
    "airlines": "Travel",
    "hotels": "Travel",
    "lodging": "Travel",
    "shopping": "Shopping",
    "merchandise": "Shopping",
    "general merchandise": "Shopping",
    "clothing": "Shopping",
    "electronics": "Shopping",
    "personal care": "Shopping",  # matches where our rules put Ulta and Sephora
    "entertainment": "Entertainment",
    "movies": "Entertainment",
    "music": "Entertainment",  # concerts and venues; streaming music is "streaming" below
    "recreation": "Entertainment",
    "health and wellness": "Health",
    "health": "Health",
    "medical": "Health",
    "pharmacy": "Health",
    "bills and utilities": "Housing & Utilities",
    "utilities": "Housing & Utilities",
    "phone": "Housing & Utilities",
    "internet": "Housing & Utilities",
    "cable": "Housing & Utilities",
    "insurance": "Housing & Utilities",  # our rules put insurance here
    "rent": "Housing & Utilities",
    "mortgage": "Housing & Utilities",
    # "home" left out: could be furniture (Shopping), repairs or rent, so it stays Other.
    "education": "Education",
    "tuition": "Education",
    "books": "Education",  # our rules treat bookstores as Education
    "subscriptions": "Subscriptions",
    "streaming": "Subscriptions",
    "transportation": "Transport",
    "public transit": "Transport",
    "parking": "Transport",
    "rideshare": "Transport",
    "taxi": "Transport",
    "transfer": "Transfers & Payments",
    "credit card payment": "Transfers & Payments",
    # "fees and adjustments" and "gifts and donations" left out on purpose: stay Other.
}


def _norm_label(label) -> str:
    """Normalise a bank category label for BANK_CATEGORY_MAP lookup."""
    if not isinstance(label, str):
        return ""
    return re.sub(r"\s+", " ", label.lower().replace("&", " and ")).strip()


def _fold(text: str) -> str:
    """Lowercase and drop accents for matching only (an accented e matches 'cafe')."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()


def categorize_one(description, bank_category=None) -> str:
    if not isinstance(description, str):  # None, NaN, numbers: no merchant text to match
        return "Other"
    d = f" {_fold(description)} "
    if "metro pcs" in d or "metropcs" in d:  # phone bill, not transit
        return "Housing & Utilities"
    for name, keywords in RULES:
        if any(k in d for k in keywords):
            return name
    # Keyword rules found nothing: fall back to the bank's own label if we map it.
    return BANK_CATEGORY_MAP.get(_norm_label(bank_category), "Other")


def categorize(df: pd.DataFrame) -> pd.DataFrame:
    """Adds 'category' and 'discretionary' columns. Our keyword rules decide; the bank's own
    category (the 'bank_category' column) is only a fallback for rows our rules can't place
    (they would be "Other"), and never overrides a keyword match."""
    out = df.copy()
    if "bank_category" in out.columns:
        out["category"] = [categorize_one(d, b)
                           for d, b in zip(out["description"], out["bank_category"])]
    else:
        out["category"] = out["description"].map(categorize_one)
    out["discretionary"] = out["category"].isin(DISCRETIONARY)
    return out
