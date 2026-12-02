"""This service is the producer (owner) of the products topic, so it creates it on startup."""

import logging
from typing import Any, Protocol

from aiokafka.admin import AIOKafkaAdminClient, NewTopic
from aiokafka.errors import TopicAlreadyExistsError, for_code

from hisba_crawler.config import KafkaSettings

logger = logging.getLogger(__name__)

_NO_ERROR = 0


class TopicAdmin(Protocol):
    async def list_topics(self) -> list[str]: ...

    async def create_topics(self, new_topics: list[NewTopic]) -> Any: ...


async def ensure_topic(admin: TopicAdmin, settings: KafkaSettings) -> bool:
    """Create the products topic if it does not exist. Returns True if it was created.

    An existing topic is left untouched: partitions/configs are never changed automatically.
    """
    name = settings.products_topic
    if name in await admin.list_topics():
        logger.info("kafka topic exists topic=%s", name)
        return False

    response = await admin.create_topics(
        [
            NewTopic(
                name=name,
                num_partitions=settings.topic_partitions,
                replication_factor=settings.topic_replication_factor,
                topic_configs={"retention.ms": str(settings.topic_retention_ms)},
            )
        ]
    )
    # Per-topic errors come back in the response instead of being raised.
    for topic, code, *rest in response.topic_errors:
        if code == TopicAlreadyExistsError.errno:  # created concurrently by another instance
            return False
        if code != _NO_ERROR:
            message = rest[0] if rest else ""
            raise for_code(code)(f"cannot create topic {topic!r}: {message}")

    logger.info(
        "kafka topic created topic=%s partitions=%d replication=%d",
        name, settings.topic_partitions, settings.topic_replication_factor,
    )  # fmt: skip
    return True


async def ensure_products_topic(settings: KafkaSettings) -> bool:
    admin = AIOKafkaAdminClient(bootstrap_servers=settings.bootstrap_servers)
    await admin.start()
    try:
        return await ensure_topic(admin, settings)
    finally:
        await admin.close()
