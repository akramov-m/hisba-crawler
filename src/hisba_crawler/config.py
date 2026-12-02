"""Application settings, loaded from environment variables (prefix ``HISBA_``).

Nested values use ``__`` as a delimiter, e.g. ``HISBA_KAFKA__BOOTSTRAP_SERVERS``.
"""

from functools import lru_cache
from zoneinfo import ZoneInfo

from pydantic import AliasChoices, BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class KafkaSettings(BaseModel):
    enabled: bool = True
    bootstrap_servers: str = "localhost:9092"
    products_topic: str = "product-crawler"
    # This service is the topic owner: it creates the topic on startup if missing.
    create_topic: bool = True
    topic_partitions: int = Field(default=6, ge=1)
    topic_replication_factor: int = Field(default=1, ge=1)  # use 3 in production
    topic_retention_ms: int = Field(default=7 * 24 * 3600 * 1000, ge=-1)  # 7 days


class DatabaseSettings(BaseModel):
    url: str = "postgresql+asyncpg://postgres:postgres@localhost:5433/hisbacrawler-db"
    pool_size: int = 5


class HttpSettings(BaseModel):
    timeout_seconds: float = 30.0
    max_attempts: int = Field(default=4, ge=1)
    user_agent: str = "HisbaCrawler/0.1"


class CrawlSettings(BaseModel):
    max_concurrent_sites: int = Field(default=4, ge=1)
    # Include the sandbox sites (dummyjson, books_toscrape) when "all sites" is crawled: the daily
    # run, `crawl` without -s, POST /crawls without sites. Off by default: they only add junk
    # products. Naming a site explicitly always works.
    include_demo_sites: bool = False
    batch_size: int = Field(default=200, gt=0, le=1000)
    # Product-page details (model, brand) are re-fetched only when older than this.
    details_max_age_days: int = Field(default=30, ge=1)
    # Each product goes stale after max_age + a stable per-product 0..spread days, so a
    # site's details are refreshed a little every day instead of all on one day.
    details_refresh_spread_days: int = Field(default=10, ge=0)
    # Stop fetching details for the rest of a run after this many failures in a row
    # (the endpoint is probably down or blocking us); the listing crawl continues.
    details_max_consecutive_failures: int = Field(default=20, ge=1)


class OutboxSettings(BaseModel):
    """Retrying delivery of the Kafka messages queued by the transactional outbox."""

    batch_size: int = Field(default=200, gt=0, le=1000)
    interval_seconds: int = Field(default=60, ge=5)  # how often pending messages are retried
    base_backoff_seconds: int = Field(default=30, ge=1)  # doubles per failed attempt ...
    max_backoff_seconds: int = Field(default=3600, ge=1)  # ... up to this
    retention_days: int = Field(default=7, ge=1)  # delivered messages are kept this long


class SchedulerSettings(BaseModel):
    enabled: bool = True
    cron: str = "0 3 * * *"  # interpreted in Settings.timezone


class ApiSettings(BaseModel):
    host: str = "0.0.0.0"
    port: int = 8081


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="HISBA_",
        env_nested_delimiter="__",
        env_file=".env",
        extra="ignore",
    )

    log_level: str = "INFO"
    # Only for interpreting the cron schedule. All stored/sent times are UTC instants.
    timezone: ZoneInfo = ZoneInfo("Asia/Tashkent")
    kafka: KafkaSettings = KafkaSettings()
    database: DatabaseSettings = DatabaseSettings()
    http: HttpSettings = HttpSettings()
    crawl: CrawlSettings = CrawlSettings()
    outbox: OutboxSettings = OutboxSettings()
    scheduler: SchedulerSettings = SchedulerSettings()
    api: ApiSettings = ApiSettings()
    # Shared secret between the hisba services. When set, every API endpoint except /health and
    # the docs requires it in the ``X-API-Key`` header; unset keeps the API open (local dev).
    # Read from the plain ``INTERNAL_API_KEY`` or ``HISBA_INTERNAL_API_KEY``.
    internal_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("HISBA_INTERNAL_API_KEY", "INTERNAL_API_KEY")
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
