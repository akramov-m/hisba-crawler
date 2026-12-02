"""The outbox against a real PostgreSQL (SQL, locking and transactions cannot be faked).

Skipped unless ``HISBA_TEST_DATABASE_URL`` points at a database whose schema is at ``alembic
upgrade head`` (HISBA_DATABASE__URL=<same url> uv run alembic upgrade head). The tables are
emptied before every test, so use a throwaway database:

    HISBA_TEST_DATABASE_URL=postgresql+asyncpg://user:pw@localhost:5432/scratch uv run pytest
"""

import asyncio
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from hisba_crawler.domain.site import SiteInfo
from hisba_crawler.infrastructure.db.models import OutboxEventRow, ProductRow
from hisba_crawler.infrastructure.db.repository import PostgresProductRepository
from hisba_crawler.infrastructure.outbox.encoder import ProductEventEncoder
from hisba_crawler.infrastructure.outbox.relay import PostgresOutboxRelay, RelaySettings
from tests.conftest import SCRAPED_AT, make_product

URL = os.environ.get("HISBA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(URL is None, reason="HISBA_TEST_DATABASE_URL is not set")

SITE = SiteInfo(code="test", name="Test shop", url="https://example.com")
NOW = datetime.now(UTC) + timedelta(seconds=5)  # queued rows are due from the DB's now()


class FakeSink:
    """Acknowledges every message, except keys in ``reject`` (delivery error) or all of them
    when ``down`` (the broker is unreachable: ``send`` itself raises)."""

    def __init__(self) -> None:
        self.sent: list[str] = []
        self.down = False
        self.reject: set[str] = set()

    async def send(self, key: bytes, value: bytes) -> asyncio.Future[Any]:
        if self.down:
            raise ConnectionError("broker unreachable")
        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        if key.decode() in self.reject:
            future.set_exception(RuntimeError("message too large"))
        else:
            self.sent.append(key.decode())
            future.set_result(None)
        return future

    async def flush(self) -> None:
        return None


@pytest.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    assert URL is not None
    engine = create_async_engine(URL)
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE products, outbox_events RESTART IDENTITY"))
    yield engine
    await engine.dispose()


@pytest.fixture
def sessions(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
def repo(sessions: async_sessionmaker[AsyncSession]) -> PostgresProductRepository:
    return PostgresProductRepository(sessions, ProductEventEncoder({"test": SITE}))


def relay_for(
    sessions: async_sessionmaker[AsyncSession], sink: FakeSink, clock: datetime = NOW
) -> PostgresOutboxRelay:
    return PostgresOutboxRelay(
        sessions, sink, RelaySettings(batch_size=2, base_backoff=timedelta(seconds=30)),
        clock=lambda: clock,
    )  # fmt: skip


async def count(sessions: async_sessionmaker[AsyncSession], pending_only: bool = False) -> int:
    query = select(func.count()).select_from(OutboxEventRow)
    if pending_only:
        query = query.where(OutboxEventRow.published_at.is_(None))
    async with sessions() as session:
        return await session.scalar(query) or 0


def batch(*ids: str) -> list[Any]:
    return [make_product(external_id=i) for i in ids]


async def test_saving_queues_one_message_per_product_and_is_idempotent(
    repo: PostgresProductRepository, sessions: async_sessionmaker[AsyncSession]
) -> None:
    await repo.save_batch(batch("1", "2", "3"))
    await repo.save_batch(batch("1", "2", "3"))  # the same run saved again (a retry)

    assert await count(sessions) == 3
    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(ProductRow)) == 3


async def test_a_new_crawl_run_queues_new_messages(
    repo: PostgresProductRepository, sessions: async_sessionmaker[AsyncSession]
) -> None:
    await repo.save_batch(batch("1"))
    await repo.save_batch(
        [make_product(external_id="1", scraped_at=SCRAPED_AT + timedelta(days=1))]
    )

    assert await count(sessions) == 2  # different scrapedAt = a new price point


async def test_product_and_message_commit_together(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    repo = PostgresProductRepository(sessions, ProductEventEncoder({}))  # unknown site: KeyError

    with pytest.raises(KeyError):
        await repo.save_batch(batch("1"))

    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(ProductRow)) == 0
    assert await count(sessions) == 0


async def test_delivery_marks_messages_published_and_drains_in_batches(
    repo: PostgresProductRepository, sessions: async_sessionmaker[AsyncSession]
) -> None:
    sink = FakeSink()
    await repo.save_batch(batch("1", "2", "3", "4", "5"))

    delivered = await relay_for(sessions, sink).relay()

    assert delivered == 5 and sorted(sink.sent) == [
        "test:1",
        "test:2",
        "test:3",
        "test:4",
        "test:5",
    ]
    assert await count(sessions, pending_only=True) == 0
    assert await relay_for(sessions, sink).relay() == 0  # nothing sent twice
    assert len(sink.sent) == 5


async def test_kafka_outage_loses_nothing_and_retries_with_backoff(
    repo: PostgresProductRepository, sessions: async_sessionmaker[AsyncSession]
) -> None:
    sink = FakeSink()
    await repo.save_batch(batch("1", "2"))

    sink.down = True
    assert await relay_for(sessions, sink).relay() == 0
    assert await count(sessions, pending_only=True) == 2
    async with sessions() as session:
        row = (await session.scalars(select(OutboxEventRow).order_by(OutboxEventRow.id))).first()
    assert row is not None and row.attempts == 1
    assert row.next_attempt_at == NOW + timedelta(seconds=30)
    assert row.last_error is not None and "broker unreachable" in row.last_error

    sink.down = False
    assert await relay_for(sessions, sink).relay() == 0  # backoff has not elapsed yet
    later = NOW + timedelta(seconds=31)
    assert await relay_for(sessions, sink, later).relay() == 2  # the backlog arrives
    assert await count(sessions, pending_only=True) == 0


async def test_backoff_doubles_and_is_capped(
    repo: PostgresProductRepository, sessions: async_sessionmaker[AsyncSession]
) -> None:
    sink = FakeSink()
    sink.down = True
    await repo.save_batch(batch("1"))
    clock = NOW
    waits = []
    for _ in range(3):
        await relay_for(sessions, sink, clock).relay()
        async with sessions() as session:
            row = (await session.scalars(select(OutboxEventRow))).one()
        waits.append(row.next_attempt_at - clock)
        clock = row.next_attempt_at

    assert waits == [timedelta(seconds=30), timedelta(seconds=60), timedelta(seconds=120)]


async def test_one_rejected_message_does_not_block_the_others(
    repo: PostgresProductRepository, sessions: async_sessionmaker[AsyncSession]
) -> None:
    sink = FakeSink()
    sink.reject = {"test:2"}
    await repo.save_batch(batch("1", "2", "3"))

    delivered = await relay_for(sessions, sink).relay()

    assert delivered == 2
    async with sessions() as session:
        pending = (
            await session.scalars(
                select(OutboxEventRow).where(OutboxEventRow.published_at.is_(None))
            )
        ).all()
    assert [(r.external_id, r.attempts) for r in pending] == [("2", 1)]
    assert pending[0].last_error is not None and "message too large" in pending[0].last_error


async def test_concurrent_relays_never_send_the_same_message_twice(
    repo: PostgresProductRepository, sessions: async_sessionmaker[AsyncSession]
) -> None:
    sink = FakeSink()
    await repo.save_batch(batch(*[str(i) for i in range(10)]))

    results = await asyncio.gather(*[relay_for(sessions, sink).relay() for _ in range(4)])

    assert sum(results) == 10
    assert sorted(sink.sent) == sorted(f"test:{i}" for i in range(10))


async def test_purge_removes_only_old_delivered_messages(
    repo: PostgresProductRepository, sessions: async_sessionmaker[AsyncSession]
) -> None:
    sink = FakeSink()
    await repo.save_batch(batch("1", "2"))
    await relay_for(sessions, sink).relay()
    sink.down = True
    await repo.save_batch([make_product(external_id="3")])
    await relay_for(sessions, sink).relay()  # "3" stays pending

    assert await relay_for(sessions, sink, NOW + timedelta(days=1)).purge() == 0
    assert await relay_for(sessions, sink, NOW + timedelta(days=8)).purge() == 2
    assert await count(sessions) == 1  # the undelivered message is never purged
