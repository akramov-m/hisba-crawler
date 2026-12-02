import logging
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from typing import Any

from hisba_crawler.sites.alifshop.raw import AlifListing
from hisba_crawler.sites.base import SiteCrawler

logger = logging.getLogger(__name__)

BASE_URL = "https://alifshop.uz/"
API_URL = "https://gw.alifshop.uz/web/"
CATEGORY_TREE_URL = f"{API_URL}catalog/categories/tree"
OFFERS_URL = f"{API_URL}client/categories/offers"


@dataclass(frozen=True, slots=True)
class Category:
    slug: str
    name: str


def leaf_categories(tree: list[dict[str, Any]]) -> list[Category]:
    """Leaf categories of the catalog tree. Leaves partition the catalog, so walking them
    lists every offer once and gives each one its most specific category."""

    def walk(node: dict[str, Any]) -> Iterator[Category]:
        children = node.get("children") or []
        if not children:
            yield Category(slug=node["slug"], name=node.get("name_uz") or node["name"])
        for child in children:
            yield from walk(child)

    return [leaf for node in tree for leaf in walk(node)]


class AlifShopCrawler(SiteCrawler[AlifListing]):
    """Walks every leaf category of the internal JSON API page by page (24 per page)."""

    async def crawl(self) -> AsyncIterator[AlifListing]:
        tree = await self._fetcher.get_json(CATEGORY_TREE_URL)
        categories = leaf_categories(tree["data"])
        logger.info("alifshop categories=%d", len(categories))

        # An offer can show up twice when the listing shifts between pages during the crawl.
        seen: set[str] = set()
        for category in categories:
            page = 1
            while True:
                body = await self._fetcher.get_json(
                    OFFERS_URL, params={"category": category.slug, "page": page}
                )
                offers: list[dict[str, Any]] = body.get("data") or []
                for offer in offers:
                    offer_id = str(offer.get("moderated_offer_id") or offer.get("offer_id"))
                    if offer_id in seen:
                        continue
                    seen.add(offer_id)
                    yield AlifListing(
                        category=category.name, category_slug=category.slug, offer=offer
                    )

                last_page = int((body.get("meta") or {}).get("last_page") or 0)
                if not offers or page >= last_page:
                    break
                page += 1
