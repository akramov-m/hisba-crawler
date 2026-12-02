class MappingError(ValueError):
    """Raised by a mapper when a raw item cannot be turned into a ProductDTO.

    The crawl use case treats this as a per-item failure: the item is skipped
    and counted, the rest of the crawl continues.
    """
