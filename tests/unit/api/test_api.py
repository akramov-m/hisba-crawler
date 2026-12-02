"""API tests with an in-memory container: no DB, Kafka or network."""

from collections.abc import Iterator, Sequence
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from hisba_crawler.application.crawl_site import CrawlSite
from hisba_crawler.application.crawl_sites import CrawlSites
from hisba_crawler.config import Settings
from hisba_crawler.entrypoints.api.app import create_app
from hisba_crawler.entrypoints.container import Container
from hisba_crawler.infrastructure.db.queries import Page
from hisba_crawler.sites.base import SiteSpec
from tests.fakes import InMemoryCrawlRuns, InMemoryRepository, NullFetcher


class FakeQueries:
    def __init__(self, db_up: bool = True) -> None:
        self.db_up = db_up

    async def ping(self) -> None:
        if not self.db_up:
            raise ConnectionError("db down")

    async def list_products(self, **_: Any) -> Page[Any]:
        return Page(items=[], total=0)

    async def get_product(self, product_id: int) -> None:
        return None

    async def list_crawl_runs(self, **_: Any) -> list[Any]:
        return []

    async def count_pending_outbox(self) -> int:
        return 7


class FakeContainer:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.queries = FakeQueries()
        self.relay = None
        self.crawler = CrawlSites(
            CrawlSite(InMemoryRepository(), None, InMemoryCrawlRuns()),
            fetcher_factory=lambda _: NullFetcher(),
            max_concurrent=1,
        )

    async def start(self) -> None:
        pass

    async def stop(self) -> None:
        await self.crawler.aclose()


@pytest.fixture
def container() -> FakeContainer:
    settings = Settings(_env_file=None)
    settings.scheduler.enabled = False
    settings.kafka.enabled = False
    settings.internal_api_key = None  # ignore a developer's INTERNAL_API_KEY
    return FakeContainer(settings)


@pytest.fixture
def client(container: FakeContainer) -> Iterator[TestClient]:
    app = create_app(container.settings, cast(Container, container))
    with TestClient(app) as test_client:
        yield test_client


def test_health(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "database": "ok",
        "kafka_enabled": False,
        "scheduler_enabled": False,
        "running_sites": [],
        "outbox_pending": None,
    }


def test_health_shows_how_many_kafka_messages_wait_for_delivery(
    client: TestClient, container: FakeContainer
) -> None:
    container.settings.kafka.enabled = True

    assert client.get("/health").json()["outbox_pending"] == 7


def test_health_reports_db_down(client: TestClient, container: FakeContainer) -> None:
    container.queries.db_up = False

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json()["database"] == "unreachable"


def test_list_sites(client: TestClient) -> None:
    names = {site["name"] for site in client.get("/sites").json()}
    assert {"books_toscrape", "dummyjson"} <= names


def test_start_crawl_rejects_unknown_site(client: TestClient) -> None:
    response = client.post("/crawls", json={"sites": ["nope"]})

    assert response.status_code == 400
    assert "unknown site" in response.json()["detail"]


def test_start_crawl_conflicts_when_site_is_running(
    client: TestClient, container: FakeContainer
) -> None:
    container.crawler._running.add("dummyjson")

    response = client.post("/crawls", json={"sites": ["dummyjson"]})

    assert response.status_code == 409


def test_crawl_without_sites_skips_demo_sites(client: TestClient, container: FakeContainer) -> None:
    launched: list[list[str]] = []

    def launch(specs: Sequence[SiteSpec[Any]]) -> list[str]:
        launched.append([s.name for s in specs])
        return launched[-1]

    container.crawler.launch = launch  # type: ignore[method-assign]

    assert client.post("/crawls").status_code == 202
    assert set(launched[-1]).isdisjoint({"dummyjson", "books_toscrape"})

    container.settings.crawl.include_demo_sites = True
    assert client.post("/crawls").status_code == 202
    assert {"dummyjson", "books_toscrape"} <= set(launched[-1])


def test_product_not_found(client: TestClient) -> None:
    assert client.get("/products/1").status_code == 404


def test_swagger_is_served(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    assert {"/health", "/sites", "/crawls", "/products", "/products/{product_id}"} <= set(paths)


def test_api_stays_open_without_a_configured_key(client: TestClient) -> None:
    assert client.get("/sites").status_code == 200
    assert (
        client.post("/crawls", json={"sites": ["nope"]}).status_code == 400
    )  # reached the handler


def test_configured_key_protects_the_api_but_not_health_or_docs(
    client: TestClient, container: FakeContainer
) -> None:
    container.settings.internal_api_key = SecretStr("dummy-test-key")

    assert client.get("/sites").status_code == 401
    assert client.post("/crawls").status_code == 401
    assert client.get("/products").status_code == 401
    assert client.get("/sites", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/sites", headers={"X-API-Key": "dummy-test-key"}).status_code == 200
    assert client.get("/health").status_code == 200
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200
    assert "dummy-test-key" not in client.get("/sites").text
