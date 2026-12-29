"""Apply identifier replacements to validated chat messages in memory."""

from dataclasses import dataclass
from typing import Literal

from app.detection import Category, Detector, Span, detect
from app.policy import CategoryPolicy, PolicyBlocked
from app.schemas import ChatMessage

Mode = Literal["mask", "tokenize"]


@dataclass(frozen=True)
class _ResolvedRegion:
    start: int
    end: int
    categories: frozenset[Category]


def _resolve_overlaps(spans: list[Span]) -> list[_ResolvedRegion]:
    """Merge intersecting spans from the detector's sorted output."""
    candidates = iter(spans)
    first = next(candidates, None)
    if first is None:
        return []

    regions: list[_ResolvedRegion] = []
    start, end = first.start, first.end
    categories = {first.category}

    for span in candidates:
        if span.start < end:
            end = max(end, span.end)
            categories.add(span.category)
            continue

        regions.append(_ResolvedRegion(start, end, frozenset(categories)))
        start, end = span.start, span.end
        categories = {span.category}

    regions.append(_ResolvedRegion(start, end, frozenset(categories)))
    return regions


class Transformer:
    """Transform text using replacement state scoped to one request."""

    def __init__(
        self, mode: Mode = "tokenize", detector: Detector | None = None,
        policy: CategoryPolicy | None = None,
    ) -> None:
        if mode not in ("mask", "tokenize"):
            raise ValueError("mode must be 'mask' or 'tokenize'")
        self._mode = mode
        self._detector = detector
        self._policy = policy if policy is not None else {}
        self._tokens: dict[tuple[Category, str], str] = {}
        self._counts: dict[Category, int] = {}

    def transform_text(self, text: str) -> str:
        """Replace detected regions while preserving the surrounding text."""
        detector = self._detector if self._detector is not None else detect
        candidates = detector(text)
        if self._policy and any(self._policy.get(span.category) == "block" for span in candidates):
            raise PolicyBlocked

        regions = _resolve_overlaps(candidates)
        if not regions:
            return text

        parts: list[str] = []
        cursor = 0
        for region in regions:
            parts.append(text[cursor:region.start])
            parts.append(self._replacement(text, region))
            cursor = region.end
        parts.append(text[cursor:])
        return "".join(parts)

    def transform_messages(self, messages: list[ChatMessage]) -> list[ChatMessage]:
        """Return fresh messages in conversation order using this request's state."""
        return [
            ChatMessage(role=message.role, content=self.transform_text(message.content))
            for message in messages
        ]

    def _replacement(self, text: str, region: _ResolvedRegion) -> str:
        if len(region.categories) > 1:
            return "[REDACTED]"

        category = next(iter(region.categories))
        if self._policy.get(category, self._mode) == "mask":
            return f"[{category}]"

        key = (category, text[region.start:region.end])
        token = self._tokens.get(key)
        if token is not None:
            return token

        number = self._counts.get(category, 0) + 1
        token = f"[{category}_{number}]"
        self._tokens[key] = token
        self._counts[category] = number
        return token
