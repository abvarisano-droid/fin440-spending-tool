"""A copy-ready cancellation email for a subscription found in the user's data."""
import pandas as pd

REPLY_DAYS = 7


def _day(d: pd.Timestamp) -> str:
    return f"{d:%B} {d.day}, {d.year}"


def subscription_merchants(df: pd.DataFrame) -> list[str]:
    """Merchants in any category whose name mentions subscriptions, biggest spend first."""
    subs = df[df["category"].str.contains("subscription", case=False, na=False)]
    return list(subs.groupby("description")["amount"].sum().sort_values(ascending=False).index)


def last_charge(df: pd.DataFrame, merchant: str) -> tuple[float, pd.Timestamp]:
    rows = df[df["description"] == merchant].sort_values("date")
    return float(rows["amount"].iloc[-1]), rows["date"].iloc[-1]


def cancel_email(merchant: str, amount: float, charged: pd.Timestamp, today: pd.Timestamp | None = None) -> str:
    today = (today or pd.Timestamp.today()).normalize()
    deadline = today + pd.Timedelta(days=REPLY_DAYS)
    return (
        f"Subject: Cancel my {merchant} subscription, effective immediately\n\n"
        f"Hello {merchant} support,\n\n"
        f"I am writing to cancel my {merchant} subscription, effective immediately. My most recent "
        f"charge was ${amount:,.2f} on {_day(charged)}.\n\n"
        "I tried to cancel through your website and app and could not find a clear way to do it. "
        "A subscription that takes one click to start should not be hard to end.\n\n"
        "Please do the following:\n"
        "1. Cancel my subscription and stop all future charges.\n"
        "2. Send me written confirmation of the cancellation.\n"
        "3. Refund any charge made after the date of this email.\n\n"
        f"If I do not receive written confirmation by {_day(deadline)}, I will file a complaint "
        "with the Better Business Bureau, report the issue to the Federal Trade Commission and my "
        "state attorney general's consumer protection office, and dispute any further charges with "
        "my bank.\n\n"
        "Thank you for handling this promptly.\n\n"
        "[Your name]\n"
        "[Email address on the account]"
    )
