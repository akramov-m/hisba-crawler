"""Wire format of the products topic.

key   = ``site:external_id`` (UTF-8)
value = ``ProductEvent`` JSON, camelCase (UTF-8). Decimals are strings ("45.17").
"""

from hisba_crawler.infrastructure.kafka.message import ProductEvent


def encode_key(event: ProductEvent) -> bytes:
    return event.key.encode()


def encode_value(event: ProductEvent) -> bytes:
    return event.model_dump_json(by_alias=True).encode()


def decode_value(payload: bytes) -> ProductEvent:
    return ProductEvent.model_validate_json(payload)
