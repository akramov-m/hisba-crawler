"""In-memory test doubles for the domain ports."""

from collections.abc import AsyncIterator, Collection, Mapping, Sequence
from datetime import datetime
from typing import Any

from hisba_crawler.domain.crawl import CrawlReport
from hisba_crawler.domain.details import ProductDetails, StoredDetails
from hisba_crawler.domain.errors import MappingError
from hisba_crawler.domain.product import ProductDTO
from hisba_crawler.sites.base import DetailFetcher, ProductMapper, SiteCrawler
from tests.conftest import make_product


class InMemoryRepository:
    def __init__(self, fail: bool = False) -> None:
        self.batches: list[list[ProductDTO]] = []
        # Messages queued with each saved batch (the real repository writes them in the same
        # transaction) and not yet delivered.
        self.outbox: list[ProductDTO] = []
        self._fail = fail
        # (site, external_id) -> details and when they were fetched
        self.details: dict[tuple[str, str], StoredDetails] = {}

    async def save_batch(self, products: Sequence[ProductDTO]) -> None:
        if self._fail:
            raise ConnectionError("db down")
        self.batches.append(list(products))
        self.outbox.extend(products)

    async def find_details(
        self, site: str, external_ids: Collection[str]
    ) -> dict[str, StoredDetails]:
        return {i: self.details[site, i] for i in external_ids if (site, i) in self.details}

    async def mark_details_fetched(
        self, site: str, external_ids: Collection[str], at: datetime
    ) -> None:
        latest = {p.external_id: p for p in self.saved if p.site == site}
        for i in external_ids:
            p = latest[i]  # like the DB: only saved products can be marked
            self.details[site, i] = StoredDetails(ProductDetails(p.model, p.brand), at)

    @property
    def saved(self) -> list[ProductDTO]:
        return [p for batch in self.batches for p in batch]


class InMemoryPublisher:
    """An ``OutboxRelay``: delivers what the repository queued. ``down=True`` is a Kafka outage:
    nothing is delivered and everything stays queued for the next attempt."""

    def __init__(self, repository: InMemoryRepository, down: bool = False) -> None:
        self._repository = repository
        self.down = down
        self.published: list[ProductDTO] = []
        self.calls = 0

    async def relay(self) -> int:
        self.calls += 1
        if self.down:
            return 0
        delivered, self._repository.outbox = self._repository.outbox, []
        self.published.extend(delivered)
        return len(delivered)


class InMemoryCrawlRuns:
    def __init__(self) -> None:
        self.started: list[CrawlReport] = []
        self.finished: dict[int, CrawlReport] = {}

    async def start(self, report: CrawlReport) -> int:
        self.started.append(report)
        return len(self.started)

    async def finish(self, run_id: int, report: CrawlReport) -> None:
        self.finished[run_id] = report


class ListCrawler(SiteCrawler[str]):
    def __init__(self, items: list[str], fail_after: int | None = None) -> None:
        self._items, self._fail_after = items, fail_after

    async def crawl(self) -> AsyncIterator[str]:
        for i, item in enumerate(self._items):
            if self._fail_after is not None and i == self._fail_after:
                raise ConnectionError("site went down")
            yield item


class IdMapper(ProductMapper[str]):
    """'bad' items fail mapping; everything else becomes a product with that id."""

    def to_dto(self, raw: str, *, scraped_at: datetime) -> ProductDTO:
        if raw == "bad":
            raise MappingError("bad item")
        return make_product(external_id=raw, scraped_at=scraped_at)


class StubFetcher:
    """A ``Fetcher`` whose methods all fail; test fakes override what they need."""

    async def get_text(self, url: str, params: Mapping[str, Any] | None = None) -> str:
        raise NotImplementedError

    async def get_json(self, url: str, params: Mapping[str, Any] | None = None) -> Any:
        raise NotImplementedError

    async def post_json(
        self, url: str, params: Mapping[str, Any] | None = None, body: Any = None
    ) -> Any:
        raise NotImplementedError


class NullFetcher(StubFetcher):
    async def __aenter__(self) -> "NullFetcher":
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None


class FakeDetails(DetailFetcher):
    """Returns ``model-<id>``; ids in ``failing`` raise. Records which ids were asked for."""

    def __init__(self, failing: Collection[str] = ()) -> None:
        super().__init__(NullFetcher())
        self.failing = set(failing)
        self.calls: list[str] = []

    async def fetch(self, product: ProductDTO) -> ProductDetails:
        self.calls.append(product.external_id)
        if product.external_id in self.failing:
            raise ConnectionError("product page down")
        return ProductDetails(model=f"model-{product.external_id}", brand="Brand")
