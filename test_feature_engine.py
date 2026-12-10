from engine.feature_engine import calculate_features


history = [
    {
        "seq": 2,
        "type": "LOGIN",
        "ts": "2026-12-10T22:40:00+06:00",
        "customer": {"id": "C-113"},
        "success": False
    },
    {
        "seq": 3,
        "type": "LOGIN",
        "ts": "2026-12-10T23:03:00+06:00",
        "customer": {"id": "C-113"},
        "success": False
    },
    {
        "seq": 4,
        "type": "SIM_SWAP",
        "ts": "2026-12-10T23:05:00+06:00",
        "customer": {"id": "C-113"}
    }
]


current_event = {
    "seq": 6,
    "type": "TRANSFER",
    "ts": "2026-12-10T23:20:00+06:00",
    "customer": {"id": "C-113"},
    "account_id": "A-113",
    "amount": 15000
}


result = calculate_features(current_event, history)

print("Calculated Features:")
print(result)