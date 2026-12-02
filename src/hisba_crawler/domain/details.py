"""Product details that a site shows only on the product page (one extra request each).

Model and brand practically never change, while the price changes daily. So details are
fetched once per product, stored, and reused on later crawls until they get stale.
"""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class ProductDetails:
    model: str | None = None
    brand: str | None = None
    brand_image_url: str | None = None


@dataclass(frozen=True, slots=True)
class StoredDetails:
    details: ProductDetails
    fetched_at: datetime
