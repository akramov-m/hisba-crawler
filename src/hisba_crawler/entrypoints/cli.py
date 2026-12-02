import asyncio
from collections.abc import Sequence
from typing import Annotated, Any

import typer
import uvicorn

from hisba_crawler.config import get_settings
from hisba_crawler.domain.crawl import CrawlReport
from hisba_crawler.entrypoints.container import Container, configure_logging
from hisba_crawler.sites.base import SiteSpec
from hisba_crawler.sites.registry import SITES, resolve_sites

app = typer.Typer(help="Hisba product crawler.", no_args_is_help=True)


@app.callback()
def _setup() -> None:
    configure_logging(get_settings().log_level)


@app.command()
def serve() -> None:
    """Run the HTTP API (Swagger at /docs) together with the daily scheduler."""
    settings = get_settings()
    uvicorn.run(
        "hisba_crawler.entrypoints.api.app:create_app",
        factory=True,
        host=settings.api.host,
        port=settings.api.port,
        log_config=None,  # keep our logging format
    )


@app.command()
def crawl(
    site: Annotated[
        list[str] | None, typer.Option("--site", "-s", help="Site name; repeatable.")
    ] = None,
) -> None:
    """Crawl once (all enabled sites by default): save to DB and publish to Kafka."""
    try:
        specs = resolve_sites(site, include_demo=get_settings().crawl.include_demo_sites)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc

    reports = asyncio.run(_crawl_once(specs))
    for r in reports:
        typer.echo(
            f"{r.status.upper():<8} {r.site:<20} fetched={r.fetched} saved={r.saved} "
            f"published={r.published} failed={r.failed}" + (f" error={r.error}" if r.error else "")
        )
    if not all(r.ok for r in reports):
        raise typer.Exit(code=1)


async def _crawl_once(specs: Sequence[SiteSpec[Any]]) -> list[CrawlReport]:
    container = Container(get_settings())
    await container.start()
    try:
        return await container.crawler.run(specs)
    finally:
        await container.stop()


@app.command("sites")
def list_sites() -> None:
    """List registered site adapters."""
    for spec in SITES.values():
        state = "disabled" if not spec.enabled else "demo" if spec.demo else "enabled"
        typer.echo(f"{spec.name:<20} {state:<9} {spec.requests_per_second:>4} rps  {spec.base_url}")


if __name__ == "__main__":
    app()
