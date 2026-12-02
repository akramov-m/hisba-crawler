"""Heuristics for the product model, for sites that do not give it as a clean field.

The model is how hisba-main and the AI service match one product across sites, so a
plausible model is far more useful than none. These are heuristics: consumers should
still use the full ``name`` alongside it.
"""

import re

_CUT = re.compile(r"[,(\[]| - ")
# The whole Cyrillic block (U+0400..U+04FF), which includes the Uzbek letters.
_CYRILLIC = re.compile("[Ѐ-ӿ]")
_LATIN_OR_DIGIT = re.compile(r"[A-Za-z0-9]")
_LATIN = re.compile(r"[A-Za-z]")
_DIGIT = re.compile(r"\d")
_UNITS = 'gb|tb|mb|w|kw|kg|l|mah|mm|cm|hz|inch|"|”|″'
# "12/512GB", "8/256", "65W", "15.6\"", "7kg" ... end the model part of a name.
_SPEC = re.compile(rf"^\d+\s*/\s*\d+|^\d+([.,]\d+)?\s*({_UNITS})$", re.IGNORECASE)
_UNIT = re.compile(rf"^({_UNITS})$", re.IGNORECASE)
_NUMBER = re.compile(r"^\d+([.,]\d+)?$")
_COLOURS = frozenset(
    {
        "black", "white", "blue", "red", "green", "gray", "grey", "silver", "gold", "pink",
        "purple", "violet", "yellow", "orange", "beige", "brown", "navy", "graphite",
        "titanium", "midnight", "starlight", "cream", "mint", "plum", "reddish",
    }
)  # fmt: skip
_MAX_TOKENS = 5


def extract_model(name: str, brand: str | None = None) -> str | None:
    """Pull the model out of a full product name.

    ``"Холодильник Loretto LRF-340BL"`` -> ``"LRF-340BL"``,
    ``"Samsung Galaxy S26 Ultra 5G 12/512GB Sky Blue смартфон"`` -> ``"Galaxy S26 Ultra 5G"``.
    Takes the Latin/digit words right after the brand (or from the first such word when the
    brand is unknown) and stops at Cyrillic words, specs (memory, power, size) and colours.
    Without the brand in the name, a result needs a digit: that filters out descriptions
    such as "Electric convector".
    """
    tokens = _CUT.split(name, maxsplit=1)[0].split()
    start = _after_brand(tokens, brand)
    found_brand = start is not None
    if start is None:
        start = next((i for i, t in enumerate(tokens) if _is_model_token(t)), len(tokens))

    picked = _model_run(tokens[start:])[:_MAX_TOKENS]
    model = " ".join(picked)
    if not model or not (found_brand or _DIGIT.search(model)):
        return None
    return model


def normalize_model(raw: str | None, brand: str | None = None) -> str | None:
    """Clean a model field that a site fills by hand.

    ``"Sony WH-CH520, beige"`` -> ``"Sony WH-CH520"``,
    ``"OPPO A6x 4/64 Plum Purple"`` (brand Oppo) -> ``"A6x"``.
    A long value is usually a whole name; then its last code-like word (letters and digits,
    e.g. ``"2E-CCTT-1MBL"``) is the best guess.
    """
    if not raw or not raw.strip():
        return None
    tokens = _CUT.split(raw, maxsplit=1)[0].split()
    start = _after_brand(tokens, brand)
    if start is not None and start < len(tokens):
        tokens = tokens[start:]

    picked = _model_run(tokens)
    if picked and len(picked) < _MAX_TOKENS:
        return " ".join(picked)
    # Too long (a whole name) or starts with a description/spec ("30W 2-Port Fast Car
    # Charger EC-305-25845"): the last code-like word is the article/model.
    codes = [t.strip(",;()") for t in raw.split() if _is_code(t.strip(",;()"))]
    return codes[-1] if codes else None


def _model_run(tokens: list[str]) -> list[str]:
    """Leading tokens that look like a model, up to the first spec/colour/Cyrillic word."""
    picked: list[str] = []
    for i, token in enumerate(tokens):
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        if (
            not _is_model_token(token)
            or _SPEC.match(token)
            or token.lower() in _COLOURS
            or (_NUMBER.match(token) and _UNIT.match(nxt))  # "256 GB"
        ):
            break
        picked.append(token)
    return picked


def _after_brand(tokens: list[str], brand: str | None) -> int | None:
    """Index right after the brand's words in ``tokens``, or None if it is not there."""
    if not brand:
        return None
    words = brand.lower().split()
    lowered = [t.lower() for t in tokens]
    for i in range(len(tokens) - len(words) + 1):
        if lowered[i : i + len(words)] == words:
            return i + len(words)
    return None


def _is_model_token(token: str) -> bool:
    return bool(_LATIN_OR_DIGIT.search(token)) and not _CYRILLIC.search(token)


def _is_code(token: str) -> bool:
    return (
        len(token) >= 4
        and bool(_LATIN.search(token))
        and bool(_DIGIT.search(token))
        and not _CYRILLIC.search(token)
    )
