# Real product names from the sites: mixed Cyrillic/Latin letters and dashes are the point.
# ruff: noqa: RUF001

import pytest

from hisba_crawler.sites._common.model import extract_model, normalize_model


@pytest.mark.parametrize(
    ("name", "brand", "expected"),
    [
        ("Холодильник Loretto LRF-340BL", "Loretto", "LRF-340BL"),
        (
            "Samsung Galaxy S26 Ultra 5G 12/512GB Sky Blue смартфон",
            "Samsung",
            "Galaxy S26 Ultra 5G",
        ),
        ("Смартфон Tecno Camon 50 Pro 8/256GB Moonshadow Black", "Tecno", "Camon 50 Pro"),
        ("Apple iPhone 13 Pro Max 256 GB Blue (Б/У)", "Apple", "iPhone 13 Pro Max"),
        ("Смартфон Apple iPhone Air 256GB Space Black", "Apple", "iPhone Air"),
        ('Компьютерный корпус Zalman Z10 DS, с дисплеем 15.6" IPS', "Zalman", "Z10 DS"),
        ("Электробритва Philips OneBlade QP1624", None, "Philips OneBlade QP1624"),
        ("Игровая клавиатура GravaStar Mercury K1 - Opaline White", "GravaStar", "Mercury K1"),
        # Brand unknown and no digit: a description, not a model.
        ("Термокружка GUCGRES Fashion Vacuum Cup – 900 мл", None, None),
        ("Рулетка 3мх16мм Вихрь", None, None),
    ],
)
def test_extract_model(name: str, brand: str | None, expected: str | None) -> None:
    assert extract_model(name, brand) == expected


@pytest.mark.parametrize(
    ("raw", "brand", "expected"),
    [
        ("MQ10.202MWH", "Braun", "MQ10.202MWH"),
        ("OPPO A6x 4/64 Plum Purple", "Oppo", "A6x"),
        ("KLEO VC-1108 C (серый)", "Kleo", "VC-1108 C"),
        ("Sony WI-C100, beige", None, "Sony WI-C100"),
        ("M60 Black", "Edifier", "M60"),
        ("Archer A5(RU) AC1200", "TP-Link", "Archer A5"),
        # A whole name or a leading spec: take the last code-like word.
        ("30W 2-Port Fast Car Charger EC-305-25845", "Ugreen", "EC-305-25845"),
        (
            "Е Cable USB 2.0 to Type C Flat fabric, black/blue, 1m 2E-CCTT-1MBL",
            "2E",
            "2E-CCTT-1MBL",
        ),
        ("сетевой фильтр Gembird SPG6-B-10PPB 3м", None, "SPG6-B-10PPB"),
        ("", None, None),
        (None, None, None),
    ],
)
def test_normalize_model(raw: str | None, brand: str | None, expected: str | None) -> None:
    assert normalize_model(raw, brand) == expected
