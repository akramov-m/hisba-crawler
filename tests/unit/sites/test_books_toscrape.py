from datetime import datetime
from decimal import Decimal

import pytest

from hisba_crawler.domain.errors import MappingError
from hisba_crawler.domain.product import Availability
from hisba_crawler.sites.books_toscrape.mapper import BooksToScrapeMapper
from hisba_crawler.sites.books_toscrape.parser import parse_categories, parse_listing
from hisba_crawler.sites.books_toscrape.raw import RawBook
from tests.conftest import read_fixture

PAGE_URL = "https://books.toscrape.com/catalogue/category/books/travel_2/index.html"


def test_parse_categories_resolves_absolute_urls() -> None:
    categories = parse_categories(read_fixture("books_toscrape_category.html"), PAGE_URL)

    assert [c.name for c in categories] == ["Travel", "Mystery"]
    assert categories[1].url == (
        "https://books.toscrape.com/catalogue/category/books/mystery_3/index.html"
    )


def test_parse_listing_extracts_books_and_next_page() -> None:
    page = parse_listing(read_fixture("books_toscrape_category.html"), PAGE_URL, "Travel")

    assert page.next_page_url == (
        "https://books.toscrape.com/catalogue/category/books/travel_2/page-2.html"
    )
    assert len(page.books) == 2
    first = page.books[0]
    assert first.url == "https://books.toscrape.com/catalogue/its-only-the-himalayas_981/index.html"
    assert first.title == "It's Only the Himalayas"
    assert first.price_text == "£45.17"
    assert first.category == "Travel"
    assert first.image_url is not None
    assert first.image_url.startswith("https://books.toscrape.com/media/")


def test_mapper_produces_unified_dto(scraped_at: datetime) -> None:
    raw = parse_listing(read_fixture("books_toscrape_category.html"), PAGE_URL, "Travel").books

    first, second = (BooksToScrapeMapper().to_dto(r, scraped_at=scraped_at) for r in raw)

    assert first.site == "books_toscrape"
    assert first.external_id == "981"
    assert first.price == Decimal("45.17")
    assert first.currency == "GBP"
    assert first.availability is Availability.IN_STOCK
    assert first.attributes == {"rating": "2"}
    assert first.scraped_at == scraped_at

    assert second.name == "Full Moon over Noah’s Ark"  # noqa: RUF001 - title attr, not truncated text
    assert second.availability is Availability.OUT_OF_STOCK


def test_mapper_rejects_url_without_id(scraped_at: datetime) -> None:
    raw = RawBook(
        url="https://books.toscrape.com/catalogue/unknown/index.html",
        title="X", price_text="£1.00", availability_text=None,
        image_url=None, rating_class=None, category=None,
    )  # fmt: skip
    with pytest.raises(MappingError):
        BooksToScrapeMapper().to_dto(raw, scraped_at=scraped_at)
