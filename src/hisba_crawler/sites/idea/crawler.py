import logging
from collections.abc import AsyncIterator
from typing import Any

from hisba_crawler.sites.base import SiteCrawler

logger = logging.getLogger(__name__)

BASE_URL = "https://idea.uz/"
PRODUCTS_URL = "https://api.idea.uz/api/v2/products"
BRANDS_URL = "https://api.idea.uz/api/v2/brands"
PAGE_SIZE = 100  # the API's maximum; larger values silently fall back to 36
MAX_PASSES = 3


class IdeaCrawler(SiteCrawler[dict[str, Any]]):
    """Pages through the whole catalog (~19 requests per pass).

    The API sorts by price and the order is unstable on ties, so items can shift between
    pages, and its category list is incomplete, so walking categories is not an option.
    Instead the pass is repeated (cheap) while it still finds new products and fewer than
    ``meta.total`` have been seen. ``meta.total`` also counts products listed twice
    (live: 1 872 rows, 1 846 distinct), so it is an upper bound, not a target.
    """

    async def crawl(self) -> AsyncIterator[dict[str, Any]]:
        brand_images = await self._brand_images()
        seen: set[int] = set()
        total = 0
        for attempt in range(1, MAX_PASSES + 1):
            seen_before = len(seen)
            page = 1
            while True:
                body = await self._fetcher.get_json(
                    PRODUCTS_URL, params={"quantity": PAGE_SIZE, "page": page}
                )
                items: list[dict[str, Any]] = body.get("data") or []
                meta = body.get("meta") or {}
                total = int(meta.get("total") or 0)
                for item in items:
                    item_id = item.get("id")
                    if not isinstance(item_id, int) or item_id in seen:
                        continue
                    seen.add(item_id)
                    brand_id = item.get("brand_id")
                    brand_img = brand_images.get(brand_id) if isinstance(brand_id, int) else None
                    yield item | {"brand_img": brand_img}
                if not items or page >= int(meta.get("last_page") or 0):
                    break
                page += 1
            if len(seen) >= total or (attempt > 1 and len(seen) == seen_before):
                logger.info("idea passes=%d seen=%d total=%d", attempt, len(seen), total)
                return
            logger.info("idea pass=%d seen=%d total=%d, repeating", attempt, len(seen), total)
        logger.warning(
            "idea still finding new products after %d passes seen=%d total=%d",
            MAX_PASSES, len(seen), total,
        )  # fmt: skip

    async def _brand_images(self) -> dict[int, str]:
        """brand_id -> logo URL (~7 requests). Without it products still get crawled."""
        images: dict[int, str] = {}
        page = 1
        try:
            while True:
                body = await self._fetcher.get_json(BRANDS_URL, params={"page": page})
                for brand in body.get("data") or []:
                    if isinstance(brand.get("id"), int) and brand.get("img"):
                        images[brand["id"]] = brand["img"]
                if page >= int((body.get("meta") or {}).get("last_page") or 0):
                    break
                page += 1
        except Exception as exc:  # brand logos are optional; never fail the crawl over them
            logger.warning("idea brands failed error=%s: %s", type(exc).__name__, exc)
        logger.info("idea brands with image=%d", len(images))
        return images
