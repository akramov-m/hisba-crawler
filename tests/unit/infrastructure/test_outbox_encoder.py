from hisba_crawler.domain.site import SiteInfo
from hisba_crawler.infrastructure.kafka.serialization import decode_value
from hisba_crawler.infrastructure.outbox.encoder import ProductEventEncoder
from tests.conftest import SCRAPED_AT, make_product

SITE = SiteInfo(code="test", name="Test shop", url="https://example.com")


def test_entry_carries_the_idempotency_identity_and_the_exact_kafka_message() -> None:
    entry = ProductEventEncoder({"test": SITE}).encode(make_product(external_id="42"))

    assert (entry.site, entry.external_id, entry.scraped_at) == ("test", "42", SCRAPED_AT)
    assert entry.key == "test:42"
    event = decode_value(entry.payload.encode())
    assert event.key == entry.key
    assert event.scraped_at == SCRAPED_AT
    assert str(event.price.amount) == "10.00"
