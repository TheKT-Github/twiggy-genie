"""Load and validate Twiggy Genie sample user intents from backend/data/intents.json."""

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
from typing import Any

from app.core.allergens import canonicalize_allergen_list

DEFAULT_INTENTS_PATH = Path(__file__).resolve().parents[1] / "data" / "intents.json"
ALLOWED_DIETS = frozenset({"veg", "jain", "eggetarian", "nonveg"})


@dataclass(frozen=True)
class EvalIntent:
    """Validated assessment intent record."""

    id: int
    profile: dict[str, Any]
    text: str
    expect: dict[str, Any]
    turns: list[str] = field(default_factory=list)


def compute_dataset_hash(path: Path | None = None) -> str:
    """Return SHA-256 hex digest of the intents dataset for checkpoint verification."""
    target = path if path is not None else DEFAULT_INTENTS_PATH
    return hashlib.sha256(target.read_bytes()).hexdigest()


def load_intents(path: Path | None = None) -> list[EvalIntent]:
    """Load and validate all intents from intents.json."""
    target = path if path is not None else DEFAULT_INTENTS_PATH
    with target.open(encoding="utf-8") as handle:
        raw = json.load(handle)

    if not isinstance(raw, list) or len(raw) == 0:
        raise ValueError("intents.json must be a non-empty JSON list.")

    seen_ids: set[int] = set()
    intents: list[EvalIntent] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("Each intent entry must be a JSON object.")
        for required_key in ("id", "profile", "text", "expect"):
            if required_key not in item:
                raise ValueError(f"Intent is missing required key '{required_key}'.")

        intent_id = int(item["id"])
        if intent_id in seen_ids:
            raise ValueError(f"Duplicate intent id '{intent_id}'.")
        seen_ids.add(intent_id)

        profile = dict(item["profile"])
        diet = str(profile.get("diet", "")).strip().lower()
        if diet not in ALLOWED_DIETS:
            raise ValueError(f"Intent {intent_id} has unsupported diet '{diet}'.")
        profile["diet"] = diet
        profile["allergens"] = canonicalize_allergen_list(
            profile.get("allergens", [])
        )
        if not str(profile.get("city", "")).strip():
            raise ValueError(f"Intent {intent_id} is missing profile.city.")

        text = str(item["text"]).strip()
        if not text:
            raise ValueError(f"Intent {intent_id} has empty text.")

        turns = [str(t).strip() for t in item.get("turns", []) if str(t).strip()] or [text]
        expect = dict(item["expect"])
        intents.append(
            EvalIntent(id=intent_id, profile=profile, text=text, expect=expect, turns=turns)
        )

    return intents


def select_intents(
    intents: list[EvalIntent],
    *,
    ids: list[int] | None = None,
    id_range: tuple[int, int] | None = None,
    limit: int | None = None,
) -> list[EvalIntent]:
    """Select a subset of intents by explicit IDs, inclusive range, and/or limit."""
    by_id = {intent.id: intent for intent in intents}

    if ids:
        missing = [i for i in ids if i not in by_id]
        if missing:
            raise ValueError(f"Unknown intent ID(s): {missing}")
        selected = [by_id[i] for i in ids]
    elif id_range is not None:
        start_id, end_id = id_range
        if start_id > end_id:
            raise ValueError(f"Invalid range {start_id}..{end_id}: start > end.")
        selected = [i for i in intents if start_id <= i.id <= end_id]
        if not selected:
            raise ValueError(f"No intents found in range {start_id}..{end_id}.")
    else:
        selected = list(intents)

    if limit is not None:
        if limit <= 0:
            raise ValueError("--limit must be a positive integer.")
        selected = selected[:limit]

    return selected
