"""Detect structural identifier candidates in one string."""

import re
from dataclasses import dataclass
from typing import Literal

Category = Literal["EMAIL", "MOBILE", "PAN"]


@dataclass(frozen=True)
class Span:
    category: Category
    start: int
    end: int


_EMAIL = re.compile(
    r"(?<![\w.%+@-])"  # Avoid restarting inside a malformed local part.
    r"[A-Za-z0-9_%+-]+(?:\.[A-Za-z0-9_%+-]+)*@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+"
    r"[A-Za-z]{2,}"
    r"(?![\w@-]|\.+[\w-])"  # Reject domain continuations and allow sentence dots.
)

_MOBILE = re.compile(
    r"(?<![\w+])"
    r"(?<!\+91[ -])"  # Avoid retrying after an embedded country prefix.
    r"(?:\+91[ -]?)?[6-9][0-9]{4}[ -]?[0-9]{5}"
    r"(?!\w)"
)

_PAN = re.compile(r"(?<!\w)[A-Za-z]{5}[0-9]{4}[A-Za-z](?!\w)")

_PATTERNS: tuple[tuple[Category, re.Pattern[str]], ...] = (
    ("EMAIL", _EMAIL),
    ("MOBILE", _MOBILE),
    ("PAN", _PAN),
)


def detect(text: str) -> list[Span]:
    """Return sorted candidates with inclusive starts and exclusive ends."""
    spans = [
        Span(category, match.start(), match.end())
        for category, pattern in _PATTERNS
        for match in pattern.finditer(text)
    ]
    spans.sort(key=lambda span: (span.start, -(span.end - span.start), span.category))
    return spans
