"""Best-effort interaction logging shared by admitted and refused commands."""


def log_quietly(app, record: dict) -> bool:
    """Write a failure to the interaction log; a log that fails too (a full disk) never costs the reply."""
    try:
        app.agent.log(record)
        return True
    except Exception:
        return False
