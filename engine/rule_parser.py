import re
from copy import deepcopy


class RuleCompilationError(Exception):
    """Raised when a rule cannot be compiled."""
    pass


def extract_number(pattern, text):
    """Extract an integer using a regex pattern."""

    match = re.search(pattern, text, re.IGNORECASE)

    if match:
        return int(match.group(1))

    return None


def parse_sim_swap(text):
    """
    Detect:
    SIM was swapped 60 minutes ago or less
    """

    patterns = [
        r"SIM.{0,40}?swapped\s+(\d+)\s+minutes?\s+ago\s+or\s+less",
        r"SIM.{0,40}?swapped\s+(\d+)\s+minutes?\s+ago\s+or\s+less",
    ]

    for pattern in patterns:
        value = extract_number(pattern, text)

        if value is not None:
            return {
                "fact": "f.mins_since_sim_swap",
                "op": "lte",
                "value": value
            }

    return None


def parse_new_counterparty(text):
    """
    Detect:
    payee they have never paid before
    """

    patterns = [
        r"never paid before",
        r"never paid this payee before",
        r"payee.{0,50}?never paid before"
    ]

    for pattern in patterns:
        if re.search(pattern, text, re.IGNORECASE):
            return {
                "fact": "counterparty.is_new",
                "op": "eq",
                "value": True
            }

    return None


def parse_amount(text):
    """
    Detect:
    amount is 50000 Taka or more
    amount is at least 50000 Taka
    """

    patterns = [
        r"amount.{0,40}?(?:is\s+)?(?:at least|of)\s+(\d+)",
        r"amount.{0,40}?(\d+)\s+Taka\s+or\s+more",
        r"amount.{0,40}?(\d+)\s+or\s+more"
    ]

    for pattern in patterns:
        value = extract_number(pattern, text)

        if value is not None:
            return {
                "fact": "event.amount",
                "op": "gte",
                "value": value
            }

    return None


def parse_outgoing_count(text):
    """
    Detect outgoing payments in a time window.
    """

    patterns = [
        r"at least\s+(\d+)\s+outgoing payments?.{0,150}?in the\s+(\d+)\s+minutes?",
        r"(\d+)\s+or more outgoing payments?.{0,150}?in the\s+(\d+)\s+minutes?",
        r"already made at least\s+(\d+)\s+outgoing payments?.{0,150}?in the\s+(\d+)\s+minutes?"
    ]

    for pattern in patterns:

        match = re.search(
            pattern,
            text,
            re.IGNORECASE
        )

        if match:
            count = int(match.group(1))
            window = int(match.group(2))

            return {
                "fact": f"f.out_count_{window}m",
                "op": "gte",
                "value": count
            }

    return None


def parse_failed_logins(text):
    """
    Detect:
    failed to log in 2 or more times
    in the 45 minutes before this event
    """

    patterns = [
        r"failed to log in\s+(\d+)\s+or more times?.{0,100}?(\d+)\s+minutes?",
        r"failed logins?\s+(\d+)\s+or more times?.{0,100}?(\d+)\s+minutes?"
    ]

    for pattern in patterns:

        match = re.search(
            pattern,
            text,
            re.IGNORECASE
        )

        if match:
            count = int(match.group(1))
            window = int(match.group(2))

            return {
                "fact": f"f.failed_logins_{window}m",
                "op": "gte",
                "value": count
            }

    return None


def parse_conditions(text):
    """
    Compile supported conditions.

    Supports:
    - SIM swap
    - New counterparty
    - Amount threshold
    - Outgoing payment count
    - Failed login count
    """

    conditions = []

    sim_condition = parse_sim_swap(text)
    new_condition = parse_new_counterparty(text)
    amount_condition = parse_amount(text)
    outgoing_condition = parse_outgoing_count(text)
    failed_condition = parse_failed_logins(text)

    if sim_condition:
        conditions.append(sim_condition)

    if new_condition:
        conditions.append(new_condition)

    if failed_condition:
        conditions.append(failed_condition)

    # Handle either amount OR outgoing payment count.
    if amount_condition and outgoing_condition:

        conditions.append({
            "any": [
                amount_condition,
                outgoing_condition
            ]
        })

    else:

        if amount_condition:
            conditions.append(amount_condition)

        if outgoing_condition:
            conditions.append(outgoing_condition)

    if not conditions:
        raise RuleCompilationError(
            "No supported conditions found."
        )

    if len(conditions) == 1:
        return conditions[0]

    return {
        "all": conditions
    }


def parse_outcome(text):
    """Extract decision, reason and freeze."""

    text_lower = text.lower()

    # Decision
    if re.search(r"\bdecline\b", text_lower):
        decision = "DECLINE"

    elif re.search(r"\bhold\b", text_lower):
        decision = "HOLD"

    elif re.search(r"\bapprove\b", text_lower):
        decision = "APPROVE"

    else:
        raise RuleCompilationError(
            "Unknown decision."
        )

    # Reason
    reason_patterns = {
        "ACCOUNT_TAKEOVER": r"account takeover",
        "MULE_ACTIVITY": r"mule activity",
        "SOCIAL_ENGINEERING_SCAM": r"social engineering scam",
        "CARD_TESTING": r"card testing",
        "DORMANT_REACTIVATION": r"dormant reactivation",
    }

    reason = "NONE"

    for code, pattern in reason_patterns.items():

        if re.search(pattern, text_lower):
            reason = code
            break

    # Freeze
    freeze = bool(
        re.search(
            r"freeze the account",
            text_lower
        )
    )

    if freeze and decision != "DECLINE":
        raise RuleCompilationError(
            "Freeze is only valid for DECLINE rules."
        )

    return {
        "decision": decision,
        "reason": reason,
        "freeze": freeze
    }


def parse_stop(text):
    """Extract stop behaviour."""

    text_lower = text.lower()

    stop_true = [
        "don't check any further rules",
        "do not check any further rules",
        "don't check further rules"
    ]

    stop_false = [
        "keep checking the rest"
    ]

    for phrase in stop_true:
        if phrase in text_lower:
            return True

    for phrase in stop_false:
        if phrase in text_lower:
            return False

    raise RuleCompilationError(
        "Stop behaviour not found."
    )


def compile_rule(rule):
    """Compile one natural-language rule."""

    if not isinstance(rule.get("text"), str):
        raise RuleCompilationError(
            "Rule text is missing."
        )

    text = rule["text"]

    condition = parse_conditions(text)
    outcome = parse_outcome(text)
    stop = parse_stop(text)

    return {
        "id": rule["id"],
        "priority": rule["priority"],
        "enabled": rule["enabled"],
        "when": condition,
        "then": outcome,
        "stop": stop
    }


def compile_ruleset(ruleset):
    """
    Compile an entire ruleset.

    Returns a new ruleset with compiled rules.
    """

    compiled_ruleset = deepcopy(ruleset)

    compiled_rules = []

    try:

        for rule in ruleset.get("rules", []):

            compiled_rule = compile_rule(rule)

            compiled_rules.append(compiled_rule)

    except RuleCompilationError:
        raise

    except Exception as error:
        raise RuleCompilationError(
            f"Compilation failed: {error}"
        ) from error

    compiled_ruleset["rules"] = compiled_rules

    return compiled_ruleset