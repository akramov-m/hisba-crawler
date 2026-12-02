import asyncio
from collections.abc import AsyncIterator
from typing import Any

import pytest

from hisba_crawler.application.crawl_site import CrawlSite
from hisba_crawler.application.crawl_sites import CrawlSites, SitesBusyError
from hisba_crawler.sites.base import SiteCrawler, SiteSpec
from tests.fakes import IdMapper, InMemoryCrawlRuns, InMemoryRepository, NullFetcher


class GatedCrawler(SiteCrawler[str]):
    """Yields one item, then waits until the test opens the gate."""

    gate: asyncio.Event

    async def crawl(self) -> AsyncIterator[str]:
        yield "1"
        await self.gate.wait()


def spec(name: str) -> SiteSpec[str]:
    return SiteSpec(
        name=name, title=name, base_url="https://x/", crawler=GatedCrawler, mapper=IdMapper()
    )


def coordinator() -> CrawlSites:
    use_case = CrawlSite(InMemoryRepository(), None, InMemoryCrawlRuns())
    return CrawlSites(use_case, fetcher_factory=lambda _: NullFetcher(), max_concurrent=2)


@pytest.fixture(autouse=True)
def closed_gate() -> None:
    GatedCrawler.gate = asyncio.Event()


async def test_same_site_cannot_run_twice() -> None:
    crawler = coordinator()

    assert crawler.launch([spec("a")]) == ["a"]
    assert crawler.running == {"a"}
    with pytest.raises(SitesBusyError) as err:
        crawler.launch([spec("a"), spec("b")])
    assert err.value.sites == ["a"]

    GatedCrawler.gate.set()
    await crawler.aclose()


async def test_run_skip_busy_crawls_only_free_sites() -> None:
    crawler = coordinator()
    crawler.launch([spec("a")])

    GatedCrawler.gate.set()
    reports = await crawler.run([spec("a"), spec("b")], skip_busy=True)

    assert [r.site for r in reports] == ["b"]
    await crawler.aclose()


async def test_running_set_is_cleared_after_completion() -> None:
    crawler = coordinator()
    GatedCrawler.gate.set()

    reports: list[Any] = await crawler.run([spec("a"), spec("b")])

    assert {r.site for r in reports} == {"a", "b"}
    assert all(r.ok for r in reports)
    assert crawler.running == frozenset()
