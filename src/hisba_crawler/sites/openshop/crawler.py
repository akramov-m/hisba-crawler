import logging
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from typing import Any

from hisba_crawler.sites.base import SiteCrawler
from hisba_crawler.sites.openshop.raw import OpenshopListing

logger = logging.getLogger(__name__)

BASE_URL = "https://openshop.uz/"
API_URL = "https://web.openshop.uz/api/v1/shop/"
TREE_URL = f"{API_URL}category/categories_tree"
PRODUCTS_URL = f"{API_URL}product/get_products"
PAGE_SIZE = 48  # the API's maximum
# Past page 50 the API silently returns page 50 again, so one query can list at most this many.
MAX_LISTABLE = PAGE_SIZE * 50
# The filter parameter for each depth of the category tree.
_LEVEL_PARAMS = ("category_id", "subcategory_id", "subsubcategory_id")


@dataclass(frozen=True, slots=True)
class Query:
    param: str
    id: int
    name: str


def plan_queries(tree: list[dict[str, Any]], depth: int = 0) -> Iterator[Query]:
    """One query per top category, split into children when it is too big to list."""
    for node in tree:
        children = node.get("subcategories") or []
        count = int(node.get("products_count") or 0)
        if count > MAX_LISTABLE and children and depth + 1 < len(_LEVEL_PARAMS):
            yield from plan_queries(children, depth + 1)
        else:
            yield Query(param=_LEVEL_PARAMS[depth], id=int(node["id"]), name=node["name"])


def category_names(tree: list[dict[str, Any]]) -> tuple[dict[int, str], dict[int, str]]:
    """Names of top categories and of their subcategories, by id.

    The third level is mostly brands ("Samsung", "Tecno"), so it is not used as a category.
    """
    top: dict[int, str] = {}
    sub: dict[int, str] = {}
    for node in tree:
        top[int(node["id"])] = node["name"]
        for child in node.get("subcategories") or []:
            sub[int(child["id"])] = child["name"]
    return top, sub


class OpenshopCrawler(SiteCrawler[OpenshopListing]):
    """Walks the catalog per top category (~140 POST requests, ~1 MB each)."""

    async def crawl(self) -> AsyncIterator[OpenshopListing]:
        tree: list[dict[str, Any]] = (await self._fetcher.post_json(TREE_URL))["data"]
        top_names, sub_names = category_names(tree)
        queries = list(plan_queries(tree))
        logger.info("openshop queries=%d", len(queries))

        seen: set[int] = set()
        for query in queries:
            page = 1
            while True:
                body = await self._fetcher.post_json(
                    PRODUCTS_URL,
                    params={
                        query.param: query.id,
                        "page": page,
                        "per_page": PAGE_SIZE,
                        "sort_by": "latest",
                    },
                )
                meta = body.get("meta") or {}
                if int(meta.get("current_page") or page) != page:
                    logger.warning(
                        "openshop page cap hit %s=%d page=%d", query.param, query.id, page
                    )
                    break
                products: list[dict[str, Any]] = body.get("data") or []
                for product in products:
                    product_id = product.get("id")
                    if not isinstance(product_id, int) or product_id in seen:
                        continue
                    seen.add(product_id)
                    yield OpenshopListing(
                        category=top_names.get(product.get("category_id") or -1),
                        subcategory=sub_names.get(product.get("subcategory_id") or -1),
                        product=product,
                    )
                if not products or page >= int(meta.get("last_page") or 0):
                    break
                page += 1
