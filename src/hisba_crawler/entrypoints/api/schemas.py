"""HTTP response/request models. Decoupled from DB rows so the API contract is explicit."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class _FromRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class HealthOut(BaseModel):
    status: str = Field(examples=["ok"])
    database: str = Field(examples=["ok"])
    kafka_enabled: bool
    scheduler_enabled: bool
    running_sites: list[str]
    outbox_pending: int | None = Field(
        default=None,
        description="Kafka messages saved but not yet delivered (retried automatically); "
        "`null` when Kafka is disabled or the count is unavailable",
    )


class SiteOut(BaseModel):
    name: str
    title: str
    base_url: str
    logo_url: str | None
    enabled: bool
    requests_per_second: float
    running: bool


class CrawlRequest(BaseModel):
    sites: list[str] | None = Field(
        default=None,
        description="Site names to crawl. Empty/null = every enabled site.",
        examples=[["dummyjson"]],
    )


class CrawlAccepted(BaseModel):
    started: list[str]


class CrawlRunOut(_FromRow):
    id: int
    site: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    fetched: int
    saved: int
    published: int
    failed: int
    error: str | None


class ProductOut(_FromRow):
    id: int
    site: str
    external_id: str
    name: str
    model: str | None
    url: str
    category: str | None
    brand: str | None
    brand_image_url: str | None
    image_url: str | None
    attributes: dict[str, str]
    price: Decimal
    old_price: Decimal | None
    currency: str
    availability: str
    first_seen_at: datetime
    last_seen_at: datetime


class ProductPage(BaseModel):
    items: list[ProductOut]
    total: int
    limit: int
    offset: int


class ErrorOut(BaseModel):
    detail: str
