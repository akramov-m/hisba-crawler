"""Interfaces the application layer depends on. Infrastructure implements them."""

from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from typing import Protocol

from hisba_crawler.domain.crawl import CrawlReport
from hisba_crawler.domain.details import StoredDetails
from hisba_crawler.domain.product import ProductDTO


class ProductRepository(Protocol):
    async def save_batch(self, products: Sequence[ProductDTO]) -> None:
        """Idempotently upsert the current state of products (no history)."""
        ...

    async def find_details(
        self, site: str, external_ids: Collection[str]
    ) -> Mapping[str, StoredDetails]:
        """Details fetched earlier for these products, keyed by external_id."""
        ...

    async def mark_details_fetched(
        self, site: str, external_ids: Collection[str], at: datetime
    ) -> None:
        """Record that the details of these (already saved) products were fetched at ``at``."""
        ...


class ProductPublisher(Protocol):
    async def publish(self, product: ProductDTO) -> None: ...

    async def flush(self) -> None:
        """Block until every published product is acknowledged (raise on failure)."""
        ...


class CrawlRunRepository(Protocol):
    async def start(self, report: CrawlReport) -> int:
        """Persist a new running crawl and return its id."""
        ...

    async def finish(self, run_id: int, report: CrawlReport) -> None: ...
