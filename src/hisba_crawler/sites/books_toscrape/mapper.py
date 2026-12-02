import re
from datetime import datetime
from typing import Final

from hisba_crawler.domain.errors import MappingError
from hisba_crawler.domain.product import Availability, ProductDTO
from hisba_crawler.sites._common.parsing import parse_price
from hisba_crawler.sites.base import ProductMapper
from hisba_crawler.sites.books_toscrape.raw import RawBook

SITE: Final = "books_toscrape"

# ".../catalogue/a-light-in-the-attic_1000/index.html" -> "1000"
_ID_IN_URL = re.compile(r"_(\d+)/index\.html$")
_RATINGS: Final = {"One": "1", "Two": "2", "Three": "3", "Four": "4", "Five": "5"}


class BooksToScrapeMapper(ProductMapper[RawBook]):
    def to_dto(self, raw: RawBook, *, scraped_at: datetime) -> ProductDTO:
        match = _ID_IN_URL.search(raw.url)
        if match is None:
            raise MappingError(f"cannot extract product id from url {raw.url!r}")

        attributes: dict[str, str] = {}
        if rating := _rating(raw.rating_class):
            attributes["rating"] = rating

        return ProductDTO(
            site=SITE,
            external_id=match.group(1),
            name=raw.title or "",
            url=raw.url,
            price=parse_price(raw.price_text),
            currency="GBP",
            availability=_availability(raw.availability_text),
            category=raw.category,
            image_url=raw.image_url,
            attributes=attributes,
            scraped_at=scraped_at,
        )


def _availability(text: str | None) -> Availability:
    if not text:
        return Availability.UNKNOWN
    return Availability.IN_STOCK if "in stock" in text.lower() else Availability.OUT_OF_STOCK


def _rating(css_class: str | None) -> str | None:
    # "star-rating Three" -> "3"
    for token in (css_class or "").split():
        if token in _RATINGS:
            return _RATINGS[token]
    return None
