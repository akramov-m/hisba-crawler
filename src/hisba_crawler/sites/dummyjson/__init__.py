"""dummyjson.com - a public test API. Reference adapter for JSON/API sites."""

from typing import Any

from hisba_crawler.sites.base import SiteSpec
from hisba_crawler.sites.dummyjson.crawler import BASE_URL, DummyJsonCrawler
from hisba_crawler.sites.dummyjson.mapper import SITE, DummyJsonMapper

SPEC: SiteSpec[dict[str, Any]] = SiteSpec(
    name=SITE,
    title="DummyJSON",
    base_url=BASE_URL,
    crawler=DummyJsonCrawler,
    mapper=DummyJsonMapper(),
    requests_per_second=2.0,
    demo=True,
)
