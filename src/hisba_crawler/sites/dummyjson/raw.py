from pydantic import BaseModel, ConfigDict


class RawDummyProduct(BaseModel):
    """Shape of one item from ``GET /products``. Only fields we use; extras are ignored."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    id: int
    title: str
    price: float
    discountPercentage: float | None = None
    category: str | None = None
    brand: str | None = None
    sku: str | None = None
    stock: int | None = None
    availabilityStatus: str | None = None
    thumbnail: str | None = None
