from fastapi import APIRouter

from hisba_crawler.entrypoints.api.deps import ContainerDep
from hisba_crawler.entrypoints.api.schemas import SiteOut
from hisba_crawler.sites.registry import SITES

router = APIRouter(prefix="/sites", tags=["sites"])


@router.get("", response_model=list[SiteOut], summary="List registered site adapters")
async def list_sites(container: ContainerDep) -> list[SiteOut]:
    running = container.crawler.running
    return [
        SiteOut(
            name=spec.name,
            title=spec.title,
            base_url=spec.base_url,
            logo_url=spec.logo_url,
            enabled=spec.enabled,
            requests_per_second=spec.requests_per_second,
            running=spec.name in running,
        )
        for spec in SITES.values()
    ]
