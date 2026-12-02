from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hisba_crawler.domain.crawl import CrawlReport
from hisba_crawler.infrastructure.db.models import CrawlRunRow


class PostgresCrawlRunRepository:
    """``CrawlRunRepository`` implementation: records each crawl for monitoring and the API."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def start(self, report: CrawlReport) -> int:
        row = CrawlRunRow(site=report.site, status=report.status, started_at=report.started_at)
        async with self._session_factory.begin() as session:
            session.add(row)
            await session.flush()
            return row.id

    async def finish(self, run_id: int, report: CrawlReport) -> None:
        async with self._session_factory.begin() as session:
            await session.execute(
                update(CrawlRunRow)
                .where(CrawlRunRow.id == run_id)
                .values(
                    status=report.status,
                    finished_at=report.finished_at,
                    fetched=report.fetched,
                    saved=report.saved,
                    published=report.published,
                    failed=report.failed,
                    error=report.error,
                )
            )
