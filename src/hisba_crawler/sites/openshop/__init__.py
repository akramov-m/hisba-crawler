"""openshop.uz - electronics store; read through the JSON API its web app uses
(web.openshop.uz/api/v1, POST only).

robots.txt (checked 2026-11-27, same file on both hosts) only closes search and RSC URLs.
"""

from hisba_crawler.sites.base import SiteSpec
from hisba_crawler.sites.openshop.crawler import BASE_URL, OpenshopCrawler
from hisba_crawler.sites.openshop.mapper import SITE, OpenshopMapper
from hisba_crawler.sites.openshop.raw import OpenshopListing

SPEC: SiteSpec[OpenshopListing] = SiteSpec(
    name=SITE,
    title="OpenShop",
    # No plain logo on the site; this is its og:image (a logo banner).
    logo_url="https://asset.openshop.uz/img/logo/seo_image_v2.jpg",
    base_url=BASE_URL,
    crawler=OpenshopCrawler,
    mapper=OpenshopMapper(),
    requests_per_second=1.0,  # pages are ~1 MB (each item carries its instalment plans)
    headers={"Accept": "application/json", "language": "ru", "Accept-Language": "ru"},
)
