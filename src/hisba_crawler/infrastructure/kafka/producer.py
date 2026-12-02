import asyncio
from collections.abc import Mapping
from typing import Any

from aiokafka import AIOKafkaProducer

from hisba_crawler.config import KafkaSettings
from hisba_crawler.domain.product import ProductDTO
from hisba_crawler.domain.site import SiteInfo
from hisba_crawler.infrastructure.kafka.message import ProductEvent
from hisba_crawler.infrastructure.kafka.serialization import encode_key, encode_value
from hisba_crawler.infrastructure.kafka.topics import ensure_products_topic


class KafkaProductPublisher:
    """``ProductPublisher`` backed by Kafka.

    Converts each ``ProductDTO`` into a ``ProductEvent`` (site + product + price + instant)
    and keys it by ``site:external_id``, so all messages of a product land on the same
    partition and are consumed in order.
    """

    def __init__(self, settings: KafkaSettings, *, sites: Mapping[str, SiteInfo]) -> None:
        self._settings = settings
        self._sites = sites
        self._producer = AIOKafkaProducer(
            bootstrap_servers=settings.bootstrap_servers,
            acks="all",
            enable_idempotence=True,
            compression_type="gzip",
            linger_ms=50,
        )
        self._pending: list[asyncio.Future[Any]] = []

    async def start(self) -> None:
        # We own this topic, so make sure it exists before producing to it.
        if self._settings.create_topic:
            await ensure_products_topic(self._settings)
        await self._producer.start()

    async def stop(self) -> None:
        try:
            await self.flush()
        finally:
            await self._producer.stop()

    async def publish(self, product: ProductDTO) -> None:
        event = ProductEvent.from_dto(product, self._sites[product.site])
        # send() only enqueues; delivery is confirmed in flush().
        future = await self._producer.send(
            self._settings.products_topic, key=encode_key(event), value=encode_value(event)
        )
        self._pending.append(future)

    async def flush(self) -> None:
        pending, self._pending = self._pending, []
        await self._producer.flush()
        await asyncio.gather(*pending)  # surfaces delivery errors
