from types import SimpleNamespace
from typing import Any

import pytest
from aiokafka.admin import NewTopic
from aiokafka.errors import InvalidReplicationFactorError, TopicAlreadyExistsError

from hisba_crawler.config import KafkaSettings
from hisba_crawler.infrastructure.kafka.topics import ensure_topic

SETTINGS = KafkaSettings(
    products_topic="product-crawler", topic_partitions=6, topic_replication_factor=1
)


class FakeAdmin:
    def __init__(self, existing: list[str], error_code: int = 0) -> None:
        self.existing = existing
        self.error_code = error_code
        self.created: list[NewTopic] = []

    async def list_topics(self) -> list[str]:
        return self.existing

    async def create_topics(self, new_topics: list[NewTopic]) -> Any:
        self.created.extend(new_topics)
        return SimpleNamespace(topic_errors=[(t.name, self.error_code, "boom") for t in new_topics])


async def test_creates_missing_topic_with_configured_layout() -> None:
    admin = FakeAdmin(existing=[])

    assert await ensure_topic(admin, SETTINGS) is True

    (topic,) = admin.created
    assert (topic.name, topic.num_partitions, topic.replication_factor) == (
        "product-crawler", 6, 1,
    )  # fmt: skip
    assert topic.topic_configs == {"retention.ms": str(7 * 24 * 3600 * 1000)}


async def test_leaves_existing_topic_untouched() -> None:
    admin = FakeAdmin(existing=["product-crawler"])

    assert await ensure_topic(admin, SETTINGS) is False
    assert admin.created == []


async def test_concurrent_creation_is_not_an_error() -> None:
    admin = FakeAdmin(existing=[], error_code=TopicAlreadyExistsError.errno)

    assert await ensure_topic(admin, SETTINGS) is False


async def test_broker_error_is_raised() -> None:
    admin = FakeAdmin(existing=[], error_code=InvalidReplicationFactorError.errno)

    with pytest.raises(InvalidReplicationFactorError):
        await ensure_topic(admin, SETTINGS)
