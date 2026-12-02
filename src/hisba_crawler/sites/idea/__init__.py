"""idea.uz - electronics store; read through its public JSON API (api.idea.uz/api/v2).

robots.txt (checked 2026-11-27): api.idea.uz has no rules; idea.uz itself only closes
query-string URLs and search. The frontend shows "Too many requests", so stay slow.
"""

from typing import Any

from hisba_crawler.sites.base import SiteSpec
from hisba_crawler.sites.idea.crawler import BASE_URL, IdeaCrawler
from hisba_crawler.sites.idea.mapper import SITE, IdeaMapper

SPEC: SiteSpec[dict[str, Any]] = SiteSpec(
    name=SITE,
    title="Idea",
    base_url=BASE_URL,
    crawler=IdeaCrawler,
    mapper=IdeaMapper(),
    requests_per_second=1.0,
    headers={"Accept": "application/json", "Accept-Language": "ru"},
    logo_url="https://idea.uz/images/logo.svg",
)
