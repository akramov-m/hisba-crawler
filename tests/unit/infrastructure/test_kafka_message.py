"""The Kafka message is a contract with hisba-main (Java). These tests pin its exact shape."""

import json
from datetime import UTC, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from hisba_crawler.domain.product import Availability, ProductDTO
from hisba_crawler.domain.site import SiteInfo
from hisba_crawler.infrastructure.kafka.message import ProductEvent, discount_percent
from hisba_crawler.infrastructure.kafka.serialization import (
    decode_value,
    encode_key,
    encode_value,
)
from tests.conftest import make_product

UZUM = SiteInfo(code="uzum", name="Uzum Market", url="https://uzum.uz/")


def product(**overrides: object) -> ProductDTO:
    data: dict[str, object] = {
        "site": "uzum",
        "external_id": "12345",
        "name": "Samsung Galaxy S24 8/256",
        "model": "Galaxy S24",
        "brand": "Samsung",
        "category": "Smartfonlar",
        "url": "https://uzum.uz/product/12345",
        "image_url": "https://images.uzum.uz/12345.jpg",
        "attributes": {"color": "black"},
        "price": Decimal("12500000.00"),
        "old_price": Decimal("13000000.00"),
        "currency": "UZS",
        "availability": Availability.IN_STOCK,
        "scraped_at": datetime(2026, 11, 26, 22, 0, tzinfo=UTC),
    } | overrides
    return make_product(**data)


def test_message_has_site_product_price_and_date() -> None:
    event = ProductEvent.from_dto(product(), UZUM)

    assert json.loads(encode_value(event)) == {
        "schemaVersion": 1,
        "scrapedAt": "2026-11-26T22:00:00Z",
        "site": {
            "code": "uzum",
            "name": "Uzum Market",
            "url": "https://uzum.uz/",
            "logoUrl": None,
        },
        "product": {
            "externalId": "12345",
            "name": "Samsung Galaxy S24 8/256",
            "model": "Galaxy S24",
            "brand": "Samsung",
            "brandImageUrl": None,
            "category": "Smartfonlar",
            "url": "https://uzum.uz/product/12345",
            "imageUrl": "https://images.uzum.uz/12345.jpg",
            "attributes": {"color": "black"},
        },
        "price": {
            "amount": "12500000.00",
            "oldAmount": "13000000.00",
            "discountPercent": "3.85",
            "currency": "UZS",
            "availability": "in_stock",
        },
    }


def test_message_carries_site_logo_and_brand_image() -> None:
    site = SiteInfo(
        code="uzum", name="Uzum Market", url="https://uzum.uz/", logo_url="https://uzum.uz/logo.svg"
    )
    dto = product(brand_image_url="https://uzum.uz/brands/samsung.png")

    body = json.loads(encode_value(ProductEvent.from_dto(dto, site)))

    assert body["site"]["logoUrl"] == "https://uzum.uz/logo.svg"
    assert body["product"]["brandImageUrl"] == "https://uzum.uz/brands/samsung.png"


def test_optional_fields_are_sent_as_null() -> None:
    sparse = product(model=None, brand=None, category=None, image_url=None, old_price=None)

    body = json.loads(encode_value(ProductEvent.from_dto(sparse, UZUM)))

    assert body["product"]["model"] is None
    assert body["product"]["imageUrl"] is None
    assert body["price"]["oldAmount"] is None
    assert body["price"]["discountPercent"] is None


def test_key_is_site_and_external_id() -> None:
    assert encode_key(ProductEvent.from_dto(product(), UZUM)) == b"uzum:12345"


def test_roundtrip() -> None:
    event = ProductEvent.from_dto(product(), UZUM)
    assert decode_value(encode_value(event)) == event


def test_rejects_product_from_another_site() -> None:
    with pytest.raises(ValueError, match="site mismatch"):
        ProductEvent.from_dto(product(site="olx"), UZUM)


def test_scraped_at_is_sent_as_utc_instant_even_if_given_with_offset() -> None:
    tashkent_3am = datetime(2026, 11, 27, 3, 0, tzinfo=ZoneInfo("Asia/Tashkent"))

    body = json.loads(encode_value(ProductEvent.from_dto(product(scraped_at=tashkent_3am), UZUM)))

    assert body["scrapedAt"] == "2026-11-26T22:00:00Z"


@pytest.mark.parametrize(
    ("amount", "old", "expected"),
    [
        ("2300000", "2875000", "20.00"),
        ("2388000", "2888000", "17.31"),
        ("100", "100", None),  # same price: no discount
        ("120", "100", None),  # "old" below current: not a discount
        ("100", None, None),
    ],
)
def test_discount_percent(amount: str, old: str | None, expected: str | None) -> None:
    result = discount_percent(Decimal(amount), Decimal(old) if old else None)

    assert result == (Decimal(expected) if expected else None)


def test_message_without_discount_percent_still_decodes() -> None:
    body = json.loads(encode_value(ProductEvent.from_dto(product(), UZUM)))
    del body["price"]["discountPercent"]

    assert decode_value(json.dumps(body).encode()).price.discount_percent is None
