from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from hisba_crawler.application.crawl_sites import SitesBusyError
from hisba_crawler.entrypoints.api.deps import ContainerDep
from hisba_crawler.entrypoints.api.schemas import CrawlAccepted, CrawlRequest, CrawlRunOut, ErrorOut
from hisba_crawler.sites.registry import resolve_sites

router = APIRouter(prefix="/crawls", tags=["crawls"])


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=CrawlAccepted,
    summary="Start a crawl in the background",
    description="Returns immediately. Follow progress with `GET /crawls`.",
    responses={
        400: {"model": ErrorOut, "description": "Unknown site name"},
        409: {"model": ErrorOut, "description": "Site is already being crawled"},
    },
)
async def start_crawl(container: ContainerDep, body: CrawlRequest | None = None) -> CrawlAccepted:
    try:
        specs = resolve_sites(
            body.sites if body else None,
            include_demo=container.settings.crawl.include_demo_sites,
        )
        started = container.crawler.launch(specs)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except SitesBusyError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return CrawlAccepted(started=started)


@router.get("", response_model=list[CrawlRunOut], summary="Crawl history, newest first")
async def list_crawls(
    container: ContainerDep,
    site: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
) -> list[CrawlRunOut]:
    rows = await container.queries.list_crawl_runs(site=site, limit=limit)
    return [CrawlRunOut.model_validate(row) for row in rows]
