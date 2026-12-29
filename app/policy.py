"""Validate local actions for detected identifier categories."""

import json
from collections.abc import Mapping
from types import MappingProxyType
from typing import Literal, cast, get_args

from app.detection import Category

CATEGORY_POLICY_ENV = "DPDP_CATEGORY_POLICY"
Action = Literal["mask", "tokenize", "block"]
CategoryPolicy = Mapping[Category, Action]

_CATEGORIES = get_args(Category)
_ACTIONS = get_args(Action)
_INVALID_POLICY = (
    f"{CATEGORY_POLICY_ENV} must be a JSON object with unique category keys "
    f"({', '.join(_CATEGORIES)}) and string actions ({', '.join(_ACTIONS)}). "
    "PERSON requires DPDP_DETECTION_MODE=hybrid."
)


class PolicyBlocked(Exception):
    """A detected category is blocked by local policy."""


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key.")
        result[key] = value
    return result


def parse_category_policy(raw: str | None, *, hybrid: bool) -> CategoryPolicy:
    """Return a read-only mapping from a startup setting."""
    try:
        entries = {} if raw is None else json.loads(raw, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        entries = None

    if not isinstance(entries, dict):
        raise RuntimeError(_INVALID_POLICY)

    for category, action in entries.items():
        if (
            category not in _CATEGORIES
            or not isinstance(action, str)
            or action not in _ACTIONS
            or (category == "PERSON" and not hybrid)
        ):
            raise RuntimeError(_INVALID_POLICY)

    return MappingProxyType(cast(dict[Category, Action], entries))
