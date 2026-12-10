from engine.facts import get_builtin_facts

event = {
    "type": "TRANSFER",
    "ts": "2026-12-10T23:20:00+06:00",
    "amount": 15000,
    "geo": "Dhaka",

    "customer": {
        "id": "C-113",
        "home_geo": "Rajshahi",
        "avg_monthly_out": 30000
    },

    "counterparty": {
        "account_id": "X-771",
        "first_seen": None
    }
}

facts = get_builtin_facts(
    event,
    account_balance=50000
)

print("Extracted Facts:")
print(facts)