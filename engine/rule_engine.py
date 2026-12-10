import unicodedata


def get_nested_value(data, path):
    """Get nested dictionary value using dotted path."""

    current = data

    for key in path.split("."):
        if not isinstance(current, dict):
            return None

        current = current.get(key)

        if current is None:
            return None

    return current


def get_fact_value(fact_name, facts, event):
    """
    Resolve a fact from:
    1. Built-in/history facts
    2. Current event fields
    """

    if fact_name.startswith("event."):
        path = fact_name[len("event."):]
        return get_nested_value(event, path)

    return facts.get(fact_name)


def same_json_type(a, b):
    """Strict JSON type comparison."""

    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool)

    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return True

    return type(a) == type(b)


def evaluate_operator(fact_value, operator, expected_value):
    """Evaluate one condition leaf."""

    # Missing or null values
    if operator == "is_missing":
        return fact_value is None

    if fact_value is None:
        return False

    # Equality
    if operator == "eq":
        return (
            same_json_type(fact_value, expected_value)
            and fact_value == expected_value
        )

    if operator == "neq":
        return (
            same_json_type(fact_value, expected_value)
            and fact_value != expected_value
        )

    # Numeric comparisons
    if operator in ("gt", "gte", "lt", "lte"):

        if (
            isinstance(fact_value, bool)
            or not isinstance(fact_value, int)
            or isinstance(expected_value, bool)
            or not isinstance(expected_value, int)
        ):
            return False

        if operator == "gt":
            return fact_value > expected_value

        if operator == "gte":
            return fact_value >= expected_value

        if operator == "lt":
            return fact_value < expected_value

        if operator == "lte":
            return fact_value <= expected_value

    # Membership
    if operator in ("in", "not_in"):

        if not isinstance(expected_value, list):
            return False

        found = any(
            same_json_type(fact_value, item) and fact_value == item
            for item in expected_value
        )

        if operator == "in":
            return found

        return not found

    # String matching
    if operator == "contains_any":

        if not isinstance(fact_value, str):
            return False

        if not isinstance(expected_value, list):
            return False

        if not all(isinstance(item, str) for item in expected_value):
            return False

        normalized_fact = unicodedata.normalize(
            "NFC", fact_value
        ).lower()

        for item in expected_value:

            normalized_item = unicodedata.normalize(
                "NFC", item
            ).lower()

            if normalized_item in normalized_fact:
                return True

        return False

    return False


def evaluate_condition(condition, facts, event):
    """Recursively evaluate compiled rule conditions."""

    if "all" in condition:
        return all(
            evaluate_condition(child, facts, event)
            for child in condition["all"]
        )

    if "any" in condition:
        return any(
            evaluate_condition(child, facts, event)
            for child in condition["any"]
        )

    if "not" in condition:
        return not evaluate_condition(
            condition["not"], facts, event
        )

    if "fact" in condition:

        fact_name = condition["fact"]
        operator = condition["op"]
        expected_value = condition.get("value")

        fact_value = get_fact_value(
            fact_name, facts, event
        )

        return evaluate_operator(
            fact_value,
            operator,
            expected_value
        )

    return False


def evaluate_rules(ruleset, facts, event):
    """
    Evaluate all enabled compiled rules.

    Expected compiled rule structure:

    {
        "id": "R-ATO-03",
        "priority": 20,
        "enabled": True,
        "when": {...},
        "then": {
            "decision": "HOLD",
            "reason": "ACCOUNT_TAKEOVER",
            "freeze": False
        },
        "stop": False
    }
    """

    rules = ruleset.get("rules", [])

    # Lower priority number runs first.
    # Rule ID breaks priority ties.
    enabled_rules = [
        rule for rule in rules
        if rule.get("enabled", True)
    ]

    enabled_rules.sort(
        key=lambda rule: (
            rule.get("priority", 0),
            rule.get("id", "")
        )
    )

    matched_rules = []
    reason_codes = []
    freeze = False

    decision = ruleset.get(
        "default", {}
    ).get("decision", "APPROVE")

    default_reason = ruleset.get(
        "default", {}
    ).get("reason", "NONE")

    for rule in enabled_rules:

        condition = rule.get("when", {})

        if not evaluate_condition(condition, facts, event):
            continue

        # Rule matched
        matched_rules.append(rule["id"])

        outcome = rule.get("then", {})

        decision = outcome.get(
            "decision", decision
        )

        reason = outcome.get("reason", "NONE")

        if reason != "NONE" and reason not in reason_codes:
            reason_codes.append(reason)

        if (
            decision == "DECLINE"
            and outcome.get("freeze", False)
        ):
            freeze = True

        # Stop only when a matching rule says stop.
        if rule.get("stop", False):
            break

    if not matched_rules:
        reason_codes = [default_reason]

    elif not reason_codes:
        reason_codes = ["NONE"]

    return {
        "decision": decision,
        "reason_codes": reason_codes,
        "matched_rules": matched_rules,
        "freeze": freeze
    }