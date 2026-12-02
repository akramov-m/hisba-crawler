import asyncio
import logging
from typing import Any

from aiokafka import AIOKafkaProducer

from hisba_crawler.config import KafkaSettings
from hisba_crawler.infrastructure.kafka.topics import ensure_products_topic

logger = logging.getLogger(__name__)


class KafkaEventSink:
    """Sends already encoded messages (key and value bytes) to the products topic.

    The ``ProductEvent`` is built when the product is saved (see the outbox), so this class only
    moves bytes: ``acks=all`` with idempotence and gzip. ``send`` enqueues and returns a future
    that resolves when the broker acknowledged the message; ``flush`` pushes everything out.

    The broker may be down when the service starts: ``start`` then fails, and the next ``send``
    tries again, so a Kafka outage never keeps the crawler from running or saving.
    """

    def __init__(self, settings: KafkaSettings) -> None:
        self._settings = settings
        self._producer: AIOKafkaProducer | None = None
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        async with self._lock:
            if self._producer is not None:
                return
            # We own this topic, so make sure it exists before producing to it.
            if self._settings.create_topic:
                await ensure_products_topic(self._settings)
            producer = AIOKafkaProducer(
                bootstrap_servers=self._settings.bootstrap_servers,
                acks="all",
                enable_idempotence=True,
                compression_type="gzip",
                linger_ms=50,
            )
            try:
                await producer.start()
            except BaseException:
                await producer.stop()  # a producer that failed to start still owns resources
                raise
            self._producer = producer

    async def stop(self) -> None:
        async with self._lock:
            producer, self._producer = self._producer, None
        if producer is not None:
            await producer.stop()

    async def send(self, key: bytes, value: bytes) -> asyncio.Future[Any]:
        if self._producer is None:
            await self.start()
        assert self._producer is not None
        future: asyncio.Future[Any] = await self._producer.send(
            self._settings.products_topic, key=key, value=value
        )
        return future

    async def flush(self) -> None:
        if self._producer is not None:
            await self._producer.flush()
