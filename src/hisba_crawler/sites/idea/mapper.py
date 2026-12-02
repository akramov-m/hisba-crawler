from datetime import datetime
from decimal import Decimal
from typing import Any, Final

from hisba_crawler.domain.errors import MappingError
from hisba_crawler.domain.product import Availability, ProductDTO
from hisba_crawler.sites._common.model import extract_model, normalize_model
from hisba_crawler.sites.base import ProductMapper
from hisba_crawler.sites.idea.raw import RawIdeaProduct

SITE: Final = "idea"


class IdeaMapper(ProductMapper[dict[str, Any]]):
    def to_dto(self, raw: dict[str, Any], *, scraped_at: datetime) -> ProductDTO:
        item = RawIdeaProduct.model_validate(raw)
        if item.current_price <= 0:
            raise MappingError(f"non-positive price {item.current_price} for {item.id}")

        brand = (item.brand_name or "").strip() or None
        price = Decimal(item.current_price)
        # The site sends old_price == current_price when there is no discount.
        old_price = Decimal(item.old_price) if item.old_price else None

        return ProductDTO(
            site=SITE,
            external_id=str(item.id),
            name=item.title_name,
            # idea fills `name` with the model by hand; it is sometimes noisy, so clean it,
            # and fall back to reading it out of the full name.
            model=normalize_model(item.name, brand) or extract_model(item.title_name, brand),
            brand=brand,
            brand_image_url=(item.brand_img or None) if brand else None,
            category=item.category_name,
            url=item.url,
            image_url=item.img or None,
            price=price,
            old_price=old_price if old_price is not None and old_price > price else None,
            currency="UZS",
            availability=_availability(item.in_stock),
            attributes={"sku": item.sku} if item.sku else {},
            scraped_at=scraped_at,
        )


def _availability(in_stock: int | None) -> Availability:
    if in_stock is None:
        return Availability.UNKNOWN
    return Availability.IN_STOCK if in_stock > 0 else Availability.OUT_OF_STOCK
