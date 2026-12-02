import logging

from fastapi import APIRouter, Response, status

from hisba_crawler.entrypoints.api.deps import ContainerDep
from hisba_crawler.entrypoints.api.schemas import HealthOut

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthOut, summary="Liveness and DB connectivity")
async def health(container: ContainerDep, response: Response) -> HealthOut:
    try:
        await container.queries.ping()
        database = "ok"
    except Exception:
        logger.exception("health check: database unreachable")
        database = "unreachable"
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    outbox_pending = None
    if database == "ok" and container.settings.kafka.enabled:
        try:
            outbox_pending = await container.queries.count_pending_outbox()
        except Exception:
            logger.exception("health check: outbox count failed")

    return HealthOut(
        status="ok" if database == "ok" else "degraded",
        database=database,
        kafka_enabled=container.settings.kafka.enabled,
        scheduler_enabled=container.settings.scheduler.enabled,
        running_sites=sorted(container.crawler.running),
        outbox_pending=outbox_pending,
    )
