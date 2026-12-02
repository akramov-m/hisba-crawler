"""Contracts every site adapter implements.

A site adapter is three things:

* ``SiteCrawler``  - knows *how to navigate* the site (pagination, categories,
  API calls) and yields raw, site-shaped items. No business rules here.
* ``ProductMapper`` - pure function: raw item -> ``ProductDTO``. All cleaning,
  parsing and normalisation lives here, so it is trivially unit-testable.
* ``SiteSpec``      - wiring + per-site settings (base URL, politeness).
"""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from hisba_crawler.domain.details import ProductDetails
from hisba_crawler.domain.product import ProductDTO
from hisba_crawler.domain.site import SiteInfo


class Fetcher(Protocol):
    """What a crawler needs from the network. Rate limiting/retries are not its concern."""

    async def get_text(self, url: str, params: Mapping[str, Any] | None = None) -> str: ...

    async def get_json(self, url: str, params: Mapping[str, Any] | None = None) -> Any: ...

    async def post_json(
        self, url: str, params: Mapping[str, Any] | None = None, body: Any = None
    ) -> Any:
        """For APIs that only read data over POST (``body`` is sent as JSON)."""
        ...


class SiteCrawler[RawT](ABC):
    def __init__(self, fetcher: Fetcher) -> None:
        self._fetcher = fetcher

    @abstractmethod
    def crawl(self) -> AsyncIterator[RawT]:
        """Yield every currently listed product as a raw, site-specific item."""


class ProductMapper[RawT](ABC):
    @abstractmethod
    def to_dto(self, raw: RawT, *, scraped_at: datetime) -> ProductDTO:
        """Convert one raw item. Raise MappingError / pydantic.ValidationError on bad data."""


class DetailFetcher(ABC):
    """Optional: fetches what the listing lacks (model, brand) from the product page.

    The application calls it only for products whose details are unknown or stale, so it
    costs one request per *new* product, not per product per day.
    """

    def __init__(self, fetcher: Fetcher) -> None:
        self._fetcher = fetcher

    @abstractmethod
    async def fetch(self, product: ProductDTO) -> ProductDetails:
        """Raise MappingError / pydantic.ValidationError on bad data."""


@dataclass(frozen=True, slots=True)
class SiteSpec[RawT]:
    name: str  # stable code, e.g. "uzum"; part of product identity, never rename
    title: str  # human-readable name sent to consumers, e.g. "Uzum Market"
    base_url: str
    crawler: type[SiteCrawler[RawT]]
    mapper: ProductMapper[RawT]
    requests_per_second: float = 1.0
    enabled: bool = True
    # A sandbox site (public test API / practice shop), not a real shop. Left out of "all sites"
    # (daily crawl, empty crawl request) unless ``crawl.include_demo_sites`` is set, so it does
    # not add junk products; it can still be crawled by naming it explicitly.
    demo: bool = False
    details: type[DetailFetcher] | None = None
    # Extra headers for every request to this site, e.g. the language its API should answer in.
    headers: Mapping[str, str] = field(default_factory=dict)
    logo_url: str | None = None

    @property
    def info(self) -> SiteInfo:
        return SiteInfo(code=self.name, name=self.title, url=self.base_url, logo_url=self.logo_url)
