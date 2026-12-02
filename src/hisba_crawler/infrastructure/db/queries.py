"""Read-side queries used by the HTTP API. Writes never go through here."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hisba_crawler.infrastructure.db.models import CrawlRunRow, OutboxEventRow, ProductRow


@dataclass(frozen=True, slots=True)
class Page[T]:
    items: Sequence[T]
    total: int


class ReadQueries:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def list_products(
        self, *, site: str | None, search: str | None, limit: int, offset: int
    ) -> Page[ProductRow]:
        query = select(ProductRow)
        if site:
            query = query.where(ProductRow.site == site)
        if search:
            query = query.where(ProductRow.name.icontains(search, autoescape=True))

        async with self._session_factory() as session:
            total = await session.scalar(select(func.count()).select_from(query.subquery()))
            rows = await session.scalars(query.order_by(ProductRow.id).limit(limit).offset(offset))
            return Page(items=rows.all(), total=total or 0)

    async def get_product(self, product_id: int) -> ProductRow | None:
        async with self._session_factory() as session:
            return await session.get(ProductRow, product_id)

    async def list_crawl_runs(self, *, site: str | None, limit: int) -> Sequence[CrawlRunRow]:
        query = select(CrawlRunRow).order_by(CrawlRunRow.id.desc()).limit(limit)
        if site:
            query = query.where(CrawlRunRow.site == site)
        async with self._session_factory() as session:
            return (await session.scalars(query)).all()

    async def count_pending_outbox(self) -> int:
        query = (
            select(func.count())
            .select_from(OutboxEventRow)
            .where(OutboxEventRow.published_at.is_(None))
        )
        async with self._session_factory() as session:
            return await session.scalar(query) or 0

    async def ping(self) -> None:
        async with self._session_factory() as session:
            await session.execute(select(1))
