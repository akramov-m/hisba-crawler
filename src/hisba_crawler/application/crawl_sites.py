"""Use case: crawl several sites concurrently, never the same site twice at once.

Shared by the scheduler, the HTTP API and the CLI, so they all respect the same
concurrency limit and "already running" guard.
"""

import asyncio
import logging
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager
from typing import Any

from hisba_crawler.application.crawl_site import CrawlSite
from hisba_crawler.domain.crawl import CrawlReport
from hisba_crawler.sites.base import Fetcher, SiteSpec

logger = logging.getLogger(__name__)

FetcherFactory = Callable[[SiteSpec[Any]], AbstractAsyncContextManager[Fetcher]]


class SitesBusyError(RuntimeError):
    def __init__(self, sites: Sequence[str]) -> None:
        super().__init__(f"already running: {', '.join(sites)}")
        self.sites = list(sites)


class CrawlSites:
    def __init__(
        self, crawl_site: CrawlSite, fetcher_factory: FetcherFactory, *, max_concurrent: int
    ) -> None:
        self._crawl_site = crawl_site
        self._fetcher_factory = fetcher_factory
        self._limit = asyncio.Semaphore(max_concurrent)
        self._running: set[str] = set()
        self._tasks: set[asyncio.Task[list[CrawlReport]]] = set()

    @property
    def running(self) -> frozenset[str]:
        return frozenset(self._running)

    async def run(
        self, specs: Sequence[SiteSpec[Any]], *, skip_busy: bool = False
    ) -> list[CrawlReport]:
        """Crawl and wait for the result (CLI, scheduler)."""
        return await self._run_reserved(self._reserve(specs, skip_busy=skip_busy))

    def launch(self, specs: Sequence[SiteSpec[Any]]) -> list[str]:
        """Start crawling in the background and return immediately (HTTP API).

        Raises SitesBusyError synchronously, so the caller can answer 409.
        """
        reserved = self._reserve(specs, skip_busy=False)
        task = asyncio.create_task(self._run_reserved(reserved))
        self._tasks.add(task)
        task.add_done_callback(self._on_background_done)
        return [spec.name for spec in reserved]

    async def aclose(self) -> None:
        """Cancel background crawls (on shutdown)."""
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def _reserve(self, specs: Sequence[SiteSpec[Any]], *, skip_busy: bool) -> list[SiteSpec[Any]]:
        # Synchronous on purpose: no await between the check and the update, so no race.
        busy = [spec.name for spec in specs if spec.name in self._running]
        if busy and not skip_busy:
            raise SitesBusyError(busy)
        if busy:
            logger.warning("skipping sites that are already running: %s", ", ".join(busy))
        free = [spec for spec in specs if spec.name not in self._running]
        self._running.update(spec.name for spec in free)
        return free

    async def _run_reserved(self, specs: Sequence[SiteSpec[Any]]) -> list[CrawlReport]:
        try:
            return list(await asyncio.gather(*(self._run_one(spec) for spec in specs)))
        finally:
            self._running.difference_update(spec.name for spec in specs)

    async def _run_one(self, spec: SiteSpec[Any]) -> CrawlReport:
        try:
            async with self._limit, self._fetcher_factory(spec) as fetcher:
                details = spec.details(fetcher) if spec.details is not None else None
                return await self._crawl_site.execute(
                    spec.name, spec.crawler(fetcher), spec.mapper, details
                )
        finally:
            self._running.discard(spec.name)

    def _on_background_done(self, task: asyncio.Task[list[CrawlReport]]) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and (exc := task.exception()) is not None:
            logger.error("background crawl crashed", exc_info=exc)
