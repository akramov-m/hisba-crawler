import json
from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from hisba_crawler.domain.details import ProductDetails
from hisba_crawler.domain.errors import MappingError
from hisba_crawler.domain.product import Availability
from hisba_crawler.sites.alifshop.crawler import (
    CATEGORY_TREE_URL,
    AlifShopCrawler,
    Category,
    leaf_categories,
)
from hisba_crawler.sites.alifshop.details import BRANDS_URL, AlifShopDetails
from hisba_crawler.sites.alifshop.mapper import (
    AlifShopMapper,
    parse_brand_images,
    parse_details,
)
from hisba_crawler.sites.alifshop.raw import AlifListing
from tests.conftest import read_fixture
from tests.fakes import StubFetcher

OFFERS: list[dict[str, Any]] = json.loads(read_fixture("alifshop_offers.json"))["data"]
TREE: list[dict[str, Any]] = json.loads(read_fixture("alifshop_category_tree.json"))["data"]


def listing(offer: dict[str, Any]) -> AlifListing:
    return AlifListing(category="Smartfonlar", category_slug="smartfoni", offer=offer)


def test_mapper_converts_tiyin_and_keeps_discount(scraped_at: datetime) -> None:
    dto = AlifShopMapper().to_dto(listing(OFFERS[0]), scraped_at=scraped_at)

    assert dto.key == "alifshop:38e53a31-aaf0-49a7-a775-d7ed3031f6df"
    assert dto.price == Decimal("2388000.00")
    assert dto.old_price == Decimal("2888000.00")
    assert dto.currency == "UZS"
    assert dto.availability is Availability.IN_STOCK
    assert dto.category == "Smartfonlar"
    assert str(dto.url) == (
        "https://alifshop.uz/moderated-offer/smartfon-huawei-nova-y74-8-128-gb-cherniy-1794981274"
    )
    assert dto.attributes == {
        "category_slug": "smartfoni",
        "seller": "FIRST MOBILE",
        "discount_percent": "17",
    }


def test_mapper_without_old_price_and_with_label(scraped_at: datetime) -> None:
    dto = AlifShopMapper().to_dto(listing(OFFERS[1]), scraped_at=scraped_at)

    assert dto.price == Decimal("540000.00")
    assert dto.old_price is None
    assert dto.attributes["label"] == "0-0-4"
    assert dto.attributes["seller"] == "Alif Shop"


def test_mapper_marks_zero_quantity_out_of_stock(scraped_at: datetime) -> None:
    dto = AlifShopMapper().to_dto(listing(OFFERS[1] | {"quantity": 0}), scraped_at=scraped_at)

    assert dto.availability is Availability.OUT_OF_STOCK


def test_mapper_ignores_old_price_not_above_price(scraped_at: datetime) -> None:
    offer = OFFERS[1] | {"old_price": OFFERS[1]["price"]}

    assert AlifShopMapper().to_dto(listing(offer), scraped_at=scraped_at).old_price is None


@pytest.mark.parametrize(
    ("override", "error"),
    [
        ({"moderated_offer_id": None, "offer_id": None}, MappingError),
        ({"price": 0}, MappingError),
        ({"price": "not-a-number"}, ValidationError),
    ],
)
def test_mapper_rejects_malformed_offer(
    override: dict[str, Any], error: type[Exception], scraped_at: datetime
) -> None:
    with pytest.raises(error):
        AlifShopMapper().to_dto(listing(OFFERS[1] | override), scraped_at=scraped_at)


def test_leaf_categories_use_uzbek_names() -> None:
    leaves = leaf_categories(TREE)

    assert Category(slug="smartfoni-apple", name="Apple smartfonlar") in leaves
    assert all(leaf.slug not in {"smartfoni-i-gadzheti", "audiotehnika"} for leaf in leaves)
    assert len(leaves) == 7


class FakeFetcher(StubFetcher):
    """Two leaf categories: 'a' has 2 pages, 'b' has 1 page that repeats an offer of 'a'."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, int]] = []

    async def get_text(self, url: str, params: Mapping[str, Any] | None = None) -> str:
        raise NotImplementedError

    async def get_json(self, url: str, params: Mapping[str, Any] | None = None) -> Any:
        if url == CATEGORY_TREE_URL:
            return {
                "data": [
                    {
                        "slug": "root",
                        "name": "Root",
                        "children": [
                            {"slug": "a", "name": "A", "name_uz": "A uz", "children": []},
                            {"slug": "b", "name": "B", "children": []},
                        ],
                    }
                ]
            }
        assert params is not None
        slug, page = params["category"], int(params["page"])
        self.calls.append((slug, page))
        pages = {("a", 1): ["1", "2"], ("a", 2): ["3"], ("b", 1): ["3", "4"]}
        last_page = {"a": 2, "b": 1}[slug]
        offers = [{"moderated_offer_id": i} for i in pages[(slug, page)]]
        return {"data": offers, "meta": {"current_page": page, "last_page": last_page}}


async def test_crawler_walks_leaf_categories_pages_and_skips_repeats() -> None:
    fetcher = FakeFetcher()

    items = [item async for item in AlifShopCrawler(fetcher).crawl()]

    assert [(i.category, i.offer["moderated_offer_id"]) for i in items] == [
        ("A uz", "1"),
        ("A uz", "2"),
        ("A uz", "3"),
        ("B", "4"),
    ]
    assert fetcher.calls == [("a", 1), ("a", 2), ("b", 1)]


DETAIL: dict[str, Any] = json.loads(read_fixture("alifshop_offer_detail.json"))
DETAIL_ID = "38e53a31-aaf0-49a7-a775-d7ed3031f6df"


def test_parse_details_reads_model_and_brand() -> None:
    assert parse_details(DETAIL, external_id=DETAIL_ID) == ProductDetails(
        model="Nova Y74", brand="Huawei"
    )


def test_parse_details_takes_the_brand_image_by_brand_id() -> None:
    huawei = DETAIL["moderated_offer"]["brand"]["id"]
    logos = {huawei: "https://s3.example/huawei.png"}

    details = parse_details(DETAIL, external_id=DETAIL_ID, brand_images=logos)

    assert details.brand_image_url == "https://s3.example/huawei.png"
    other = parse_details(DETAIL, external_id=DETAIL_ID, brand_images={1: "https://x.example/1"})
    assert other.brand_image_url is None


def test_parse_brand_images_skips_brands_without_an_image() -> None:
    body = {"data": [{"id": 1, "image": "https://s3.example/a.jpg"}, {"id": 2, "image": " "}]}

    assert parse_brand_images(body) == {1: "https://s3.example/a.jpg"}


def test_parse_details_without_model() -> None:
    body = {"moderated_offer": DETAIL["moderated_offer"] | {"model": None, "brand": {"name": " "}}}

    assert parse_details(body, external_id=DETAIL_ID) == ProductDetails()


def test_parse_details_rejects_another_offer() -> None:
    with pytest.raises(MappingError):
        parse_details(DETAIL, external_id="other")


def test_parse_details_rejects_malformed_body() -> None:
    with pytest.raises(ValidationError):
        parse_details({"data": []}, external_id=DETAIL_ID)


class DetailFetcherStub(StubFetcher):
    def __init__(self) -> None:
        self.urls: list[str] = []

    async def get_text(self, url: str, params: Mapping[str, Any] | None = None) -> str:
        raise NotImplementedError

    async def get_json(self, url: str, params: Mapping[str, Any] | None = None) -> Any:
        self.urls.append(url)
        if url == BRANDS_URL:
            huawei = DETAIL["moderated_offer"]["brand"]["id"]
            return {"data": [{"id": huawei, "image": "https://s3.example/huawei.png"}]}
        return DETAIL


async def test_details_fetcher_requests_the_offer_by_slug(scraped_at: datetime) -> None:
    fetcher = DetailFetcherStub()
    product = AlifShopMapper().to_dto(listing(OFFERS[0]), scraped_at=scraped_at)

    details_fetcher = AlifShopDetails(fetcher)
    details = await details_fetcher.fetch(product)
    await details_fetcher.fetch(product)

    offer_url = (
        "https://gw.alifshop.uz/web/client/moderated-offers/"
        "smartfon-huawei-nova-y74-8-128-gb-cherniy-1794981274"
    )
    assert fetcher.urls == [BRANDS_URL, offer_url, offer_url]  # brands only once per run
    assert details.model == "Nova Y74"
    assert details.brand_image_url == "https://s3.example/huawei.png"
