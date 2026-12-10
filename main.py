from fastapi import FastAPI, HTTPException
from threading import RLock
from datetime import datetime

from engine.facts import get_builtin_facts
from engine.feature_engine import calculate_features
from engine.rule_parser import compile_ruleset
from engine.rule_engine import evaluate_rules


app = FastAPI(
    title="Night Watch API",
    description="Real-time Fraud Detection Engine",
    version="1.0.0"
)

sessions = {}
lock = RLock()

MONEY_IN = {"SALARY_CREDIT", "REMITTANCE_IN"}

MONEY_OUT = {
    "TRANSFER",
    "MFS_CASHOUT",
    "CARD_TXN",
    "BILL_PAY"
}


def ack_response():
    return {
        "decision": "ACK",
        "reason_codes": ["NONE"],
        "matched_rules": [],
        "actions": []
    }


def parse_ts(value):
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            return None
        return dt
    except (ValueError, TypeError):
        return None


def get_rule_fact_names(ruleset):
    """Collect facts referenced by enabled rules."""

    names = set()

    def walk(condition):
        if not isinstance(condition, dict):
            return

        if "fact" in condition:
            names.add(condition["fact"])

        for key in ("all", "any"):
            for child in condition.get(key, []):
                walk(child)

        if "not" in condition:
            walk(condition["not"])

    for rule in ruleset.get("rules", []):
        if rule.get("enabled", True):
            walk(rule.get("when", {}))

    return names


def build_facts(event, history, balance, ruleset):
    """Build only the facts required by enabled rules."""

    required = get_rule_fact_names(ruleset)

    builtin = get_builtin_facts(event, balance)
    features = calculate_features(event, history)

    all_facts = {}
    all_facts.update(builtin)
    all_facts.update(features)

    result = {}

    for name in required:
        if name.startswith("event."):
            continue

        result[name] = all_facts.get(name)

    return result


def explanation_text(result, facts):
    decision = result["decision"]
    matched = result.get("matched_rules", [])
    reasons = result.get("reason_codes", [])

    if matched:
        rule_text = ", ".join(matched)
        reason_text = ", ".join(reasons)
        fact_text = ", ".join(
            f"{key}={value}" for key, value in facts.items()
        )

        return (
            f"{decision} by {rule_text} "
            f"({reason_text}); facts: {fact_text}."
        )

    return f"{decision}: {', '.join(reasons)}"


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/decide")
def decide(event: dict):

    with lock:

        if not isinstance(event, dict):
            raise HTTPException(
                status_code=400,
                detail={"error": "MALFORMED_JSON"}
            )

        session_id = event.get("session_id")
        seq = event.get("seq")
        event_type = event.get("type")

        if (
            not isinstance(session_id, str)
            or not isinstance(seq, int)
            or isinstance(seq, bool)
            or not isinstance(event_type, str)
        ):
            raise HTTPException(
                status_code=400,
                detail={"error": "MISSING_FIELD"}
            )

        # ----------------------------------------
        # DUPLICATE CHECK
        # ----------------------------------------

        if session_id in sessions:

            existing_session = sessions[session_id]

            if seq in existing_session["responses"]:

                original_event = existing_session["payloads"].get(seq)

                # Same sequence but different payload
                if original_event != event:
                    raise HTTPException(
                        status_code=409,
                        detail={"error": "PAYLOAD_MISMATCH"}
                    )

                # Return cached error if previous processing failed
                cached = existing_session["responses"][seq]

                if isinstance(cached, dict) and "status" in cached:
                    raise HTTPException(
                        status_code=cached["status"],
                        detail=cached["body"]
                    )

                # Return previous response without processing again
                return cached

        # ----------------------------------------
        # SESSION START
        # ----------------------------------------

        if event_type == "SESSION_START":

            config = event.get("config")

            if not isinstance(config, dict):
                raise HTTPException(
                    status_code=400,
                    detail={"error": "MISSING_FIELD"}
                )

            accounts = {}

            for item in config.get("accounts", []):
                accounts[item["account_id"]] = {
                    "balance": item["balance"],
                    "frozen": False
                }

            session = {
                "accounts": accounts,
                "rules": None,
                "history": [],
                "responses": {},
                "payloads": {},
                "holds": {},
                "hold_counts": {},
                "hold_capacity": config.get(
                    "hold_capacity_per_hour", 0
                )
            }

            # Session must exist even if compilation fails.
            sessions[session_id] = session

            try:
                session["rules"] = compile_ruleset(
                    config.get("rules", {})
                )

            except Exception:
                session["responses"][seq] = {
                    "status": 422,
                    "body": {"error": "COMPILATION_FAILED"}
                }

                session["payloads"][seq] = event

                raise HTTPException(
                    status_code=422,
                    detail={"error": "COMPILATION_FAILED"}
                )

            # Save successful SESSION_START response
            response = ack_response()

            session["responses"][seq] = response
            session["payloads"][seq] = event

            return response

        # ----------------------------------------
        # SESSION CHECK
        # ----------------------------------------

        if session_id not in sessions:
            raise HTTPException(
                status_code=400,
                detail={"error": "UNKNOWN_SESSION"}
            )

        session = sessions[session_id]

        response = None

        # ----------------------------------------
        # RULES UPDATE
        # ----------------------------------------

        if event_type == "RULES_UPDATE":

            if "rules" not in event:
                raise HTTPException(
                    status_code=400,
                    detail={"error": "MISSING_FIELD"}
                )

            try:
                new_rules = compile_ruleset(event["rules"])
                session["rules"] = new_rules
                response = ack_response()

            except Exception:
                session["responses"][seq] = {
                    "status": 422,
                    "body": {"error": "COMPILATION_FAILED"}
                }

                session["payloads"][seq] = event
                session["history"].append(event)

                raise HTTPException(
                    status_code=422,
                    detail={"error": "COMPILATION_FAILED"}
                )

        # ----------------------------------------
        # ANALYST VERDICT - BASIC HOLD RESOLUTION
        # ----------------------------------------

        elif event_type == "ANALYST_VERDICT":

            ref_seq = event.get("ref_seq")
            verdict = event.get("verdict")

            held = session["holds"].get(ref_seq)

            if held and held["open"]:
                account = session["accounts"][held["account_id"]]

                if verdict == "FRAUD":
                    account["balance"] += held["amount"]

                elif verdict == "LEGIT":
                    if held.get("internal_receiver"):
                        receiver = session["accounts"].get(
                            held["internal_receiver"]
                        )

                        if receiver:
                            receiver["balance"] += held["amount"]

                held["open"] = False

            response = ack_response()

        # ----------------------------------------
        # NON-MONEY EVENTS
        # ----------------------------------------

        elif event_type not in MONEY_IN and event_type not in MONEY_OUT:

            response = ack_response()

        # ----------------------------------------
        # MONEY EVENTS
        # ----------------------------------------

        else:

            account_id = event.get("account_id")
            amount = event.get("amount")

            if account_id is None or amount is None:
                raise HTTPException(
                    status_code=400,
                    detail={"error": "MISSING_FIELD"}
                )

            if (
                not isinstance(amount, int)
                or isinstance(amount, bool)
                or amount <= 0
            ):
                raise HTTPException(
                    status_code=400,
                    detail={"error": "INVALID_FIELD"}
                )

            if account_id not in session["accounts"]:
                raise HTTPException(
                    status_code=400,
                    detail={"error": "UNKNOWN_ACCOUNT"}
                )

            account = session["accounts"][account_id]

            # Money coming in
            if event_type in MONEY_IN:

                account["balance"] += amount

                response = {
                    "decision": "APPROVE",
                    "reason_codes": ["NONE"],
                    "matched_rules": [],
                    "actions": [],
                    "balance_after": account["balance"],
                    "explanation": "Money credited successfully."
                }

            # Money going out
            else:

                # Step 1: Frozen account
                if account["frozen"]:

                    result = {
                        "decision": "DECLINE",
                        "reason_codes": ["ACCOUNT_FROZEN"],
                        "matched_rules": [],
                        "freeze": False
                    }

                    facts = {}

                # Step 2: Insufficient funds
                elif account["balance"] < amount:

                    result = {
                        "decision": "DECLINE",
                        "reason_codes": ["INSUFFICIENT_FUNDS"],
                        "matched_rules": [],
                        "freeze": False
                    }

                    facts = {}

                # Step 3: Rule engine
                else:

                    ruleset = session["rules"]

                    if ruleset is None:
                        ruleset = {
                            "default": {
                                "decision": "APPROVE",
                                "reason": "NONE"
                            },
                            "rules": []
                        }

                    facts = build_facts(
                        event,
                        session["history"],
                        account["balance"],
                        ruleset
                    )

                    result = evaluate_rules(
                        ruleset,
                        facts,
                        event
                    )

                decision = result["decision"]
                reasons = result["reason_codes"]
                matched = result["matched_rules"]

                actions = []

                # Step 4: Hold capacity
                if decision == "HOLD":

                    event_time = parse_ts(event.get("ts"))

                    if event_time:
                        hour_key = event_time.strftime("%Y-%m-%d-%H")
                    else:
                        hour_key = "unknown"

                    used = session["hold_counts"].get(hour_key, 0)

                    if used >= session["hold_capacity"]:
                        decision = "APPROVE"
                        reasons = ["HOLD_CAPACITY_EXCEEDED"]

                    else:
                        session["hold_counts"][hour_key] = used + 1

                # Step 5: Freeze
                if (
                    decision == "DECLINE"
                    and result.get("freeze", False)
                ):
                    account["frozen"] = True

                    actions.append({
                        "type": "FREEZE",
                        "account_id": account_id
                    })

                # Step 6: Apply balance effect
                if decision == "APPROVE":

                    account["balance"] -= amount

                    # INTERNAL transfer credits receiver.
                    if (
                        event_type == "TRANSFER"
                        and event.get("rail") == "INTERNAL"
                    ):
                        receiver_id = (
                            event.get("counterparty") or {}
                        ).get("account_id")

                        if receiver_id in session["accounts"]:
                            session["accounts"][receiver_id][
                                "balance"
                            ] += amount

                elif decision == "HOLD":

                    account["balance"] -= amount

                    receiver_id = None

                    if (
                        event_type == "TRANSFER"
                        and event.get("rail") == "INTERNAL"
                    ):
                        receiver_id = (
                            event.get("counterparty") or {}
                        ).get("account_id")

                    session["holds"][seq] = {
                        "account_id": account_id,
                        "amount": amount,
                        "internal_receiver": receiver_id,
                        "open": True
                    }

                response = {
                    "decision": decision,
                    "reason_codes": reasons,
                    "matched_rules": matched,
                    "actions": actions,
                    "balance_after": account["balance"],
                    "facts": facts,
                    "explanation": explanation_text(
                        {
                            "decision": decision,
                            "reason_codes": reasons,
                            "matched_rules": matched
                        },
                        facts
                    )
                }

        # ----------------------------------------
        # SAVE RESPONSE, PAYLOAD AND EVENT
        # ----------------------------------------

        session["responses"][seq] = response
        session["payloads"][seq] = event
        session["history"].append(event)

        return response