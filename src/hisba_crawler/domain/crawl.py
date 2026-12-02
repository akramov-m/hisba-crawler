"""Result of crawling one site."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class CrawlStatus(StrEnum):
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"


@dataclass(slots=True)
class CrawlReport:
    site: str
    started_at: datetime
    finished_at: datetime | None = None
    fetched: int = 0
    saved: int = 0
    published: int = 0
    failed: int = 0
    details_fetched: int = 0
    details_failed: int = 0
    error: str | None = None

    @property
    def ok(self) -> bool:
        # Zero products almost always means the site layout changed and the parser broke.
        return self.error is None and self.saved > 0

    @property
    def status(self) -> CrawlStatus:
        if self.finished_at is None:
            return CrawlStatus.RUNNING
        return CrawlStatus.SUCCESS if self.ok else CrawlStatus.FAILED
