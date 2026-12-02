"""books.toscrape.com - a public scraping sandbox. Reference adapter for HTML sites."""

from hisba_crawler.sites.base import SiteSpec
from hisba_crawler.sites.books_toscrape.crawler import BASE_URL, BooksToScrapeCrawler
from hisba_crawler.sites.books_toscrape.mapper import SITE, BooksToScrapeMapper
from hisba_crawler.sites.books_toscrape.raw import RawBook

SPEC: SiteSpec[RawBook] = SiteSpec(
    name=SITE,
    title="Books to Scrape",
    base_url=BASE_URL,
    crawler=BooksToScrapeCrawler,
    mapper=BooksToScrapeMapper(),
    requests_per_second=2.0,
    demo=True,
)
