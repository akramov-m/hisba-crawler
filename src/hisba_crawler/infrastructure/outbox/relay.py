"""Delivers outbox rows to Kafka and records the outcome (the "relay" of the outbox pattern).

Guarantees:
- **No lost prices.** A row leaves the queue only after the broker acknowledged it. If Kafka is
  down, the row stays and is retried with exponential backoff (``base_backoff`` doubling up to
  ``max_backoff``), also after a restart.
- **At-least-once.** If the process dies between the acknowledgement and the database update the
  message is sent again; hisba-main ignores a repeated ``(product, scrapedAt)``.
- **Per-message isolation.** One message the broker rejects (e.g. too large) is backed off on its
  own and does not block the others.
- **Safe to run concurrently** (daily crawl, periodic job, several sites): rows are claimed with
  ``FOR UPDATE SKIP LOCKED``, so two relays never send the same row.
"""

import asyncio
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hisba_crawler.domain.instant import now
from hisba_crawler.infrastructure.db.models import OutboxEventRow

logger = logging.getLogger(__name__)


class EventSink(Protocol):
    """Where messages go (Kafka)."""

    async def send(self, key: bytes, value: bytes) -> asyncio.Future[Any]:
        """Enqueue one message; the returned future resolves when the broker acknowledged it."""
        ...

    async def flush(self) -> None: ...


@dataclass(frozen=True, slots=True)
class RelaySettings:
    batch_size: int = 200
    base_backoff: timedelta = timedelta(seconds=30)
    max_backoff: timedelta = timedelta(hours=1)
    retention: timedelta = timedelta(days=7)  # how long delivered rows are kept for debugging


class PostgresOutboxRelay:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        sink: EventSink,
        settings: RelaySettings = RelaySettings(),
        clock: Callable[[], datetime] = now,
    ) -> None:
        self._session_factory = session_factory
        self._sink = sink
        self._settings = settings
        self._clock = clock

    async def relay(self) -> int:
        """Deliver everything that is due, batch by batch; return the acknowledged count."""
        delivered = 0
        while True:
            sent, claimed = await self._relay_batch()
            delivered += sent
            if claimed < self._settings.batch_size or sent == 0:
                return delivered  # drained, or the broker is failing: retry on the next run

    async def purge(self) -> int:
        """Delete delivered rows older than ``retention``."""
        cutoff = self._clock() - self._settings.retention
        async with self._session_factory.begin() as session:
            result = await session.execute(
                delete(OutboxEventRow).where(
                    OutboxEventRow.published_at.is_not(None), OutboxEventRow.published_at < cutoff
                )
            )
        return int(result.rowcount or 0)  # type: ignore[attr-defined]

    async def _relay_batch(self) -> tuple[int, int]:
        now_ = self._clock()
        async with self._session_factory.begin() as session:
            rows = (
                await session.scalars(
                    select(OutboxEventRow)
                    .where(
                        OutboxEventRow.published_at.is_(None),
                        OutboxEventRow.next_attempt_at <= now_,
                    )
                    .order_by(OutboxEventRow.id)
                    .limit(self._settings.batch_size)
                    .with_for_update(skip_locked=True)
                )
            ).all()
            if not rows:
                return 0, 0

            errors = await self._deliver(rows)
            ok = [r.id for r in rows if r.id not in errors]
            if ok:
                await session.execute(
                    update(OutboxEventRow)
                    .where(OutboxEventRow.id.in_(ok))
                    .values(published_at=now_, last_error=None)
                )
            for row in rows:
                if row.id in errors:
                    await session.execute(
                        update(OutboxEventRow)
                        .where(OutboxEventRow.id == row.id)
                        .values(
                            attempts=row.attempts + 1,
                            next_attempt_at=now_ + self._backoff(row.attempts + 1),
                            last_error=errors[row.id][:1000],
                        )
                    )
        if errors:
            logger.warning(
                "outbox: %d of %d messages not delivered, will retry (first error: %s)",
                len(errors), len(rows), next(iter(errors.values())),
            )  # fmt: skip
        return len(ok), len(rows)

    async def _deliver(self, rows: Sequence[OutboxEventRow]) -> dict[int, str]:
        """Send the rows and return ``{row id: error}`` for those not acknowledged."""
        errors: dict[int, str] = {}
        pending: dict[int, asyncio.Future[Any]] = {}
        for row in rows:
            try:
                pending[row.id] = await self._sink.send(row.key.encode(), row.payload.encode())
            except Exception as exc:
                errors[row.id] = _describe(exc)
        try:
            await self._sink.flush()
        except Exception as exc:
            logger.warning("outbox: flush failed: %s", _describe(exc))
        results = await asyncio.gather(*pending.values(), return_exceptions=True)
        for row_id, result in zip(pending, results, strict=True):
            if isinstance(result, BaseException):
                errors[row_id] = _describe(result)
        return errors

    def _backoff(self, attempts: int) -> timedelta:
        delay: timedelta = self._settings.base_backoff * 2 ** min(attempts - 1, 20)
        return min(delay, self._settings.max_backoff)


def _describe(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"
