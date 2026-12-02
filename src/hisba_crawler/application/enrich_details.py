"""Fill model/brand (and the brand image) from product pages, fetched only when needed."""

import logging
import zlib
from collections.abc import Sequence
from datetime import datetime, timedelta

from hisba_crawler.domain.crawl import CrawlReport
from hisba_crawler.domain.details import ProductDetails
from hisba_crawler.domain.ports import ProductRepository
from hisba_crawler.domain.product import ProductDTO
from hisba_crawler.sites.base import DetailFetcher

logger = logging.getLogger(__name__)


class DetailsEnricher:
    """Per-run helper of ``CrawlSite``.

    For each product the listing left without a model:
    * details stored and fresh  -> reuse them (no request). "Fresh" means younger than
                                   ``max_age`` plus a per-product share of ``refresh_spread``,
                                   so products fetched on the same day go stale on different
                                   days instead of all at once;
    * missing or stale          -> fetch the product page; on failure fall back to the
                                   stale details, if any.
    After ``max_consecutive_failures`` failures in a row it stops fetching for the rest
    of the run, so a blocked endpoint cannot turn a 15-minute crawl into hours of retries.
    """

    def __init__(
        self,
        site: str,
        fetcher: DetailFetcher,
        repository: ProductRepository,
        report: CrawlReport,
        *,
        max_age: timedelta,
        refresh_spread: timedelta,
        max_consecutive_failures: int,
    ) -> None:
        self._site = site
        self._fetcher = fetcher
        self._repository = repository
        self._report = report
        self._fresh_since = report.started_at - max_age
        self._refresh_spread = refresh_spread
        self._max_failures = max_consecutive_failures
        self._failures_in_row = 0
        self._fetched_ids: list[str] = []

    @property
    def gave_up(self) -> bool:
        return self._failures_in_row >= self._max_failures

    async def enrich(self, batch: Sequence[ProductDTO]) -> list[ProductDTO]:
        need = [p for p in batch if p.model is None]
        if not need:
            return list(batch)
        stored = await self._repository.find_details(self._site, [p.external_id for p in need])

        result: list[ProductDTO] = []
        for product in batch:
            if product.model is not None:
                result.append(product)
                continue
            known = stored.get(product.external_id)
            if known is not None and self._is_fresh(product, known.fetched_at):
                result.append(_apply(product, known.details))
                continue
            details = await self._fetch(product)
            if details is None and known is not None:
                details = known.details
            result.append(_apply(product, details) if details else product)
        return result

    def _is_fresh(self, product: ProductDTO, fetched_at: datetime) -> bool:
        return fetched_at >= self._fresh_since - spread_offset(product.key, self._refresh_spread)

    async def mark_fetched(self, at: datetime) -> None:
        """Call after the batch is saved: the rows must exist to be marked."""
        if self._fetched_ids:
            ids, self._fetched_ids = self._fetched_ids, []
            await self._repository.mark_details_fetched(self._site, ids, at)

    async def _fetch(self, product: ProductDTO) -> ProductDetails | None:
        if self.gave_up:
            return None
        try:
            details = await self._fetcher.fetch(product)
        except Exception as exc:  # one bad product page must not abort the site
            self._report.details_failed += 1
            self._failures_in_row += 1
            logger.warning(
                "details failed site=%s id=%s error=%s: %s",
                self._site, product.external_id, type(exc).__name__, exc,
            )  # fmt: skip
            if self.gave_up:
                logger.error(
                    "details disabled for the rest of the run site=%s failures_in_row=%d",
                    self._site, self._failures_in_row,
                )  # fmt: skip
            return None
        self._failures_in_row = 0
        self._report.details_fetched += 1
        self._fetched_ids.append(product.external_id)
        return details


def spread_offset(key: str, spread: timedelta) -> timedelta:
    """Stable share of ``spread`` for this product, in ``[0, spread)``.

    crc32, not hash(): Python randomises hash() per process, and the offset must be the same
    on every crawl.
    """
    return spread * (zlib.crc32(key.encode()) / 2**32)


def _apply(product: ProductDTO, details: ProductDetails) -> ProductDTO:
    # Values the listing already had win over the product page.
    return product.model_copy(
        update={
            "model": product.model or details.model,
            "brand": product.brand or details.brand,
            "brand_image_url": product.brand_image_url or details.brand_image_url,
        }
    )
