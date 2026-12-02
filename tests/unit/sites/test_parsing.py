from decimal import Decimal

import pytest

from hisba_crawler.domain.errors import MappingError
from hisba_crawler.sites._common.parsing import parse_price


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("£51.77", "51.77"),
        ("1 250 000 so'm", "1250000"),
        ("1 250 000 сўм", "1250000"),
        ("12,500.00", "12500.00"),
        ("12.500,50", "12500.50"),
        ("99,90", "99.90"),
        ("12,500", "12500"),
        ("1.250.000", "1250000"),
        ("$7.5", "7.5"),
        ("  300  ", "300"),
    ],
)
def test_parse_price(text: str, expected: str) -> None:
    assert parse_price(text) == Decimal(expected)


@pytest.mark.parametrize("text", [None, "", "free", "so'm"])
def test_parse_price_rejects_garbage(text: str | None) -> None:
    with pytest.raises(MappingError):
        parse_price(text)
