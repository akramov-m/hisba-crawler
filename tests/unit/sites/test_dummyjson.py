from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from hisba_crawler.domain.product import Availability
from hisba_crawler.sites.dummyjson.crawler import DummyJsonCrawler
from hisba_crawler.sites.dummyjson.mapper import DummyJsonMapper
from tests.fakes import StubFetcher

RAW: dict[str, Any] = {
    "id": 7,
    "title": "Chanel Coco Noir",
    "price": 129.99,
    "discountPercentage": 18.64,
    "category": "fragrances",
    "brand": "Chanel",
    "sku": "FRA-CHA-N4",
    "stock": 0,
    "thumbnail": "https://cdn.dummyjson.com/x/thumbnail.webp",
    "reviews": [{"rating": 5}],  # extra fields are ignored
}


def test_mapper_produces_unified_dto(scraped_at: datetime) -> None:
    dto = DummyJsonMapper().to_dto(RAW, scraped_at=scraped_at)

    assert dto.key == "dummyjson:7"
    assert dto.price == Decimal("129.99")
    assert dto.currency == "USD"
    assert dto.availability is Availability.OUT_OF_STOCK
    assert dto.brand == "Chanel"
    assert dto.attributes == {"sku": "FRA-CHA-N4", "discount_percent": "18.64"}
    assert str(dto.url) == "https://dummyjson.com/products/7"


def test_mapper_raises_on_malformed_item(scraped_at: datetime) -> None:
    with pytest.raises(ValidationError):
        DummyJsonMapper().to_dto({"id": "x", "title": "No price"}, scraped_at=scraped_at)


class FakeFetcher(StubFetcher):
    def __init__(self, total: int, page_size: int) -> None:
        self.total, self.page_size, self.calls = total, page_size, 0

    async def get_text(self, url: str, params: Mapping[str, Any] | None = None) -> str:
        raise NotImplementedError

    async def get_json(self, url: str, params: Mapping[str, Any] | None = None) -> Any:
        self.calls += 1
        skip = int((params or {})["skip"])
        count = max(0, min(self.page_size, self.total - skip))
        return {"products": [{"id": skip + i} for i in range(count)], "total": self.total}


async def test_crawler_walks_all_pages() -> None:
    fetcher = FakeFetcher(total=250, page_size=100)

    ids = [item["id"] async for item in DummyJsonCrawler(fetcher).crawl()]

    assert ids == list(range(250))
    assert fetcher.calls == 3
