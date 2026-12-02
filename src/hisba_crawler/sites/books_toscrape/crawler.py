from collections.abc import AsyncIterator

from hisba_crawler.sites.base import SiteCrawler
from hisba_crawler.sites.books_toscrape.parser import parse_categories, parse_listing
from hisba_crawler.sites.books_toscrape.raw import RawBook

BASE_URL = "https://books.toscrape.com/"


class BooksToScrapeCrawler(SiteCrawler[RawBook]):
    """Walks every category and follows its pagination."""

    async def crawl(self) -> AsyncIterator[RawBook]:
        index_url = f"{BASE_URL}index.html"
        categories = parse_categories(await self._fetcher.get_text(index_url), index_url)

        for category in categories:
            page_url: str | None = category.url
            while page_url:
                page = parse_listing(
                    await self._fetcher.get_text(page_url), page_url, category.name
                )
                for book in page.books:
                    yield book
                page_url = page.next_page_url
