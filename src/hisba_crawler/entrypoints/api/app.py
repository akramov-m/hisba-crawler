"""FastAPI application. Swagger UI: /docs, ReDoc: /redoc, OpenAPI: /openapi.json."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI

from hisba_crawler.config import Settings, get_settings
from hisba_crawler.entrypoints.api.deps import require_api_key
from hisba_crawler.entrypoints.api.routers import crawls, health, products, sites
from hisba_crawler.entrypoints.container import Container
from hisba_crawler.entrypoints.scheduler import create_scheduler

logger = logging.getLogger(__name__)

DESCRIPTION = """
Crawls configured sites daily, normalises every product into one `ProductDTO`,
stores it in the service database and publishes it to Kafka.

* **sites**: registered site adapters
* **crawls**: trigger a crawl manually and inspect crawl history
* **products**: browse stored products and their price history
"""


def create_app(settings: Settings | None = None, container: Container | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.container = c = container or Container(settings)
        await c.start()
        scheduler = None
        if settings.scheduler.enabled:
            scheduler = create_scheduler(
                settings.scheduler,
                settings.timezone,
                c.crawler,
                include_demo_sites=settings.crawl.include_demo_sites,
                outbox=c.relay,
                outbox_interval_seconds=settings.outbox.interval_seconds,
            )
            scheduler.start()
            logger.info(
                "scheduler started cron=%r tz=%s",
                settings.scheduler.cron,
                settings.timezone,
            )
        try:
            yield
        finally:
            if scheduler is not None:
                scheduler.shutdown(wait=False)
            await c.stop()

    app = FastAPI(
        title="Hisba Crawler",
        version="0.1.0",
        description=DESCRIPTION,
        lifespan=lifespan,
    )
    app.include_router(health.router)
    for router in (sites.router, crawls.router, products.router):
        app.include_router(router, dependencies=[Depends(require_api_key)])
    return app
