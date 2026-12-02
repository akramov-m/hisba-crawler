from datetime import UTC, date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from hisba_crawler.domain.instant import local_to_instant
from tests.conftest import make_product

TASHKENT = ZoneInfo("Asia/Tashkent")  # UTC+5, no DST


def test_local_datetime_from_site_becomes_utc_instant() -> None:
    assert local_to_instant(datetime(2026, 11, 27, 3, 0), TASHKENT) == datetime(
        2026, 11, 26, 22, 0, tzinfo=UTC
    )


def test_local_date_means_local_midnight() -> None:
    assert local_to_instant(date(2026, 11, 27), TASHKENT) == datetime(
        2026, 11, 26, 19, 0, tzinfo=UTC
    )


def test_aware_datetime_keeps_its_own_offset() -> None:
    moscow = timezone(timedelta(hours=3))
    assert local_to_instant(datetime(2026, 11, 27, 3, 0, tzinfo=moscow), TASHKENT) == datetime(
        2026, 11, 27, 0, 0, tzinfo=UTC
    )


def test_dto_normalises_scraped_at_to_utc() -> None:
    dto = make_product(scraped_at=datetime(2026, 11, 27, 3, 0, tzinfo=TASHKENT))

    assert dto.scraped_at.tzinfo is UTC
    assert dto.scraped_at == datetime(2026, 11, 26, 22, 0, tzinfo=UTC)


def test_dto_rejects_naive_scraped_at() -> None:
    with pytest.raises(ValidationError):
        make_product(scraped_at=datetime(2026, 11, 27, 3, 0))
