"""alifshop.uz - marketplace; read through the JSON API its own web app uses (gw.alifshop.uz).

robots.txt (checked 2026-11-27) only closes orders/profile/cart/checkout; gw has no robots.txt.
"""

from hisba_crawler.sites.alifshop.crawler import BASE_URL, AlifShopCrawler
from hisba_crawler.sites.alifshop.details import AlifShopDetails
from hisba_crawler.sites.alifshop.mapper import SITE, AlifShopMapper
from hisba_crawler.sites.alifshop.raw import AlifListing
from hisba_crawler.sites.base import SiteSpec

SPEC: SiteSpec[AlifListing] = SiteSpec(
    name=SITE,
    title="Alif Shop",
    logo_url="https://alifshop.uz/alifshop-logo.png",
    base_url=BASE_URL,
    crawler=AlifShopCrawler,
    mapper=AlifShopMapper(),
    requests_per_second=2.0,
    details=AlifShopDetails,
)
