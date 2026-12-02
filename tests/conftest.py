from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from hisba_crawler.domain.product import ProductDTO

FIXTURES = Path(__file__).parent / "fixtures"
SCRAPED_AT = datetime(2026, 11, 26, 3, 0, tzinfo=UTC)


@pytest.fixture
def scraped_at() -> datetime:
    return SCRAPED_AT


def read_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def make_product(**overrides: Any) -> ProductDTO:
    data: dict[str, Any] = {
        "site": "test",
        "external_id": "1",
        "name": "Product",
        "url": "https://example.com/p/1",
        "price": Decimal("10.00"),
        "currency": "UZS",
        "scraped_at": SCRAPED_AT,
    } | overrides
    return ProductDTO(**data)
