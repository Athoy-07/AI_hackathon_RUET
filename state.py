sessions = {}


def create_session(session_id, config):
    sessions[session_id] = {
        "accounts": {},
        "rules": config.get("rules", {}),
        "history": []
    }


def get_session(session_id):
    return sessions.get(session_id)