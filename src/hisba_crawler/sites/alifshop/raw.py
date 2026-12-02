from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict


@dataclass(frozen=True, slots=True)
class AlifListing:
    """One item from a category's offers page, plus the category it was listed under.

    ``offer`` stays an unvalidated dict, so a malformed item fails only itself in the mapper.
    """

    category: str
    category_slug: str
    offer: dict[str, Any]


class RawPartner(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    id: int | None = None
    name: str | None = None


class RawLabel(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    text_uz: str | None = None
    text_ru: str | None = None


class RawAlifOffer(BaseModel):
    """Shape of one item from ``GET web/client/categories/offers``. Prices are in tiyin."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    moderated_offer_id: str | None = None
    offer_id: str | int | None = None
    slug: str
    name: str
    price: int
    old_price: int | None = None
    quantity: int | None = None
    discount: int | None = None  # percent, negative: -17
    image_path: str | None = None
    partner: RawPartner | None = None
    label: RawLabel | None = None


class RawNamed(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    name: str | None = None


class RawBrandRef(RawNamed):
    id: int | None = None  # brand ids are numbers (model ids are UUIDs)


class RawAlifOfferDetail(BaseModel):
    """``moderated_offer`` of ``GET web/client/moderated-offers/{slug}``. Only what the
    listing lacks."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    id: str
    model: RawNamed | None = None
    brand: RawBrandRef | None = None


class RawAlifDetailResponse(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    moderated_offer: RawAlifOfferDetail


class RawAlifBrand(BaseModel):
    """One item of ``GET web/client/brands``."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    id: int
    image: str | None = None


class RawAlifBrandPage(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    data: list[RawAlifBrand]
