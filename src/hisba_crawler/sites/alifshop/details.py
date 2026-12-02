import logging
from urllib.parse import urlsplit

from hisba_crawler.domain.details import ProductDetails
from hisba_crawler.domain.errors import MappingError
from hisba_crawler.domain.product import ProductDTO
from hisba_crawler.sites.alifshop.crawler import API_URL
from hisba_crawler.sites.alifshop.mapper import parse_brand_images, parse_details
from hisba_crawler.sites.base import DetailFetcher, Fetcher

logger = logging.getLogger(__name__)

DETAIL_URL = f"{API_URL}client/moderated-offers/"
BRANDS_URL = f"{API_URL}client/brands"
MAX_BRAND_PAGES = 100  # ~29 live; a guard against a pager that never ends


class AlifShopDetails(DetailFetcher):
    """Reads model and brand from the offer's own API endpoint (one request per offer).

    The offer names its brand only by id, so the brand list (with logos, ~29 requests) is
    loaded once, on the first product that needs details in a run.
    """

    def __init__(self, fetcher: Fetcher) -> None:
        super().__init__(fetcher)
        self._brand_images: dict[int, str] | None = None

    async def fetch(self, product: ProductDTO) -> ProductDetails:
        brand_images = await self._load_brand_images()
        body = await self._fetcher.get_json(f"{DETAIL_URL}{_slug(product)}")
        return parse_details(body, external_id=product.external_id, brand_images=brand_images)

    async def _load_brand_images(self) -> dict[int, str]:
        if self._brand_images is not None:
            return self._brand_images
        images: dict[int, str] = {}
        try:
            for page in range(1, MAX_BRAND_PAGES + 1):
                body = await self._fetcher.get_json(BRANDS_URL, params={"page": page})
                images |= parse_brand_images(body)
                if page >= int((body.get("meta") or {}).get("last_page") or 0):
                    break
        except Exception as exc:  # logos are optional; never fail the details over them
            logger.warning("alifshop brands failed error=%s: %s", type(exc).__name__, exc)
        logger.info("alifshop brands with image=%d", len(images))
        self._brand_images = images
        return images


def _slug(product: ProductDTO) -> str:
    # The mapper builds the url as .../moderated-offer/{slug}.
    slug = urlsplit(str(product.url)).path.rstrip("/").rpartition("/")[2]
    if not slug:
        raise MappingError(f"no slug in url {product.url}")
    return slug
