"""Pure HTML extraction for books.toscrape.com. No I/O - easy to test with fixtures."""

from dataclasses import dataclass
from urllib.parse import urljoin

from selectolax.lexbor import LexborHTMLParser, LexborNode

from hisba_crawler.sites.books_toscrape.raw import RawBook


@dataclass(frozen=True, slots=True)
class Category:
    name: str
    url: str


@dataclass(frozen=True, slots=True)
class ListingPage:
    books: list[RawBook]
    next_page_url: str | None


def parse_categories(html: str, page_url: str) -> list[Category]:
    tree = LexborHTMLParser(html)
    return [
        Category(name=link.text(strip=True), url=urljoin(page_url, href))
        for link in tree.css("div.side_categories ul li ul li a")
        if (href := link.attributes.get("href"))
    ]


def parse_listing(html: str, page_url: str, category: str | None) -> ListingPage:
    tree = LexborHTMLParser(html)
    books = [
        book
        for pod in tree.css("article.product_pod")
        if (book := _parse_pod(pod, page_url, category)) is not None
    ]
    next_link = tree.css_first("li.next a")
    next_href = next_link.attributes.get("href") if next_link else None
    return ListingPage(
        books=books,
        next_page_url=urljoin(page_url, next_href) if next_href else None,
    )


def _parse_pod(pod: LexborNode, page_url: str, category: str | None) -> RawBook | None:
    link = pod.css_first("h3 a")
    href = link.attributes.get("href") if link else None
    if link is None or not href:
        return None

    image = pod.css_first("img")
    image_src = image.attributes.get("src") if image else None
    rating = pod.css_first("p.star-rating")

    return RawBook(
        url=urljoin(page_url, href),
        title=link.attributes.get("title") or link.text(strip=True),
        price_text=_text(pod.css_first("p.price_color")),
        availability_text=_text(pod.css_first("p.availability")),
        image_url=urljoin(page_url, image_src) if image_src else None,
        rating_class=rating.attributes.get("class") if rating else None,
        category=category,
    )


def _text(node: LexborNode | None) -> str | None:
    return node.text(strip=True) if node else None
