"""Turns a ``ProductDTO`` into the outbox row that will become its Kafka message."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from hisba_crawler.domain.product import ProductDTO
from hisba_crawler.domain.site import SiteInfo
from hisba_crawler.infrastructure.kafka.message import ProductEvent
from hisba_crawler.infrastructure.kafka.serialization import encode_key, encode_value


@dataclass(frozen=True, slots=True)
class OutboxEntry:
    """Idempotency identity is ``(site, external_id, scraped_at)``: the same product observed in
    the same crawl run is one message however many times it is saved or retried."""

    site: str
    external_id: str
    scraped_at: datetime
    key: str
    payload: str


class ProductEventEncoder:
    def __init__(self, sites: Mapping[str, SiteInfo]) -> None:
        self._sites = sites

    def encode(self, product: ProductDTO) -> OutboxEntry:
        event = ProductEvent.from_dto(product, self._sites[product.site])
        return OutboxEntry(
            site=product.site,
            external_id=product.external_id,
            scraped_at=product.scraped_at,
            key=encode_key(event).decode(),
            payload=encode_value(event).decode(),
        )
