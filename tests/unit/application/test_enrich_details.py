from datetime import timedelta

import pytest

from hisba_crawler.application.crawl_site import CrawlSite
from hisba_crawler.application.enrich_details import spread_offset
from hisba_crawler.domain.details import ProductDetails, StoredDetails
from hisba_crawler.domain.product import ProductDTO
from hisba_crawler.sites.base import ProductMapper
from tests.conftest import SCRAPED_AT, make_product
from tests.fakes import (
    FakeDetails,
    IdMapper,
    InMemoryCrawlRuns,
    InMemoryPublisher,
    InMemoryRepository,
    ListCrawler,
)


def build(
    repo: InMemoryRepository,
    publisher: InMemoryPublisher | None = None,
    spread_days: int = 0,
) -> CrawlSite:
    return CrawlSite(
        repo,
        publisher,
        InMemoryCrawlRuns(),
        batch_size=2,
        details_max_age=timedelta(days=30),
        details_refresh_spread=timedelta(days=spread_days),
        details_max_consecutive_failures=3,
        clock=lambda: SCRAPED_AT,
    )


def stored(model: str, age_days: int) -> StoredDetails:
    return StoredDetails(ProductDetails(model, "Old"), SCRAPED_AT - timedelta(days=age_days))


async def test_new_products_get_details_and_are_marked() -> None:
    repo, details = InMemoryRepository(), FakeDetails()
    publisher = InMemoryPublisher(repo)

    report = await build(repo, publisher).execute(
        "test", ListCrawler(["1", "2", "3"]), IdMapper(), details
    )

    assert details.calls == ["1", "2", "3"]
    assert [(p.model, p.brand) for p in publisher.published] == [
        ("model-1", "Brand"), ("model-2", "Brand"), ("model-3", "Brand"),
    ]  # fmt: skip
    assert repo.details["test", "1"] == StoredDetails(
        ProductDetails("model-1", "Brand"), SCRAPED_AT
    )
    assert (report.details_fetched, report.details_failed) == (3, 0)


async def test_fresh_details_are_reused_without_a_request() -> None:
    repo, details = InMemoryRepository(), FakeDetails()
    repo.details["test", "1"] = stored("S24", age_days=29)

    await build(repo).execute("test", ListCrawler(["1"]), IdMapper(), details)

    assert details.calls == []
    assert (repo.saved[0].model, repo.saved[0].brand) == ("S24", "Old")


async def test_stale_details_are_refetched() -> None:
    repo, details = InMemoryRepository(), FakeDetails()
    repo.details["test", "1"] = stored("S24", age_days=31)

    await build(repo).execute("test", ListCrawler(["1"]), IdMapper(), details)

    assert details.calls == ["1"]
    assert repo.saved[0].model == "model-1"


async def test_failed_refetch_falls_back_to_stale_details() -> None:
    repo, details = InMemoryRepository(), FakeDetails(failing={"1"})
    repo.details["test", "1"] = stored("S24", age_days=31)

    report = await build(repo).execute("test", ListCrawler(["1", "2"]), IdMapper(), details)

    assert [p.model for p in repo.saved] == ["S24", "model-2"]
    assert report.details_failed == 1
    assert report.ok  # a product page failing never fails the listing crawl
    # Not marked, so it is retried on the next crawl.
    assert repo.details["test", "1"].fetched_at < SCRAPED_AT


async def test_stops_fetching_after_too_many_failures_in_a_row() -> None:
    repo, details = InMemoryRepository(), FakeDetails(failing={"1", "2", "3", "4", "5"})

    report = await build(repo).execute(
        "test", ListCrawler(["1", "2", "3", "4", "5"]), IdMapper(), details
    )

    assert details.calls == ["1", "2", "3"]
    assert report.saved == 5
    assert all(p.model is None for p in repo.saved)


class ModelMapper(ProductMapper[str]):
    def to_dto(self, raw: str, *, scraped_at: object) -> ProductDTO:
        return make_product(external_id=raw, model="From listing", scraped_at=SCRAPED_AT)


async def test_model_from_the_listing_needs_no_details() -> None:
    repo, details = InMemoryRepository(), FakeDetails()

    await build(repo).execute("test", ListCrawler(["1"]), ModelMapper(), details)

    assert details.calls == []
    assert repo.saved[0].model == "From listing"


async def test_without_a_detail_fetcher_nothing_changes() -> None:
    repo = InMemoryRepository()

    await build(repo).execute("test", ListCrawler(["1"]), IdMapper())

    assert repo.saved[0].model is None
    assert repo.details == {}


def test_spread_offset_is_stable_and_within_range() -> None:
    spread = timedelta(days=10)
    offsets = [spread_offset(f"alifshop:{i}", spread) for i in range(1000)]

    assert offsets == [spread_offset(f"alifshop:{i}", spread) for i in range(1000)]
    assert all(timedelta(0) <= o < spread for o in offsets)
    # Products fetched on the same day go stale on different days, not all at once.
    assert len({o.days for o in offsets}) == 10


@pytest.mark.parametrize("extra_days", [0, 1])
async def test_spread_delays_staleness_per_product(extra_days: int) -> None:
    repo, details = InMemoryRepository(), FakeDetails()
    offset = spread_offset("test:1", timedelta(days=10))
    age = timedelta(days=30) + offset + timedelta(days=extra_days) - timedelta(hours=1)
    repo.details["test", "1"] = StoredDetails(ProductDetails("S24"), SCRAPED_AT - age)

    await build(repo, spread_days=10).execute("test", ListCrawler(["1"]), IdMapper(), details)

    # Just inside its personal window: reused; a day past it: refetched.
    assert details.calls == ([] if extra_days == 0 else ["1"])
