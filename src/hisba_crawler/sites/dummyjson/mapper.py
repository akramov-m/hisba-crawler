from datetime import datetime
from decimal import Decimal
from typing import Any, Final

from hisba_crawler.domain.product import Availability, ProductDTO
from hisba_crawler.sites.base import ProductMapper
from hisba_crawler.sites.dummyjson.raw import RawDummyProduct

SITE: Final = "dummyjson"


class DummyJsonMapper(ProductMapper[dict[str, Any]]):
    def to_dto(self, raw: dict[str, Any], *, scraped_at: datetime) -> ProductDTO:
        item = RawDummyProduct.model_validate(raw)

        attributes: dict[str, str] = {}
        if item.sku:
            attributes["sku"] = item.sku
        if item.discountPercentage:
            attributes["discount_percent"] = str(item.discountPercentage)

        return ProductDTO(
            site=SITE,
            external_id=str(item.id),
            name=item.title,
            url=f"https://dummyjson.com/products/{item.id}",
            price=Decimal(str(item.price)),  # via str: avoid float artefacts
            currency="USD",
            availability=_availability(item),
            category=item.category,
            brand=item.brand,
            image_url=item.thumbnail,
            attributes=attributes,
            scraped_at=scraped_at,
        )


def _availability(item: RawDummyProduct) -> Availability:
    if item.stock is not None:
        return Availability.IN_STOCK if item.stock > 0 else Availability.OUT_OF_STOCK
    if item.availabilityStatus:
        return (
            Availability.OUT_OF_STOCK
            if item.availabilityStatus.lower() == "out of stock"
            else Availability.IN_STOCK
        )
    return Availability.UNKNOWN
