import logging
from typing import Protocol
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from hisba_crawler.application.crawl_sites import CrawlSites
from hisba_crawler.config import SchedulerSettings
from hisba_crawler.sites.registry import resolve_sites

logger = logging.getLogger(__name__)


class OutboxJob(Protocol):
    async def relay(self) -> int: ...

    async def purge(self) -> int: ...


def create_scheduler(
    settings: SchedulerSettings,
    timezone: ZoneInfo,
    crawler: CrawlSites,
    *,
    include_demo_sites: bool = False,
    outbox: OutboxJob | None = None,
    outbox_interval_seconds: int = 60,
) -> AsyncIOScheduler:
    """Daily crawl of every enabled real site (sandbox sites only with ``include_demo_sites``).
    Sites already running (e.g. started via API) are skipped instead of blocking the whole run."""

    async def daily_crawl() -> None:
        reports = await crawler.run(resolve_sites(include_demo=include_demo_sites), skip_busy=True)
        failed = [r.site for r in reports if not r.ok]
        if failed:
            # TODO: hook alerting (Telegram/Slack) here.
            logger.error("daily crawl finished with failing sites: %s", ", ".join(failed))

    scheduler = AsyncIOScheduler(timezone=timezone)
    scheduler.add_job(
        daily_crawl,
        CronTrigger.from_crontab(settings.cron, timezone=timezone),
        id="daily-crawl",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )

    if outbox is not None:
        add_outbox_job(scheduler, outbox, outbox_interval_seconds)
    return scheduler


def add_outbox_job(scheduler: AsyncIOScheduler, outbox: OutboxJob, interval_seconds: int) -> None:
    """Retry Kafka messages that could not be delivered (broker down, rejected, restart)."""

    async def deliver_pending() -> None:
        try:
            delivered = await outbox.relay()
            purged = await outbox.purge()
        except Exception:
            logger.exception("outbox job failed")
            return
        if delivered or purged:
            logger.info("outbox job delivered=%d purged=%d", delivered, purged)

    scheduler.add_job(
        deliver_pending,
        "interval",
        seconds=interval_seconds,
        id="outbox-relay",
        max_instances=1,
        coalesce=True,
    )
