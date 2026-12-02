"""The unified product model.

Every site adapter, no matter how its source data looks, must produce a
``ProductDTO``. It is stored in our DB and converted into the Kafka message
(``infrastructure/kafka/message.py``), so every field here reaches hisba-main.
"""

from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, HttpUrl

from hisba_crawler.domain.instant import Instant


class Availability(StrEnum):
    IN_STOCK = "in_stock"
    OUT_OF_STOCK = "out_of_stock"
    UNKNOWN = "unknown"


def _upper(value: str) -> str:
    return value.upper()


Currency = Annotated[str, Field(pattern=r"^[A-Za-z]{3}$"), AfterValidator(_upper)]
Money = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=2)]
NonEmptyStr = Annotated[str, Field(min_length=1)]


class ProductDTO(BaseModel):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True, extra="forbid")

    # Where it came from + identity: (site, external_id) is unique.
    site: NonEmptyStr
    external_id: NonEmptyStr

    # What it is.
    name: NonEmptyStr
    model: str | None = None  # e.g. "Galaxy S24" / "SM-S921B"; key for matching across sites
    brand: str | None = None
    brand_image_url: HttpUrl | None = None  # the brand's logo, when the site has one
    category: str | None = None
    url: HttpUrl
    image_url: HttpUrl | None = None
    attributes: dict[str, str] = Field(default_factory=dict)

    # How much.
    price: Money
    old_price: Money | None = None
    currency: Currency
    availability: Availability = Availability.UNKNOWN

    # When: UTC instant of the crawl run, identical for all products of that run.
    # hisba-main uses it for price history and converts to local time only for display.
    scraped_at: Instant

    @property
    def key(self) -> str:
        """Stable identity of a product across crawls; used as the Kafka message key."""
        return f"{self.site}:{self.external_id}"

    @property
    def identity(self) -> tuple[str, str]:
        return self.site, self.external_id
