from engine.rule_parser import compile_ruleset
from engine.rule_engine import evaluate_rules


ruleset = {
    "version": "R-2",

    "default": {
        "decision": "APPROVE",
        "reason": "NONE"
    },

    "rules": [
        {
            "id": "R-ATO-03",
            "priority": 20,
            "enabled": True,
            "text": (
                "If the customer has failed to log in "
                "2 or more times in the 45 minutes before "
                "this event, and their SIM was swapped "
                "60 minutes ago or less, hold it for the "
                "analysts as an account takeover, and "
                "keep checking the rest."
            )
        }
    ]
}

# Step 1: Compile rules
compiled = compile_ruleset(ruleset)

# Step 2: Prepare facts
facts = {
    "f.mins_since_sim_swap": 15,
    "f.failed_logins_45m": 2
}

# Step 3: Prepare event
event = {
    "type": "TRANSFER",
    "amount": 15000
}

# Step 4: Evaluate rules
result = evaluate_rules(
    compiled,
    facts,
    event
)

print("AI Engine Result:")
print(result)