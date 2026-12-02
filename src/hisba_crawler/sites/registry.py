"""Single place where site adapters are registered. Adding a site = one line here."""

from collections.abc import Sequence
from typing import Any, Final

from hisba_crawler.sites import alifshop, books_toscrape, dummyjson, idea, openshop
from hisba_crawler.sites.base import SiteSpec

SITES: Final[dict[str, SiteSpec[Any]]] = {
    spec.name: spec
    for spec in (
        alifshop.SPEC,
        books_toscrape.SPEC,
        dummyjson.SPEC,
        idea.SPEC,
        openshop.SPEC,
    )
}


def resolve_sites(
    names: Sequence[str] | None = None, *, include_demo: bool = False
) -> list[SiteSpec[Any]]:
    """Return the requested sites, or every enabled real site when ``names`` is empty.

    Demo sites (``SiteSpec.demo``) join "every site" only with ``include_demo``; naming one
    explicitly always works.
    """
    if not names:
        return [spec for spec in SITES.values() if spec.enabled and (include_demo or not spec.demo)]

    unknown = sorted(set(names) - SITES.keys())
    if unknown:
        raise ValueError(f"unknown site(s): {', '.join(unknown)}; known: {', '.join(SITES)}")
    return [SITES[name] for name in dict.fromkeys(names)]
