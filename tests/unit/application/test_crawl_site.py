from hisba_crawler.application.crawl_site import CrawlSite
from hisba_crawler.domain.crawl import CrawlStatus
from tests.conftest import SCRAPED_AT
from tests.fakes import (
    IdMapper,
    InMemoryCrawlRuns,
    InMemoryPublisher,
    InMemoryRepository,
    ListCrawler,
)


def build(
    repo: InMemoryRepository | None = None,
    publisher: InMemoryPublisher | None = None,
    runs: InMemoryCrawlRuns | None = None,
    batch_size: int = 2,
) -> CrawlSite:
    return CrawlSite(
        repo or InMemoryRepository(),
        publisher,
        runs or InMemoryCrawlRuns(),
        batch_size=batch_size,
        clock=lambda: SCRAPED_AT,
    )


async def test_saves_in_batches_then_publishes_and_counts_failures() -> None:
    repo, runs = InMemoryRepository(), InMemoryCrawlRuns()
    publisher = InMemoryPublisher(repo)

    report = await build(repo, publisher, runs).execute(
        "test", ListCrawler(["1", "bad", "2", "3"]), IdMapper()
    )

    assert [[p.external_id for p in b] for b in repo.batches] == [["1", "2"], ["3"]]
    assert [p.external_id for p in publisher.published] == ["1", "2", "3"]
    assert all(p.scraped_at == SCRAPED_AT for p in repo.saved)
    assert (report.fetched, report.saved, report.published, report.failed) == (4, 3, 3, 1)
    assert report.status is CrawlStatus.SUCCESS
    assert publisher.calls == 2  # one relay per saved batch
    assert runs.finished[1] is report


async def test_works_without_kafka() -> None:
    repo = InMemoryRepository()

    report = await build(repo, publisher=None).execute("test", ListCrawler(["1"]), IdMapper())

    assert (report.saved, report.published) == (1, 0)
    assert report.ok


async def test_crawler_error_is_recorded_and_saved_batches_are_kept() -> None:
    repo, runs = InMemoryRepository(), InMemoryCrawlRuns()

    report = await build(repo, runs=runs).execute(
        "test", ListCrawler(["1", "2", "3"], fail_after=2), IdMapper()
    )

    assert report.saved == 2
    assert report.error == "ConnectionError: site went down"
    assert report.status is CrawlStatus.FAILED
    assert runs.finished[1].finished_at is not None


async def test_database_error_fails_the_run_without_publishing() -> None:
    repo = InMemoryRepository(fail=True)
    publisher = InMemoryPublisher(repo)

    report = await build(repo, publisher).execute("test", ListCrawler(["1"]), IdMapper())

    assert report.error == "ConnectionError: db down"
    assert publisher.published == []


async def test_empty_crawl_is_failed() -> None:
    report = await build().execute("test", ListCrawler([]), IdMapper())

    assert report.error is None
    assert report.status is CrawlStatus.FAILED


async def test_kafka_outage_keeps_the_prices_queued_and_does_not_fail_the_crawl() -> None:
    repo = InMemoryRepository()
    publisher = InMemoryPublisher(repo, down=True)

    report = await build(repo, publisher).execute("test", ListCrawler(["1", "2", "3"]), IdMapper())

    assert report.error is None and report.ok
    assert (report.saved, report.published) == (3, 0)
    assert [p.external_id for p in repo.outbox] == ["1", "2", "3"]  # nothing lost

    publisher.down = False  # broker is back: the retry delivers the whole backlog
    assert await publisher.relay() == 3
    assert [p.external_id for p in publisher.published] == ["1", "2", "3"]
    assert repo.outbox == []
