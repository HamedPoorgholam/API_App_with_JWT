def redact_secrets(text: str, secrets: list[str] | None = None) -> str:
    """Replace known secret strings before persisting or logging error text."""
    cleaned = text
    for value in secrets or []:
        if value and len(value) >= 4:
            cleaned = cleaned.replace(value, "[REDACTED]")
    return cleaned
