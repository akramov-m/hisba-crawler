import json
from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from hisba_crawler.domain.errors import MappingError
from hisba_crawler.domain.product import Availability
from hisba_crawler.sites.idea.crawler import BRANDS_URL, IdeaCrawler
from hisba_crawler.sites.idea.mapper import IdeaMapper
from tests.conftest import read_fixture
from tests.fakes import StubFetcher

ITEMS: list[dict[str, Any]] = json.loads(read_fixture("idea_products.json"))["data"]
BRAUN, NO_BRAND, CHARGER = ITEMS
NO_BRANDS: dict[str, Any] = {"data": [], "meta": {"last_page": 1}}


def test_mapper_uses_the_model_field(scraped_at: datetime) -> None:
    dto = IdeaMapper().to_dto(BRAUN, scraped_at=scraped_at)

    assert dto.key == "idea:8008"
    assert dto.name == "Ручной блендер Braun MultiQuick 1 MQ10.202M WH"
    assert dto.model == "MQ10.202MWH"
    assert dto.brand == "Braun"
    assert dto.price == Decimal("699000")
    assert dto.old_price is None  # old_price == current_price means no discount
    assert dto.currency == "UZS"
    assert dto.availability is Availability.IN_STOCK
    assert dto.category == "Блендеры"
    assert (
        str(dto.url)
        == "https://idea.uz/product/8008-ruchnoj-blender-braun-multiquick-1-mq10-202m-wh"
    )
    assert dto.attributes == {"sku": BRAUN["sku"]}


def test_mapper_cleans_a_noisy_model_field(scraped_at: datetime) -> None:
    assert IdeaMapper().to_dto(CHARGER, scraped_at=scraped_at).model == "EC-305-25845"


def test_mapper_takes_the_brand_image_the_crawler_attached(scraped_at: datetime) -> None:
    logo = "https://api.idea.uz/storage/brands/braun.png"
    mapper = IdeaMapper()

    assert (
        str(mapper.to_dto(BRAUN | {"brand_img": logo}, scraped_at=scraped_at).brand_image_url)
        == logo
    )
    assert mapper.to_dto(BRAUN, scraped_at=scraped_at).brand_image_url is None


def test_mapper_drops_a_brand_image_without_a_brand(scraped_at: datetime) -> None:
    raw = NO_BRAND | {"brand_img": "https://api.idea.uz/storage/brands/x.png"}

    assert IdeaMapper().to_dto(raw, scraped_at=scraped_at).brand_image_url is None


def test_mapper_treats_empty_brand_as_none(scraped_at: datetime) -> None:
    assert IdeaMapper().to_dto(NO_BRAND, scraped_at=scraped_at).brand is None


def test_mapper_keeps_a_real_discount(scraped_at: datetime) -> None:
    dto = IdeaMapper().to_dto(BRAUN | {"old_price": 899000}, scraped_at=scraped_at)

    assert dto.old_price == Decimal("899000")


def test_mapper_marks_zero_stock_out_of_stock(scraped_at: datetime) -> None:
    dto = IdeaMapper().to_dto(BRAUN | {"in_stock": 0}, scraped_at=scraped_at)

    assert dto.availability is Availability.OUT_OF_STOCK


@pytest.mark.parametrize(
    ("override", "error"),
    [
        ({"current_price": 0}, MappingError),
        ({"current_price": "free"}, ValidationError),
        ({"title_name": None}, ValidationError),
    ],
)
def test_mapper_rejects_malformed_item(
    override: dict[str, Any], error: type[Exception], scraped_at: datetime
) -> None:
    with pytest.raises(error):
        IdeaMapper().to_dto(BRAUN | override, scraped_at=scraped_at)


class ShiftingFetcher(StubFetcher):
    """3 products on 2 pages; on the first pass the unstable sort shows id 2 twice and
    hides id 3, on the second pass the order is right."""

    def __init__(self) -> None:
        self.calls: list[int] = []
        self.passes = 0

    async def get_json(self, url: str, params: Mapping[str, Any] | None = None) -> Any:
        assert params is not None
        if url == BRANDS_URL:
            return NO_BRANDS
        page = int(params["page"])
        self.calls.append(page)
        if page == 1:
            self.passes += 1
        pages = {1: [1, 2], 2: [2] if self.passes == 1 else [3]}
        return {
            "data": [{"id": i} for i in pages[page]],
            "meta": {"current_page": page, "last_page": 2, "total": 3},
        }


async def test_crawler_repeats_the_pass_until_every_product_is_seen() -> None:
    fetcher = ShiftingFetcher()

    ids = [item["id"] async for item in IdeaCrawler(fetcher).crawl()]

    assert ids == [1, 2, 3]
    assert fetcher.calls == [1, 2, 1, 2]


class DuplicatingFetcher(StubFetcher):
    """meta.total counts a product listed twice, so ``seen`` never reaches it."""

    def __init__(self) -> None:
        self.calls = 0

    async def get_json(self, url: str, params: Mapping[str, Any] | None = None) -> Any:
        if url == BRANDS_URL:
            return NO_BRANDS
        self.calls += 1
        return {"data": [{"id": 1}, {"id": 1}], "meta": {"last_page": 1, "total": 2}}


async def test_crawler_stops_when_a_pass_finds_nothing_new() -> None:
    fetcher = DuplicatingFetcher()

    ids = [item["id"] async for item in IdeaCrawler(fetcher).crawl()]

    assert ids == [1]
    assert fetcher.calls == 2  # the second pass found nothing new, so no third


class BrandedFetcher(StubFetcher):
    """Brands on 2 pages; products reference one with a logo, one without, and none."""

    async def get_json(self, url: str, params: Mapping[str, Any] | None = None) -> Any:
        assert params is not None
        if url == BRANDS_URL:
            pages = {
                1: [{"id": 22, "img": "https://api.idea.uz/b/braun.png"}],
                2: [{"id": 239, "img": None}],
            }
            return {"data": pages[int(params["page"])], "meta": {"last_page": 2}}
        items = [{"id": 1, "brand_id": 22}, {"id": 2, "brand_id": 239}, {"id": 3, "brand_id": None}]
        return {"data": items, "meta": {"last_page": 1, "total": 3}}


async def test_crawler_attaches_brand_images_by_brand_id() -> None:
    items = [item async for item in IdeaCrawler(BrandedFetcher()).crawl()]

    assert [item["brand_img"] for item in items] == ["https://api.idea.uz/b/braun.png", None, None]


class BrokenBrandsFetcher(StubFetcher):
    async def get_json(self, url: str, params: Mapping[str, Any] | None = None) -> Any:
        if url == BRANDS_URL:
            raise RuntimeError("brands endpoint is down")
        return {"data": [{"id": 1, "brand_id": 22}], "meta": {"last_page": 1, "total": 1}}


async def test_crawler_still_crawls_when_brands_fail() -> None:
    items = [item async for item in IdeaCrawler(BrokenBrandsFetcher()).crawl()]

    assert items == [{"id": 1, "brand_id": 22, "brand_img": None}]
