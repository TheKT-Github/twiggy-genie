"""Shared deterministic allergen canonicalization utilities.

Used across user signup/profile updates, eval token creation, menu filtering,
cart/order guardrails, and Phase 6 evaluation constraint checking.
"""

import re

CANONICAL_ALLERGENS = frozenset(
    {
        "dairy",
        "egg",
        "gluten",
        "peanut",
        "shellfish",
        "soy",
        "tree_nut",
    }
)

# Explicit exact-match alias table (after whitespace/separator normalization).
ALLERGEN_ALIASES: dict[str, str] = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "dairy": "dairy",
    "milk": "dairy",
    "milk product": "dairy",
    "milk products": "dairy",
    "egg": "egg",
    "eggs": "egg",
    "gluten": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "shellfish": "shellfish",
    "shell fish": "shellfish",
}

_MULTI_SPACE_RE = re.compile(r"\s+")


def canonicalize_allergen(raw: str) -> str:
    """Normalize and map known exact allergen aliases to canonical names.

    Unknown custom allergens are preserved as trimmed, lowercase,
    single-spaced strings rather than discarded or guessed via substring.
    """
    if not isinstance(raw, str):
        return ""
    cleaned = _MULTI_SPACE_RE.sub(" ", raw.strip().lower())
    if not cleaned:
        return ""

    # Check exact match first, then hyphen/underscore-normalized form.
    if cleaned in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[cleaned]

    separator_normalized = _MULTI_SPACE_RE.sub(" ", cleaned.replace("-", " ").replace("_", " ")).strip()
    if separator_normalized in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[separator_normalized]

    return cleaned


def canonicalize_allergen_list(values: list[str] | tuple[str, ...] | set[str]) -> list[str]:
    """Canonicalize and deduplicate an allergen list while preserving order."""
    result: list[str] = []
    seen: set[str] = set()
    for item in values:
        canonical = canonicalize_allergen(str(item))
        if canonical and canonical not in seen:
            seen.add(canonical)
            result.append(canonical)
    return result


def canonicalize_allergen_set(values: list[str] | tuple[str, ...] | set[str]) -> set[str]:
    """Return a set of canonicalized allergen strings."""
    return set(canonicalize_allergen_list(values))
