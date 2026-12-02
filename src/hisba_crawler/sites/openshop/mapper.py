from datetime import datetime
from decimal import Decimal
from typing import Final

from hisba_crawler.domain.errors import MappingError
from hisba_crawler.domain.product import Availability, ProductDTO
from hisba_crawler.sites._common.model import extract_model
from hisba_crawler.sites.base import ProductMapper
from hisba_crawler.sites.openshop.crawler import BASE_URL
from hisba_crawler.sites.openshop.raw import OpenshopListing, RawOpenshopProduct

SITE: Final = "openshop"
_NO_BRAND: Final = frozenset({"brend yuq", "без бренда", "no brand"})


class OpenshopMapper(ProductMapper[OpenshopListing]):
    def to_dto(self, raw: OpenshopListing, *, scraped_at: datetime) -> ProductDTO:
        item = RawOpenshopProduct.model_validate(raw.product)
        if item.price.total <= 0:
            raise MappingError(f"non-positive price {item.price.total} for {item.id}")

        brand = _brand(item.brand_name)
        price = Decimal(item.price.total)
        # The site sends old_price == total when there is no discount.
        old_price = Decimal(item.price.old_price) if item.price.old_price else None

        attributes: dict[str, str] = {}
        if raw.category:
            attributes["top_category"] = raw.category

        return ProductDTO(
            site=SITE,
            external_id=str(item.id),
            name=item.name,
            # No model field on this site: read it out of the name.
            model=extract_model(item.name, brand),
            brand=brand,
            category=raw.subcategory or raw.category,
            url=f"{BASE_URL}shop/product/{item.slug}",
            image_url=item.thumbnail_img or None,
            price=price,
            old_price=old_price if old_price is not None and old_price > price else None,
            currency=item.price.currency or "UZS",
            availability=_availability(item.is_stock),
            attributes=attributes,
            scraped_at=scraped_at,
        )


def _brand(value: str | None) -> str | None:
    brand = (value or "").strip()
    return None if not brand or brand.lower() in _NO_BRAND else brand


def _availability(is_stock: bool | None) -> Availability:
    if is_stock is None:
        return Availability.UNKNOWN
    return Availability.IN_STOCK if is_stock else Availability.OUT_OF_STOCK
