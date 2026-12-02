from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict


@dataclass(frozen=True, slots=True)
class OpenshopListing:
    """One listing item plus the category names the crawler resolved from the tree.

    ``product`` stays an unvalidated dict, so a malformed item fails only itself.
    """

    category: str | None
    subcategory: str | None
    product: dict[str, Any]


class RawPrice(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    total: int  # what the customer pays, whole so'm
    old_price: int | None = None  # equals total when there is no discount
    currency: str | None = None


class RawOpenshopProduct(BaseModel):
    """One item of ``POST web.openshop.uz/api/v1/shop/product/get_products``."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    id: int
    name: str
    slug: str
    brand_name: str | None = None
    is_stock: bool | None = None
    thumbnail_img: str | None = None
    price: RawPrice
