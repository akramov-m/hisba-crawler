"""Reusable helpers for mappers."""

import re
from decimal import Decimal, InvalidOperation

from hisba_crawler.domain.errors import MappingError

_NOT_NUMERIC = re.compile(r"[^\d.,]")


def parse_price(text: str | None) -> Decimal:
    """Parse a human-formatted price into a Decimal.

    Handles currency symbols/words and the common separator styles:
    ``"£51.77"``, ``"1 250 000 so'm"``, ``"12,500.00"``, ``"12.500,50"``, ``"99,90"``.
    """
    if text is None:
        raise MappingError("price is missing")

    cleaned = _NOT_NUMERIC.sub("", text)
    if not any(ch.isdigit() for ch in cleaned):
        raise MappingError(f"no digits in price: {text!r}")

    has_comma, has_dot = "," in cleaned, "." in cleaned
    if has_comma and has_dot:
        # The right-most separator is the decimal one.
        decimal_sep = "," if cleaned.rfind(",") > cleaned.rfind(".") else "."
        thousands_sep = "." if decimal_sep == "," else ","
        cleaned = cleaned.replace(thousands_sep, "").replace(decimal_sep, ".")
    elif has_comma or has_dot:
        sep = "," if has_comma else "."
        head, _, tail = cleaned.rpartition(sep)
        is_decimal = cleaned.count(sep) == 1 and len(tail) in (1, 2)
        cleaned = f"{head.replace(sep, '')}.{tail}" if is_decimal else cleaned.replace(sep, "")

    try:
        return Decimal(cleaned)
    except InvalidOperation as exc:
        raise MappingError(f"unparseable price: {text!r}") from exc
