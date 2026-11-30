"""Cancellation email: right merchant, amount, dates and the BBB line."""
import pandas as pd

from core import cancel


def _df():
    return pd.DataFrame({
        "date": pd.to_datetime(["2026-09-03", "2026-10-03", "2026-10-05", "2026-10-09"]),
        "description": ["NETFLIX.COM", "NETFLIX.COM", "SPOTIFY USA", "STARBUCKS"],
        "amount": [15.49, 17.99, 11.99, 6.50],
        "category": ["Subscriptions", "Subscriptions", "Subscriptions", "Coffee"],
    })


def test_subscription_merchants_biggest_first_and_only_subscriptions():
    assert cancel.subscription_merchants(_df()) == ["NETFLIX.COM", "SPOTIFY USA"]


def test_last_charge_is_the_latest_row():
    assert cancel.last_charge(_df(), "NETFLIX.COM") == (17.99, pd.Timestamp("2026-10-03"))


def test_email_names_merchant_charge_deadline_and_bbb():
    text = cancel.cancel_email("NETFLIX.COM", 17.99, pd.Timestamp("2026-10-03"), pd.Timestamp("2026-11-30"))
    assert text.startswith("Subject: Cancel my NETFLIX.COM subscription")
    assert "$17.99 on October 3, 2026" in text
    assert "by December 7, 2026" in text
    assert "Better Business Bureau" in text and "[Your name]" in text
    assert chr(0x2014) not in text and chr(0x2013) not in text  # house style: no long dashes
