"""PostgreSQL implementation of ``ProductRepository``.

Stores only the *current* state of each product. Price history is not kept here:
it is built by the consumer (hisba-main) from the Kafka messages.

Idempotent: upsert on (site, external_id); an older version never overwrites
newer data (guarded by last_seen_at), and first_seen_at is never changed.

With an ``encoder`` (Kafka enabled) the same transaction also queues one outbox row per product,
so the Kafka message exists exactly when the product row does. Re-saving a batch queues nothing
new: ``(site, external_id, scraped_at)`` is unique.
"""

from collections.abc import Collection, Iterable, Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import Insert, insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hisba_crawler.domain.details import ProductDetails, StoredDetails
from hisba_crawler.domain.product import ProductDTO
from hisba_crawler.infrastructure.db.models import OutboxEventRow, ProductRow
from hisba_crawler.infrastructure.outbox.encoder import ProductEventEncoder

_UPDATABLE = (
    "name", "model", "url", "category", "brand", "brand_image_url", "image_url", "attributes",
    "price", "old_price", "currency", "availability", "last_seen_at",
)  # fmt: skip


class PostgresProductRepository:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        encoder: ProductEventEncoder | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._encoder = encoder

    async def save_batch(self, products: Sequence[ProductDTO]) -> None:
        if not products:
            return
        latest = latest_per_product(products)

        stmt = insert(ProductRow).values([_product_values(p) for p in latest.values()])
        stmt = stmt.on_conflict_do_update(
            index_elements=[ProductRow.site, ProductRow.external_id],
            set_={col: stmt.excluded[col] for col in _UPDATABLE},
            where=ProductRow.last_seen_at <= stmt.excluded.last_seen_at,
        )
        async with self._session_factory.begin() as session:
            await session.execute(stmt)
            if self._encoder is not None:
                await session.execute(self._outbox_insert(latest.values(), self._encoder))

    @staticmethod
    def _outbox_insert(products: Iterable[ProductDTO], encoder: ProductEventEncoder) -> Insert:
        rows = [
            {
                "site": e.site,
                "external_id": e.external_id,
                "scraped_at": e.scraped_at,
                "key": e.key,
                "payload": e.payload,
            }
            for e in map(encoder.encode, products)
        ]
        return (
            insert(OutboxEventRow)
            .values(rows)
            .on_conflict_do_nothing(index_elements=["site", "external_id", "scraped_at"])
        )

    async def find_details(
        self, site: str, external_ids: Collection[str]
    ) -> dict[str, StoredDetails]:
        if not external_ids:
            return {}
        stmt = select(
            ProductRow.external_id, ProductRow.model, ProductRow.brand, ProductRow.brand_image_url,
            ProductRow.details_fetched_at,
        ).where(
            ProductRow.site == site,
            ProductRow.external_id.in_(list(external_ids)),
            ProductRow.details_fetched_at.is_not(None),
        )  # fmt: skip
        async with self._session_factory() as session:
            rows = (await session.execute(stmt)).all()
        return {
            row.external_id: StoredDetails(
                ProductDetails(
                    model=row.model, brand=row.brand, brand_image_url=row.brand_image_url
                ),
                row.details_fetched_at,
            )
            for row in rows
        }

    async def mark_details_fetched(
        self, site: str, external_ids: Collection[str], at: datetime
    ) -> None:
        if not external_ids:
            return
        stmt = (
            update(ProductRow)
            .where(ProductRow.site == site, ProductRow.external_id.in_(list(external_ids)))
            .values(details_fetched_at=at)
        )
        async with self._session_factory.begin() as session:
            await session.execute(stmt)


def latest_per_product(products: Iterable[ProductDTO]) -> dict[tuple[str, str], ProductDTO]:
    """Collapse a batch to the newest version per product.

    Required because Postgres rejects an upsert that touches the same row twice.
    """
    latest: dict[tuple[str, str], ProductDTO] = {}
    for product in products:
        current = latest.get(product.identity)
        if current is None or product.scraped_at >= current.scraped_at:
            latest[product.identity] = product
    return latest


def _product_values(p: ProductDTO) -> dict[str, Any]:
    return {
        "site": p.site,
        "external_id": p.external_id,
        "name": p.name,
        "model": p.model,
        "url": str(p.url),
        "category": p.category,
        "brand": p.brand,
        "brand_image_url": str(p.brand_image_url) if p.brand_image_url else None,
        "image_url": str(p.image_url) if p.image_url else None,
        "attributes": p.attributes,
        "price": p.price,
        "old_price": p.old_price,
        "currency": p.currency,
        "availability": p.availability.value,
        "first_seen_at": p.scraped_at,
        "last_seen_at": p.scraped_at,
    }
