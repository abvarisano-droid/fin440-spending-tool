"""Keyword categorizer. First matching rule wins, so order matters
(e.g. 'UBER EATS' must hit Dining before 'UBER' hits Transport)."""

from __future__ import annotations

import re
import unicodedata

import pandas as pd

# A keyword is plain text matched as a substring of the padded, lower-cased description, or, when
# it starts with "re:", a regular expression (used where a bare substring misfires: short words
# need word boundaries, "subway" the restaurant is not "subway fare" the train).
RULES: list[tuple[str, tuple[str, ...]]] = [
    ("Transfers & Payments", ("payment thank you", "autopay", "transfer", "venmo", "zelle",
                              "credit card payment", "online payment", "epay", "crcardpmt",
                              "automatic payment", "trnsfr")),
    ("Dining", (r"re:\buber\s*\*?\s*eats", "doordash", "grubhub", "postmates", "restaurant",
                "grill", "pizza", "chipotle", "mcdonald", r"re:\btacos?\b", "taqueria", "chick-fil-a",
                "wendy", "burger", "sushi", "cafe", "diner", "kitchen", "panera", "wingstop",
                "raising cane", r"re:\bsubway\b(?!\s*(fare|token|station|mta|train|ticket))",
                "tst*", "bbq", r"re:\bpho\b", "curry", "kebab", "shawarma", "steak", "roadhouse",
                "applebee", "qdoba", "outback", "hortons", "cheesecake", r"re:\bcheckers\b",
                "panda express", "jack in the box", r"re:\bthai\b", r"re:\bwings\b(?!\s*(of\b|and\b|&))", r"re:\bwing\s*stop")),
    ("Coffee", ("starbucks", "dunkin", "coffee", "espresso", "dutch bros", "peet", "roasters",
                "boba")),
    ("Groceries", ("kroger", "walmart grocery", "whole foods", "trader joe", "aldi", "publix",
                   "safeway", "h-e-b", "wegmans", "costco", "sam's club", "grocery", "supermarket",
                   r"re:\bvons\b", "food lion", "giant eagle", "bj's", "sprouts", "meijer", "albertsons",
                   "winn-dixie", "stop & shop", "piggly wiggly", "shaw's", "ralph's", "teeter",
                   "market basket")),
    ("Gas", (r"re:\bshell\b", "exxon", "chevron", r"re:\bbp\b", "speedway", "marathon",
             "circle k", "wawa", "sunoco", "valero", "fuel", "gas station", "sheetz", r"re:\barco\b",
             "quiktrip", "citgo", "casey's", "phillips 66", r"re:\bmobil\b")),
    ("Transport", ("uber", "lyft", "transit", "parking", "metro transit", "metrorail",
                   "metro card", "metrocard", " metro ", "toll road", " tolls", " toll ", "e-zpass",
                   "ezpass", "fastrak", "sunpass", "amtrak", " bird ", "bird*", " lime ", "lime*",
                   "limebike", r"re:\bsubway\s*(fare|token|station|mta|train|ticket)",
                   r"re:\bmta\b", "wmata", "caltrain", r"re:\bbart\b", r"re:\bcta\b", "parkme",
                   "spothero", "parkwhiz", "autozone", "jiffy lube", "firestone", "goodyear",
                   "midas", "maaco", "safelite", "napa auto", r"re:\btires?\b")),
    ("Subscriptions", ("netflix", "spotify", "hulu", "disney+", "disney plus", "apple.com/bill",
                       "youtube premium", "hbo", "max.com", "paramount", "peacock", "chatgpt",
                       "openai", "adobe", "amazon prime", "patreon", "icloud", "subscription",
                       r"re:bark\s?box",
                       r"re:\bmicrosoft\s*\*?\s*(365|office|ultimate|gamepass|game pass|onedrive)", r"re:\bmsft\s*\*", r"re:\bnotion\b", "crunchyroll", "dropbox",
                       "audible", "headspace", "strava", "peloton", "duolingo", "evernote",
                       "lastpass", "github", "cloudflare", "azure", "nordvpn", "expressvpn",
                       "1password", "figma", r"re:\bcanva\b", "substack", r"re:\btubi\b", "midjourney")),
    ("Entertainment", ("ticketmaster", "stubhub", "cinema", r"re:\bamc\b", "regal",
                       r"re:\bsteam(?!\s*clean)", "playstation", "xbox", "nintendo", "concert",
                       "bowling", r"re:\bbar\b", "brewery", "tavern", "waterpark", "games",
                       "theme park", r"re:\bzoo\b", "fandango", "roblox", "imax", "blizzard",
                       "museum", "escape room", "livenation", r"re:\bgolf\b(?!\s*(galaxy|smith|town|warehouse))", "aquarium", "dave & buster",
                       "buster's", r"re:\baxs\b")),
    ("Travel", ("airline", "delta air", "united air", "american air", "southwest", "spirit air",
                "hotel", "marriott", "hilton", "airbnb", "expedia", "booking.com", "hertz", r"re:\bavis\b",
                "enterprise rent", r"re:\bturo\b", "car rental", "courtyard", "hyatt", "radisson",
                "hampton inn", "travelocity", "kayak", "priceline", "vrbo", "jetblue", "hotwire",
                "tripadvisor", "wyndham", "doubletree", "holiday inn", "best western",
                "comfort inn", "days inn", "red roof", "la quinta", "motel", "residence inn", "fairfield inn", "quality inn", "sleep inn", "budget rent")),
    ("Shopping", ("amazon", "amzn", "target", "walmart", "best buy", "nike", "apple store",
                  "etsy", "ebay", "shein", "zara", "h&m", "ulta", "sephora", "tj maxx", "marshalls",
                  r"re:barnes\s*(&|and)\s*noble",
                  "hardware", r"re:\bgifts?\b", r"re:\bshoppe\b")),
    ("Health", ("cvs", "walgreens", "doctor", "dental", "clinic", "gym", "planet fitness",
                "hospital", "dermatolog", "chiropract", "orthop", "pediatric", "cardiolog",
                "optometr", "psychiatr", "therap", "betterhelp", "talkspace", "rite aid",
                r"re:\bmedicine\b(?!\s*hat)")),
    ("Housing & Utilities", (" rent ", "rent payment", "electric", r"re:\bwater\b", "utility",
                             "comcast", "xfinity", "spectrum", "at&t", "verizon", "t-mobile",
                             "internet", "insurance", "mortgage", r"re:\bstorage\b",
                             "steam clean", "entergy", r"re:\b(duke|dominion|dte|consumers|constellation|nrg|ameren)\s+energy",
                             r"re:\benergy\s+(co|corp|company|services|bill|pmt|payment)\b", "utilities", r"re:\bins\b", "allstate",
                             "geico", r"re:\bprogressive\s*(ins|insurance|auto|casualty|direct)", "state farm", "usaa", "liberty mutual",
                             r"re:\btravelers\b", "eversource", r"re:\bconed\b", r"re:\bxcel\b", "national grid",
                             "pg&e", "cricket wireless", r"re:\boptimum\s*(cable|internet|tv|online|bill|wireless|mobile|altice)", "roto-rooter", "servpro")),
    ("Education", ("tuition", "bookstore", "chegg", "pearson", "mcgraw", "university", "college",
                   "coursera", "udemy", "skillshare", "khan academy", "codecademy", "datacamp",
                   "masterclass", r"re:\blearning(?!\s*express)", "o'reilly")),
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


# Checked before RULES, because a store word in RULES would otherwise claim the row first:
# a Walmart or Costco pharmacy is Health, Costco or Sam's Club gas is Gas (fuel at a grocer).
PRIORITY: list[tuple[str, tuple[str, ...]]] = [
    ("Housing & Utilities", ("metro pcs", "metropcs")),  # phone bill, not transit
    ("Health", ("pharmacy",)),
    ("Gas", (r"re:(costco|sam's club|kroger|walmart)\s*(gas|fuel)",)),
]

_SPACES = re.compile(r"\s+")


def _matcher(keyword: str):
    if keyword.startswith("re:"):
        return re.compile(keyword[3:]).search
    return lambda d: keyword in d


_PRIORITY_COMPILED = [(name, [_matcher(k) for k in keywords]) for name, keywords in PRIORITY]
_COMPILED = [(name, [_matcher(k) for k in keywords]) for name, keywords in RULES]


def categorize_one(description, bank_category=None) -> str:
    if not isinstance(description, str):  # None, NaN, numbers: no merchant text to match
        return "Other"
    d = " " + _SPACES.sub(" ", _fold(description)) + " "
    for name, matchers in _PRIORITY_COMPILED + _COMPILED:
        if any(m(d) for m in matchers):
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
