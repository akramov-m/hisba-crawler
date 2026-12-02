from collections.abc import AsyncIterator
from typing import Any

from hisba_crawler.sites.base import SiteCrawler

BASE_URL = "https://dummyjson.com/"
PAGE_SIZE = 100


class DummyJsonCrawler(SiteCrawler[dict[str, Any]]):
    """Offset-paginated JSON API. Yields raw dicts; validation happens in the mapper
    so a single malformed item is counted as a failure instead of aborting the page."""

    async def crawl(self) -> AsyncIterator[dict[str, Any]]:
        skip = 0
        while True:
            page = await self._fetcher.get_json(
                f"{BASE_URL}products", params={"limit": PAGE_SIZE, "skip": skip}
            )
            items: list[dict[str, Any]] = page.get("products", [])
            for item in items:
                yield item

            skip += len(items)
            if not items or skip >= int(page.get("total", 0)):
                return
