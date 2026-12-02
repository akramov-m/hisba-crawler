from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from typing import Any, Final

from hisba_crawler.domain.details import ProductDetails
from hisba_crawler.domain.errors import MappingError
from hisba_crawler.domain.product import Availability, ProductDTO
from hisba_crawler.sites.alifshop.crawler import BASE_URL
from hisba_crawler.sites.alifshop.raw import (
    AlifListing,
    RawAlifBrandPage,
    RawAlifDetailResponse,
    RawAlifOffer,
)
from hisba_crawler.sites.base import ProductMapper

SITE: Final = "alifshop"
_TIYIN_PER_SUM: Final = Decimal(100)


class AlifShopMapper(ProductMapper[AlifListing]):
    def to_dto(self, raw: AlifListing, *, scraped_at: datetime) -> ProductDTO:
        offer = RawAlifOffer.model_validate(raw.offer)

        external_id = offer.moderated_offer_id or (
            str(offer.offer_id) if offer.offer_id is not None else None
        )
        if not external_id:
            raise MappingError(f"offer without id: {offer.slug!r}")
        if offer.price <= 0:
            raise MappingError(f"non-positive price {offer.price} for {external_id}")

        price = _to_sum(offer.price)
        old_price = _to_sum(offer.old_price) if offer.old_price else None

        return ProductDTO(
            site=SITE,
            external_id=external_id,
            name=offer.name,
            # The listing has neither brand nor model: AlifShopDetails reads them from the
            # product page, and the application fills them in (see DetailsEnricher).
            category=raw.category,
            url=f"{BASE_URL}moderated-offer/{offer.slug}",
            image_url=offer.image_path or None,
            price=price,
            old_price=old_price if old_price is not None and old_price > price else None,
            currency="UZS",
            availability=_availability(offer.quantity),
            attributes=_attributes(offer, raw),
            scraped_at=scraped_at,
        )


def parse_details(
    body: Any, *, external_id: str, brand_images: Mapping[int, str] | None = None
) -> ProductDetails:
    """Model and brand from a ``moderated-offers/{slug}`` response; the brand's logo comes
    from ``brand_images`` (see ``parse_brand_images``), because the offer has only its id."""
    offer = RawAlifDetailResponse.model_validate(body).moderated_offer
    if offer.id != external_id:
        raise MappingError(f"detail page is for {offer.id}, expected {external_id}")
    brand = _clean(offer.brand.name if offer.brand else None)
    brand_id = offer.brand.id if offer.brand else None
    return ProductDetails(
        model=_clean(offer.model.name if offer.model else None),
        brand=brand,
        brand_image_url=(brand_images or {}).get(brand_id) if brand and brand_id else None,
    )


def parse_brand_images(body: Any) -> dict[int, str]:
    """brand id -> logo URL from one ``web/client/brands`` page."""
    page = RawAlifBrandPage.model_validate(body)
    return {b.id: b.image.strip() for b in page.data if b.image and b.image.strip()}


def _clean(value: str | None) -> str | None:
    return (value or "").strip() or None


def _to_sum(tiyin: int) -> Decimal:
    return (Decimal(tiyin) / _TIYIN_PER_SUM).quantize(Decimal("0.01"))


def _availability(quantity: int | None) -> Availability:
    if quantity is None:
        return Availability.UNKNOWN
    return Availability.IN_STOCK if quantity > 0 else Availability.OUT_OF_STOCK


def _attributes(offer: RawAlifOffer, raw: AlifListing) -> dict[str, str]:
    attributes = {"category_slug": raw.category_slug}
    if offer.partner and offer.partner.name:
        attributes["seller"] = offer.partner.name.strip()
    if offer.discount:
        attributes["discount_percent"] = str(abs(offer.discount))
    if offer.label and (offer.label.text_uz or offer.label.text_ru):
        attributes["label"] = offer.label.text_uz or offer.label.text_ru or ""
    return attributes
