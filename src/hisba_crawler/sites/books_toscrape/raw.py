from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RawBook:
    """Exactly what the listing page shows - unparsed strings, nothing interpreted."""

    url: str
    title: str | None
    price_text: str | None
    availability_text: str | None
    image_url: str | None
    rating_class: str | None
    category: str | None
