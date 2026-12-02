from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SiteInfo:
    """Identity of a source site, sent with every product so consumers know where it came from."""

    code: str  # stable machine id, e.g. "uzum"; never changes after release
    name: str  # human-readable, e.g. "Uzum Market"
    url: str  # site home page
    logo_url: str | None = None  # the marketplace's logo, for display
