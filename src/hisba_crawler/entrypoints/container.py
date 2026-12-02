"""Composition root: the only place that wires concrete infrastructure to use cases."""

import logging
from datetime import timedelta
from typing import Any

from hisba_crawler.application.crawl_site import CrawlSite
from hisba_crawler.application.crawl_sites import CrawlSites
from hisba_crawler.config import Settings
from hisba_crawler.infrastructure.db.crawl_runs import PostgresCrawlRunRepository
from hisba_crawler.infrastructure.db.queries import ReadQueries
from hisba_crawler.infrastructure.db.repository import PostgresProductRepository
from hisba_crawler.infrastructure.db.session import create_engine, create_session_factory
from hisba_crawler.infrastructure.http import HttpClient
from hisba_crawler.infrastructure.kafka.producer import KafkaEventSink
from hisba_crawler.infrastructure.outbox.encoder import ProductEventEncoder
from hisba_crawler.infrastructure.outbox.relay import PostgresOutboxRelay, RelaySettings
from hisba_crawler.sites.base import SiteSpec
from hisba_crawler.sites.registry import SITES

logger = logging.getLogger(__name__)


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        force=True,
    )
    for noisy in ("httpx", "aiokafka", "apscheduler"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


class Container:
    """Owns long-lived resources (DB engine, Kafka producer). Use ``start``/``stop``."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._engine = create_engine(settings.database)
        session_factory = create_session_factory(self._engine)

        sites = {code: spec.info for code, spec in SITES.items()}
        self._sink = KafkaEventSink(settings.kafka) if settings.kafka.enabled else None
        self.relay = (
            PostgresOutboxRelay(
                session_factory,
                self._sink,
                RelaySettings(
                    batch_size=settings.outbox.batch_size,
                    base_backoff=timedelta(seconds=settings.outbox.base_backoff_seconds),
                    max_backoff=timedelta(seconds=settings.outbox.max_backoff_seconds),
                    retention=timedelta(days=settings.outbox.retention_days),
                ),
            )
            if self._sink is not None
            else None
        )
        self.queries = ReadQueries(session_factory)
        self.crawler = CrawlSites(
            CrawlSite(
                PostgresProductRepository(
                    session_factory, ProductEventEncoder(sites) if self._sink else None
                ),
                self.relay,
                PostgresCrawlRunRepository(session_factory),
                batch_size=settings.crawl.batch_size,
                details_max_age=timedelta(days=settings.crawl.details_max_age_days),
                details_refresh_spread=timedelta(days=settings.crawl.details_refresh_spread_days),
                details_max_consecutive_failures=settings.crawl.details_max_consecutive_failures,
            ),
            fetcher_factory=self._http_client,
            max_concurrent=settings.crawl.max_concurrent_sites,
        )

    def _http_client(self, spec: SiteSpec[Any]) -> HttpClient:
        return HttpClient(
            base_url=spec.base_url,
            settings=self.settings.http,
            requests_per_second=spec.requests_per_second,
            headers=spec.headers,
        )

    async def start(self) -> None:
        if self.relay is None:
            return
        # Deliver what an earlier run (or an outage) left queued. A broker that is down now
        # must not stop the service: the messages stay queued and the periodic job retries.
        try:
            await self.relay.relay()
        except Exception:
            logger.exception("outbox: initial delivery failed, will retry")

    async def stop(self) -> None:
        try:
            await self.crawler.aclose()
            if self.relay is not None:
                try:
                    await self.relay.relay()
                except Exception:
                    logger.exception("outbox: final delivery failed, messages stay queued")
        finally:
            if self._sink is not None:
                await self._sink.stop()
            await self._engine.dispose()
