"""Kafka message contract for topic ``product-crawler`` (consumed by hisba-main, Java).

Deliberately separate from the domain ``ProductDTO``: this is an integration
contract (camelCase, grouped blocks), so the domain model can evolve without
breaking consumers. Adding optional fields is fine; anything else needs a new
``SCHEMA_VERSION`` and a new topic.

    {
      "schemaVersion": 1,
      "scrapedAt": "2026-11-26T22:00:00Z",   # Instant (UTC) of the crawl run -> Java Instant
      "site":    {"code", "name", "url", "logoUrl"},
      "product": {"externalId", "name", "model", "brand", "brandImageUrl", "category",
                  "url", "imageUrl", "attributes"},
      "price":   {"amount", "oldAmount", "discountPercent", "currency", "availability"}
    }
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import Final

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from hisba_crawler.domain.instant import Instant
from hisba_crawler.domain.product import Availability, ProductDTO
from hisba_crawler.domain.site import SiteInfo

SCHEMA_VERSION: Final = 1


class _Message(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, frozen=True, extra="forbid"
    )


class SiteBlock(_Message):
    code: str
    name: str
    url: str
    logo_url: str | None = None  # added after the first release


class ProductBlock(_Message):
    external_id: str
    name: str
    model: str | None
    brand: str | None
    brand_image_url: str | None = None  # added after the first release
    category: str | None
    url: str
    image_url: str | None
    attributes: dict[str, str]


class PriceBlock(_Message):
    amount: Decimal  # what the customer pays now
    old_amount: Decimal | None  # crossed-out price before the discount
    # Derived from amount/oldAmount the same way for every site; null without a discount.
    # Added after the first release, hence the default (older messages lack it).
    discount_percent: Decimal | None = None
    currency: str
    availability: Availability


class ProductEvent(_Message):
    schema_version: int = SCHEMA_VERSION
    scraped_at: Instant
    site: SiteBlock
    product: ProductBlock
    price: PriceBlock

    @classmethod
    def from_dto(cls, dto: ProductDTO, site: SiteInfo) -> "ProductEvent":
        if dto.site != site.code:
            raise ValueError(f"site mismatch: product {dto.site!r} vs site {site.code!r}")
        return cls(
            scraped_at=dto.scraped_at,
            site=SiteBlock(code=site.code, name=site.name, url=site.url, logo_url=site.logo_url),
            product=ProductBlock(
                external_id=dto.external_id,
                name=dto.name,
                model=dto.model,
                brand=dto.brand,
                brand_image_url=str(dto.brand_image_url) if dto.brand_image_url else None,
                category=dto.category,
                url=str(dto.url),
                image_url=str(dto.image_url) if dto.image_url else None,
                attributes=dto.attributes,
            ),
            price=PriceBlock(
                amount=dto.price,
                old_amount=dto.old_price,
                discount_percent=discount_percent(dto.price, dto.old_price),
                currency=dto.currency,
                availability=dto.availability,
            ),
        )

    @property
    def key(self) -> str:
        return f"{self.site.code}:{self.product.external_id}"


def discount_percent(amount: Decimal, old_amount: Decimal | None) -> Decimal | None:
    """``(old - new) / old * 100``, 2 decimals, half-up; None when there is no discount."""
    if old_amount is None or old_amount <= amount or old_amount <= 0:
        return None
    return ((old_amount - amount) / old_amount * 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
