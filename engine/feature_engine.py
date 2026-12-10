from datetime import datetime


OUTGOING_TYPES = {
    "TRANSFER",
    "MFS_CASHOUT",
    "CARD_TXN",
    "BILL_PAY",
}


def parse_ts(value):
    """Parse ISO timestamp safely."""
    if not value:
        return None

    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            return None
        return dt
    except (ValueError, TypeError):
        return None


def same_value(a, b):
    """Strict comparison: different JSON types are not equal."""
    if type(a) is not type(b):
        return False
    return a == b


def minutes_between(start, end):
    """Whole minutes, rounded down."""
    seconds = (end - start).total_seconds()
    return int(seconds // 60)


def calculate_features(event, history):
    """
    Calculate Night Watch historical features.

    event:
        Current event dictionary.

    history:
        Previously processed, valid, non-duplicate events
        from the same session, in seq order.

    Returns:
        Dictionary of calculated feature values.
        Missing features are represented by None.
    """

    features = {}

    current_ts = parse_ts(event.get("ts"))

    customer = event.get("customer") or {}
    customer_id = customer.get("id")
    account_id = event.get("account_id")

    # Only consider events earlier than the current event.
    earlier_events = []

    current_seq = event.get("seq")

    for old in history:
        old_seq = old.get("seq")

        if (
            isinstance(current_seq, int)
            and isinstance(old_seq, int)
            and old_seq >= current_seq
        ):
            continue

        old_ts = parse_ts(old.get("ts"))

        if current_ts is None or old_ts is None:
            continue

        if old_ts <= current_ts:
            earlier_events.append(old)

    # -------------------------------------------------
    # 1. f.mins_since_sim_swap
    # -------------------------------------------------

    if customer_id is None or current_ts is None:
        features["f.mins_since_sim_swap"] = None

    else:
        sim_swaps = []

        for old in earlier_events:
            old_customer = old.get("customer") or {}

            if (
                old.get("type") == "SIM_SWAP"
                and same_value(old_customer.get("id"), customer_id)
            ):
                old_ts = parse_ts(old.get("ts"))
                if old_ts is not None:
                    sim_swaps.append(old_ts)

        if sim_swaps:
            latest_swap = max(sim_swaps)
            features["f.mins_since_sim_swap"] = minutes_between(
                latest_swap, current_ts
            )
        else:
            features["f.mins_since_sim_swap"] = None

    # -------------------------------------------------
    # 2. f.failed_logins_45m
    # -------------------------------------------------

    if customer_id is None or current_ts is None:
        features["f.failed_logins_45m"] = None

    else:
        count = 0

        for old in earlier_events:
            old_customer = old.get("customer") or {}

            if old.get("type") != "LOGIN":
                continue

            if not same_value(old_customer.get("id"), customer_id):
                continue

            if old.get("success") is not False:
                continue

            old_ts = parse_ts(old.get("ts"))

            if old_ts is None:
                continue

            minutes = minutes_between(old_ts, current_ts)

            if 0 <= minutes <= 45:
                count += 1

        features["f.failed_logins_45m"] = count

    # -------------------------------------------------
    # 3. f.out_count_10m
    # -------------------------------------------------

    if account_id is None or current_ts is None:
        features["f.out_count_10m"] = None

    else:
        count = 0

        for old in earlier_events:
            if old.get("type") not in OUTGOING_TYPES:
                continue

            if not same_value(old.get("account_id"), account_id):
                continue

            old_ts = parse_ts(old.get("ts"))

            if old_ts is None:
                continue

            minutes = minutes_between(old_ts, current_ts)

            if 0 <= minutes <= 10:
                count += 1

        features["f.out_count_10m"] = count

    return features