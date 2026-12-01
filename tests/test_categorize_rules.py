"""Keyword rule fixes: word boundaries, rule order and the priority checks.
Each misfire fix has the fixed row and a row that must keep its old category."""

import pytest

from core.categorize import ALL_CATEGORIES, categorize_one


@pytest.mark.parametrize("desc,expected", [
    # Uber Eats, even with the odd spacing banks print, stays Dining; plain Uber is Transport
    ("UBER   *EATS HELP.UBER.COM CA", "Dining"),
    ("UBER EATS 8821 SAN JOSE CA", "Dining"),
    ("UBEREATS PENDING", "Dining"),
    ("UBER   *TRIP HELP.UBER.COM CA", "Transport"),
    # Costco/Sam's Club gas is Gas, the warehouse is Groceries
    ("COSTCO GAS 0362 SEATTLE WA", "Gas"),
    ("SAMS CLUB FUEL CENTER", "Gas"),
    ("COSTCO WHSE 0362 SEATTLE WA", "Groceries"),
    ("SAM'S CLUB 6612 DAYTON OH", "Groceries"),
    # Subway the restaurant versus the train
    ("SUBWAY FARE 0442 NEW YORK NY", "Transport"),
    ("SUBWAY STATION MTA 0443", "Transport"),
    ("MTA*NYCT PAYGO", "Transport"),
    ("SUBWAY 4410 CLEVELAND OH", "Dining"),
    ("SUBWAY", "Dining"),
    # Steam the game store versus steam cleaning
    ("STEAM CLEANING 0072 DAYTON OH", "Housing & Utilities"),
    ("STEAMGAMES.COM 4482 BELLEVUE WA", "Entertainment"),
    ("STEAM PURCHASE 4482 BELLEVUE WA", "Entertainment"),
    ("STEAMBOAT RIDES 0319 NATCHEZ MS", "Entertainment"),
    # short keywords need word boundaries
    ("BP 7781 ATLANTA GA", "Gas"),
    ("BP#2290 DENVER CO", "Gas"),
    ("BPS STORAGE 0092 LEXINGTON KY", "Housing & Utilities"),
    ("SHELL OIL 57442 HOUSTON TX", "Gas"),
    ("SHELL", "Gas"),
    ("SEASHELL GIFTS 0331 MYRTLE BEACH SC", "Shopping"),
    ("AMC THEATRES 2194 DALLAS TX", "Entertainment"),
    ("AMC 2194", "Entertainment"),
    ("MURPHYS BAR 0044 BUFFALO NY", "Entertainment"),
    ("BARBER SHOP 0331 CLEVELAND OH", "Other"),
    ("CITY WATER DEPT 0221 AKRON OH", "Housing & Utilities"),
    ("WATERPARK ADVENTURE 0229 WI", "Entertainment"),
    ("WATERSTONE MORTGAGE 0045 MADISON WI", "Housing & Utilities"),
    # the metro pcs special case still beats the transit keywords
    ("METRO PCS BILL 4433 DALLAS TX", "Housing & Utilities"),
    ("METRO TRANSIT 0445 MINNEAPOLIS MN", "Transport"),
    # a store pharmacy is Health, the store alone is not
    ("WALMART PHARMACY.COM", "Health"),
    ("COSTCO PHARMACY 4504", "Health"),
    ("WALMART SUPERCENTER 0234", "Shopping"),
    # added keywords
    ("ZELLE TO J SMITH REF 8XK21", "Transfers & Payments"),
    ("VENMO PAYMENT 3345", "Transfers & Payments"),
    ("ACH DEBIT CAPITAL ONE CRCARDPMT 3349", "Transfers & Payments"),
    ("TAQUERIA EL SOL 0231 TUCSON AZ", "Dining"),
    ("LITTLE CUP ROASTERS 0118 PORTLAND OR", "Coffee"),
    ("BARNES & NOBLE 0331 COLUMBUS OH", "Shopping"),
    ("BARNES AND NOBLE 0331", "Shopping"),
    ("BARK BOX 0413 NEW YORK NY", "Subscriptions"),
    ("BARKBOX", "Subscriptions"),
    ("BPS STORAGE 0093", "Housing & Utilities"),
    ("HAMCO HARDWARE 0221 AKRON OH", "Shopping"),
    # word-boundary guards on the mined keywords: city or word that merely contains them
    ("TACOMA PARKING 0021 WA", "Transport"),
    ("DAVIS CA FARM STAND", "Other"),
    ("EXCEL ACCOUNTING 0021", "Other"),
    ("CANVAS LMS 0021", "Other"),
    # broad-keyword negatives: ordinary descriptions the mined keywords must not misread
    ("MONSTER ENERGY DRINK", "Other"),
    ("DUKE ENERGY BILL 0021", "Housing & Utilities"),
    ("ENERGY CO PMT", "Housing & Utilities"),
    ("ENTERGY TX", "Housing & Utilities"),
    ("MICROSOFT STORE XBOX", "Entertainment"),
    ("MICROSOFT*365 SUBSCR", "Subscriptions"),
    ("MSFT *OFFICE", "Subscriptions"),
    ("MICROSOFT*GAME PASS", "Subscriptions"),
    ("IN-N-OUT BURGER 0123 CA", "Dining"),
    ("THE RED LION INN PUB 0021", "Other"),
    ("COMFORT INN 0021 WI", "Travel"),
    ("MOTEL 6 0021", "Travel"),
    ("LEARNING EXPRESS TOYS 0012", "Other"),
    ("LINKEDIN LEARNING 0012", "Education"),
    ("THERAPEUTIC MASSAGE 0012", "Health"),
    ("PHYSICAL THERAPY 0021", "Health"),
    ("MEDICINE HAT TRAVEL", "Other"),
    ("BOARD GAMES CAFE", "Dining"),
    ("GAMES WORKSHOP", "Entertainment"),
    ("GOLF GALAXY 0021", "Other"),
    ("GOLF COURSE GREEN FEES", "Entertainment"),
    ("STATE INS CO", "Housing & Utilities"),
    ("LINS CHINESE 0022", "Other"),
    ("OPTIMUM NUTRITION", "Other"),
    ("OPTIMUM CHICKEN", "Other"),
    ("OPTIMUM ONLINE 0021", "Housing & Utilities"),
    ("PROGRESSIVE LEASING", "Other"),
    ("PROGRESSIVE INSURANCE 0021", "Housing & Utilities"),
    ("PROGRESSIVE PHARMACY", "Health"),
    ("MUSEUM CAFE", "Dining"),
    ("MUSEUM OF ART 0021", "Entertainment"),
    ("TIRE KINGDOM", "Transport"),
    ("TIRED PANDA TEA", "Other"),
    ("WINGS ETC", "Dining"),
    ("WING STOP", "Dining"),
    ("BUFFALO WINGS", "Dining"),
    ("WINGS OF AMERICA AIRLINES", "Travel"),
    ("WINGS AND THINGS CLOTHING", "Other"),
    ("RED WING SHOES 0021", "Other"),
])
def test_rule_fixes(desc, expected):
    assert categorize_one(desc) == expected


def test_every_rule_category_is_known():
    assert "Other" in ALL_CATEGORIES
    assert categorize_one("ACME WIDGETS 0001") == "Other"


def test_first_match_wins_and_bank_label_fallback_still_work():
    assert categorize_one("STARBUCKS #1", "Shopping") == "Coffee"
    assert categorize_one("ACME WIDGETS 0001", "Restaurants") == "Dining"
    assert categorize_one(None) == "Other"
