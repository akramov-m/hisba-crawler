from datetime import datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from hisba_crawler.domain.product import ProductDTO
from tests.conftest import make_product


def test_key_is_site_and_external_id() -> None:
    assert make_product(site="uzum", external_id="42").key == "uzum:42"


def test_currency_is_normalised_to_upper() -> None:
    assert make_product(currency="uzs").currency == "UZS"


@pytest.mark.parametrize(
    "overrides",
    [
        {"price": Decimal("-1")},
        {"name": "   "},
        {"url": "not-a-url"},
        {"currency": "SUM1"},
        {"scraped_at": datetime(2026, 1, 1)},  # naive datetime
        {"unexpected": "field"},
    ],
)
def test_rejects_invalid_data(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        make_product(**overrides)


def test_is_immutable() -> None:
    product = make_product()
    with pytest.raises(ValidationError):
        product.name = "changed"  # type: ignore[misc]
    assert isinstance(product, ProductDTO)
