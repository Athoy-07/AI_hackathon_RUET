from datetime import datetime
from zoneinfo import ZoneInfo


DHAKA = ZoneInfo("Asia/Dhaka")


MONEY_OUT = {
    "TRANSFER",
    "MFS_CASHOUT",
    "CARD_TXN",
    "BILL_PAY"
}


def get_nested_value(data, path):
    """
    Get nested event values using dotted paths.

    Example:
    customer.segment
    merchant.country
    """

    current = data

    for key in path.split("."):

        if not isinstance(current, dict):
            return None

        current = current.get(key)

        if current is None:
            return None

    return current


def parse_datetime(value):

    if not value:
        return None

    try:
        dt = datetime.fromisoformat(value)

        if dt.tzinfo is None:
            return None

        return dt.astimezone(DHAKA)

    except (ValueError, TypeError):
        return None


def get_builtin_facts(event, account_balance=None):

    facts = {}

    event_type = event.get("type")

    # Only money-out events have these facts
    if event_type not in MONEY_OUT:
        return facts

    # Account balance
    facts["account.balance"] = account_balance

    # Transaction hour
    event_time = parse_datetime(event.get("ts"))

    if event_time:
        facts["txn.hour"] = event_time.hour
    else:
        facts["txn.hour"] = None

    # Geo is home
    customer = event.get("customer") or {}

    if event.get("geo") is not None and customer.get("home_geo") is not None:

        facts["txn.geo_is_home"] = (
            event["geo"] == customer["home_geo"]
        )

    else:
        facts["txn.geo_is_home"] = None

    # Amount percentage of monthly average
    amount = event.get("amount")
    avg_monthly_out = customer.get("avg_monthly_out")

    if (
        isinstance(amount, int)
        and not isinstance(amount, bool)
        and isinstance(avg_monthly_out, int)
        and not isinstance(avg_monthly_out, bool)
    ):

        facts["txn.amount_pct_of_monthly_avg"] = (
            amount * 100 // max(1, avg_monthly_out)
        )

    else:
        facts["txn.amount_pct_of_monthly_avg"] = None

    # Counterparty facts: TRANSFER only
    if event_type == "TRANSFER":

        counterparty = event.get("counterparty") or {}

        first_seen = counterparty.get("first_seen")

        facts["counterparty.is_new"] = first_seen is None

    return facts


def get_event_fact(event, fact_name):

    if not fact_name.startswith("event."):
        return None

    path = fact_name[len("event."):]

    return get_nested_value(event, path)