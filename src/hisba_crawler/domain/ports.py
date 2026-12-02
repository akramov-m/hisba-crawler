"""Interfaces the application layer depends on. Infrastructure implements them."""

from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from typing import Protocol

from hisba_crawler.domain.crawl import CrawlReport
from hisba_crawler.domain.details import StoredDetails
from hisba_crawler.domain.product import ProductDTO


class ProductRepository(Protocol):
    async def save_batch(self, products: Sequence[ProductDTO]) -> None:
        """Idempotently upsert the current state of products (no history).

        When Kafka is enabled the same transaction also queues one message per product in the
        outbox, so a product is never saved without its message (and vice versa).
        """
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


class OutboxRelay(Protocol):
    """Delivers the Kafka messages the repository queued while saving (transactional outbox)."""

    async def relay(self) -> int:
        """Send every message that is due and return how many the broker acknowledged.

        Never raises because Kafka is down or rejects a message: such messages stay queued
        and are retried later, so a broker outage cannot lose a day's prices.
        """
        ...


class CrawlRunRepository(Protocol):
    async def start(self, report: CrawlReport) -> int:
        """Persist a new running crawl and return its id."""
        ...

    async def finish(self, run_id: int, report: CrawlReport) -> None: ...
