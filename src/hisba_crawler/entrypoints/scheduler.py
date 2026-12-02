import logging
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from hisba_crawler.application.crawl_sites import CrawlSites
from hisba_crawler.config import SchedulerSettings
from hisba_crawler.sites.registry import resolve_sites

logger = logging.getLogger(__name__)


def create_scheduler(
    settings: SchedulerSettings,
    timezone: ZoneInfo,
    crawler: CrawlSites,
    *,
    include_demo_sites: bool = False,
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
    return scheduler
