from datetime import timedelta
from decimal import Decimal

from hisba_crawler.infrastructure.db.repository import latest_per_product
from tests.conftest import SCRAPED_AT, make_product


def test_latest_per_product_keeps_newest_message() -> None:
    old = make_product(external_id="1", price=Decimal("10"), scraped_at=SCRAPED_AT)
    new = make_product(
        external_id="1", price=Decimal("12"), scraped_at=SCRAPED_AT + timedelta(days=1)
    )
    other = make_product(external_id="2")

    result = latest_per_product([new, old, other])

    assert result == {("test", "1"): new, ("test", "2"): other}
