from typing import Any

from hisba_crawler.sites.base import SiteSpec
from hisba_crawler.sites.registry import SITES, resolve_sites

DEMO = {"dummyjson", "books_toscrape"}


def names(specs: list[SiteSpec[Any]]) -> set[str]:
    return {s.name for s in specs}


def test_demo_sites_are_marked() -> None:
    assert {n for n, spec in SITES.items() if spec.demo} == DEMO


def test_default_crawl_skips_demo_sites_but_keeps_real_ones() -> None:
    default = names(resolve_sites())

    assert default.isdisjoint(DEMO)
    assert {"alifshop", "idea", "openshop"} <= default


def test_demo_sites_return_with_the_config_flag() -> None:
    assert names(resolve_sites(include_demo=True)) >= DEMO


def test_a_demo_site_can_still_be_named_explicitly() -> None:
    assert names(resolve_sites(["dummyjson"])) == {"dummyjson"}
