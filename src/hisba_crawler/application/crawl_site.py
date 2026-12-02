"""Use case: crawl one site -> map raw items -> save to our DB -> publish to Kafka."""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from pydantic import ValidationError

from hisba_crawler.application.enrich_details import DetailsEnricher
from hisba_crawler.domain.crawl import CrawlReport
from hisba_crawler.domain.errors import MappingError
from hisba_crawler.domain.instant import now
from hisba_crawler.domain.ports import CrawlRunRepository, ProductPublisher, ProductRepository
from hisba_crawler.domain.product import ProductDTO
from hisba_crawler.sites.base import DetailFetcher, ProductMapper, SiteCrawler

logger = logging.getLogger(__name__)


class CrawlSite:
    def __init__(
        self,
        repository: ProductRepository,
        publisher: ProductPublisher | None,
        runs: CrawlRunRepository,
        *,
        batch_size: int = 200,
        details_max_age: timedelta = timedelta(days=30),
        details_refresh_spread: timedelta = timedelta(days=10),
        details_max_consecutive_failures: int = 20,
        clock: Callable[[], datetime] = now,
    ) -> None:
        self._repository = repository
        self._publisher = publisher
        self._runs = runs
        self._batch_size = batch_size
        self._details_max_age = details_max_age
        self._details_refresh_spread = details_refresh_spread
        self._details_max_failures = details_max_consecutive_failures
        self._clock = clock

    async def execute[RawT](
        self,
        site: str,
        crawler: SiteCrawler[RawT],
        mapper: ProductMapper[RawT],
        details: DetailFetcher | None = None,
    ) -> CrawlReport:
        # One timestamp per run: every product of this crawl carries the same scraped_at.
        # hisba-main uses it as the price-history date, so it must be stable within a run.
        report = CrawlReport(site=site, started_at=self._clock())
        run_id = await self._runs.start(report)
        logger.info("crawl started site=%s run_id=%d", site, run_id)
        enricher = (
            DetailsEnricher(
                site,
                details,
                self._repository,
                report,
                max_age=self._details_max_age,
                refresh_spread=self._details_refresh_spread,
                max_consecutive_failures=self._details_max_failures,
            )
            if details is not None
            else None
        )

        batch: list[ProductDTO] = []
        try:
            async for raw in crawler.crawl():
                report.fetched += 1
                try:
                    batch.append(mapper.to_dto(raw, scraped_at=report.started_at))
                except (MappingError, ValidationError) as exc:
                    report.failed += 1
                    logger.warning("mapping failed site=%s error=%s raw=%r", site, exc, raw)
                    continue
                if len(batch) >= self._batch_size:
                    await self._store(batch, report, enricher)
                    batch = []
            await self._store(batch, report, enricher)
            if self._publisher is not None:
                await self._publisher.flush()
        except Exception as exc:
            report.error = f"{type(exc).__name__}: {exc}"
            logger.exception("crawl aborted site=%s", site)
        finally:
            report.finished_at = self._clock()
            await self._runs.finish(run_id, report)

        log = logger.info if report.ok else logger.error
        log(
            "crawl finished site=%s status=%s fetched=%d saved=%d published=%d failed=%d "
            "details_fetched=%d details_failed=%d",
            site, report.status, report.fetched, report.saved, report.published, report.failed,
            report.details_fetched, report.details_failed,
        )  # fmt: skip
        return report

    async def _store(
        self, batch: list[ProductDTO], report: CrawlReport, enricher: DetailsEnricher | None
    ) -> None:
        """Our DB is the source of truth, so save first; publish only what was saved."""
        if not batch:
            return
        if enricher is not None:
            batch = await enricher.enrich(batch)
        await self._repository.save_batch(batch)
        if enricher is not None:
            await enricher.mark_fetched(report.started_at)
        report.saved += len(batch)
        if self._publisher is None:  # Kafka disabled
            return
        for product in batch:
            await self._publisher.publish(product)
        report.published += len(batch)
