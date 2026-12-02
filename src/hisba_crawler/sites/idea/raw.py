from pydantic import BaseModel, ConfigDict


class RawIdeaProduct(BaseModel):
    """One item of ``GET api.idea.uz/api/v2/products``. Prices are whole so'm."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    id: int
    name: str | None = None  # the site's short model field, e.g. "MQ10.202MWH"
    title_name: str  # full display name
    url: str
    sku: str | None = None
    brand_name: str | None = None
    # Not in the products response: the crawler adds it from GET api/v2/brands by brand_id.
    brand_img: str | None = None
    category_name: str | None = None
    img: str | None = None
    current_price: int
    old_price: int | None = None
    in_stock: int | None = None  # a stock bucket/count: > 0 means in stock
