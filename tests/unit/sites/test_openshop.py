import json
from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from hisba_crawler.domain.errors import MappingError
from hisba_crawler.domain.product import Availability
from hisba_crawler.sites.openshop.crawler import (
    MAX_LISTABLE,
    PRODUCTS_URL,
    TREE_URL,
    OpenshopCrawler,
    Query,
    category_names,
    plan_queries,
)
from hisba_crawler.sites.openshop.mapper import OpenshopMapper
from hisba_crawler.sites.openshop.raw import OpenshopListing
from tests.conftest import read_fixture
from tests.fakes import StubFetcher

PRODUCTS: list[dict[str, Any]] = json.loads(read_fixture("openshop_products.json"))["data"]
TREE: list[dict[str, Any]] = json.loads(read_fixture("openshop_category_tree.json"))["data"]
ZALMAN, GALAXY, _TECNO = PRODUCTS


def listing(product: dict[str, Any]) -> OpenshopListing:
    return OpenshopListing(category="Телефоны и планшеты", subcategory="Смартфоны", product=product)


def test_mapper_reads_discount_brand_and_model_from_name(scraped_at: datetime) -> None:
    dto = OpenshopMapper().to_dto(listing(ZALMAN), scraped_at=scraped_at)

    assert dto.key == "openshop:111799"
    assert dto.model == "Z10 DS"
    assert dto.brand == "Zalman"
    assert dto.price == Decimal("1126000")
    assert dto.old_price == Decimal("2616000")
    assert dto.currency == "UZS"
    assert dto.availability is Availability.IN_STOCK
    assert dto.category == "Смартфоны"
    assert dto.attributes == {"top_category": "Телефоны и планшеты"}
    assert str(dto.url).startswith("https://openshop.uz/shop/product/111799-")


def test_mapper_without_discount(scraped_at: datetime) -> None:
    dto = OpenshopMapper().to_dto(listing(GALAXY), scraped_at=scraped_at)

    assert dto.model == "Galaxy S26 Ultra 5G"
    assert dto.old_price is None  # old_price == total means no discount


@pytest.mark.parametrize("placeholder", ["Brend yuq", "", None])
def test_mapper_drops_placeholder_brand(placeholder: str | None, scraped_at: datetime) -> None:
    dto = OpenshopMapper().to_dto(
        listing(GALAXY | {"brand_name": placeholder}), scraped_at=scraped_at
    )

    assert dto.brand is None


def test_mapper_marks_not_in_stock(scraped_at: datetime) -> None:
    dto = OpenshopMapper().to_dto(listing(GALAXY | {"is_stock": False}), scraped_at=scraped_at)

    assert dto.availability is Availability.OUT_OF_STOCK


@pytest.mark.parametrize(
    ("override", "error"),
    [
        ({"price": {"total": 0, "old_price": 0, "currency": "UZS"}}, MappingError),
        ({"price": None}, ValidationError),
        ({"slug": None}, ValidationError),
    ],
)
def test_mapper_rejects_malformed_item(
    override: dict[str, Any], error: type[Exception], scraped_at: datetime
) -> None:
    with pytest.raises(error):
        OpenshopMapper().to_dto(listing(GALAXY | override), scraped_at=scraped_at)


def test_category_names_skip_the_brand_level() -> None:
    top, sub = category_names(TREE)

    assert top[11] == "Телефоны и планшеты"
    assert sub[4] == "Смартфоны"
    assert 20 not in sub  # "Samsung" is a third-level (brand) category


def test_plan_splits_categories_too_big_to_list() -> None:
    tree = [
        {"id": 1, "name": "Small", "products_count": 10, "subcategories": []},
        {
            "id": 2,
            "name": "Big",
            "products_count": MAX_LISTABLE + 1,
            "subcategories": [
                {"id": 21, "name": "A", "products_count": 1000},
                {"id": 22, "name": "B", "products_count": MAX_LISTABLE + 1},
            ],
        },
    ]

    assert list(plan_queries(tree)) == [
        Query("category_id", 1, "Small"),
        Query("subcategory_id", 21, "A"),
        Query("subcategory_id", 22, "B"),  # no children: listed as far as the cap allows
    ]


class FakeFetcher(StubFetcher):
    """Category 1: 2 pages; category 2: 1 page that repeats a product of category 1."""

    def __init__(self) -> None:
        self.calls: list[tuple[int, int]] = []

    async def post_json(
        self, url: str, params: Mapping[str, Any] | None = None, body: Any = None
    ) -> Any:
        if url == TREE_URL:
            return {
                "data": [
                    {"id": 1, "name": "One", "products_count": 3, "subcategories": []},
                    {"id": 2, "name": "Two", "products_count": 2, "subcategories": []},
                ]
            }
        assert url == PRODUCTS_URL and params is not None
        category, page = int(params["category_id"]), int(params["page"])
        self.calls.append((category, page))
        pages = {(1, 1): [10, 11], (1, 2): [12], (2, 1): [12, 20]}
        last = {1: 2, 2: 1}[category]
        return {
            "data": [{"id": i, "category_id": category} for i in pages[category, page]],
            "meta": {"current_page": page, "last_page": last},
        }


async def test_crawler_walks_categories_pages_and_skips_repeats() -> None:
    fetcher = FakeFetcher()

    items = [item async for item in OpenshopCrawler(fetcher).crawl()]

    assert [(i.category, i.product["id"]) for i in items] == [
        ("One", 10),
        ("One", 11),
        ("One", 12),
        ("Two", 20),
    ]
    assert fetcher.calls == [(1, 1), (1, 2), (2, 1)]


class CappedFetcher(FakeFetcher):
    async def post_json(
        self, url: str, params: Mapping[str, Any] | None = None, body: Any = None
    ) -> Any:
        response = await super().post_json(url, params, body)
        if url == PRODUCTS_URL and params and int(params["page"]) == 2:
            response["meta"]["current_page"] = 1  # the API's silent page cap
        return response


async def test_crawler_stops_when_the_api_caps_pages() -> None:
    items = [item async for item in OpenshopCrawler(CappedFetcher()).crawl()]

    assert [i.product["id"] for i in items] == [10, 11, 12, 20]
