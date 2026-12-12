import re

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate_and_normalize_email(value: str) -> str:
    """Trim, lowercase, and validate email format (allows .local/.example dev TLDs)."""
    normalized = value.strip().lower()
    if not EMAIL_REGEX.match(normalized):
        raise ValueError("Invalid email address format.")
    return normalized
