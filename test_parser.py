from engine.rule_parser import compile_ruleset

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

compiled = compile_ruleset(ruleset)

print("Compiled Ruleset:")
print(compiled)