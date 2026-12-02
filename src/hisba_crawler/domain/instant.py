"""All times in this service are instants: timezone-aware datetimes normalised to UTC.

Sites show local dates/times; mappers convert them with ``local_to_instant`` before
they enter a ``ProductDTO``. Instants are stored as-is (``timestamptz``) and sent to
Kafka as ISO-8601 UTC (``2026-11-26T22:00:00Z``), which Java reads as ``Instant``.
Converting back to local time for display is the consumer's job (hisba-main).
"""

from datetime import UTC, date, datetime, time
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, AwareDatetime


def to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("naive datetime: timezone unknown, cannot convert to an instant")
    return value.astimezone(UTC)


# Rejects naive datetimes, converts any offset to UTC.
Instant = Annotated[AwareDatetime, AfterValidator(to_utc)]


def local_to_instant(value: datetime | date, tz: ZoneInfo) -> datetime:
    """Interpret a site's local date/time in ``tz`` and return the UTC instant.

    A bare ``date`` means local midnight of that day.
    An already-aware datetime keeps its own offset and is just converted to UTC.
    """
    if not isinstance(value, datetime):
        value = datetime.combine(value, time.min)
    if value.tzinfo is None:
        value = value.replace(tzinfo=tz)
    return value.astimezone(UTC)


def now() -> datetime:
    return datetime.now(UTC)
