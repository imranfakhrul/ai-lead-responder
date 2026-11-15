"""Price guard: the agent may only say prices that are on the business's list or a live listing."""

import re
from decimal import Decimal

HOLDING_PRICE = "Good question on price — the team will confirm the exact figure with you on the call."

_NUMBER = r"(\d[\d,]*(?:\.\d{1,2})?)"
_PATTERNS = [
    re.compile(r"\$\s?" + _NUMBER),
    re.compile(_NUMBER + r"\s?(?:USD|dollars?)\b", re.IGNORECASE),
]


def money_amounts(text: str) -> set[Decimal]:
    """Every money amount written in the text, e.g. '$1,850.00' and '1850 USD' both give 1850."""
    found = set()
    for pattern in _PATTERNS:
        for raw in pattern.findall(text):
            found.add(Decimal(raw.replace(",", "")).normalize())
    return found


def guard_prices(reply: str, allowed: set[int]) -> tuple[str, bool]:
    """Returns (reply, False) when every amount is allowed; otherwise (HOLDING_PRICE, True)."""
    if all(amount in allowed for amount in money_amounts(reply)):
        return reply, False
    return HOLDING_PRICE, True


_CLOCK = re.compile(r"\b\d{1,2}(?::\d{2})?\s?(?:a\.?m\.?|p\.?m\.?)(?![a-z])|\b\d{1,2}:\d{2}\b", re.IGNORECASE)


def mentions_times(text: str) -> bool:
    """True when the text names a clock time, e.g. '10:00 AM', '2pm' or '14:30'."""
    return bool(_CLOCK.search(text))


_FOLLOW_UP = re.compile(r"\b(?:in touch|reach out|get back to you|contact you|follow(?:s|ing)? up|call you back)\b",
                        re.IGNORECASE)


def promises_follow_up(text: str) -> bool:
    """True when the text says someone will contact the person later, e.g. 'someone will be in touch'."""
    return bool(_FOLLOW_UP.search(text))
