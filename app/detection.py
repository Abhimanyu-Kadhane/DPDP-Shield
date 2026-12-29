"""Detect identifier candidates in one string with structural and local context rules."""

import re
from dataclasses import dataclass
from typing import Literal

Category = Literal["EMAIL", "MOBILE", "PAN", "AADHAAR", "UPI"]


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

_HSPACE_CHARS = r"\t \u00a0\u1680\u2000-\u200a\u202f\u205f\u3000"
_HSPACE = rf"[{_HSPACE_CHARS}]"
_GROUP_GAP = rf"(?:{_HSPACE}{{1,4}}|[\-\u2010\u2011])"
_AADHAAR = re.compile(
    r"(?<![\w@+*•\-\u2010\u2011])"
    rf"(?:[2-9][0-9]{{11}}|[2-9][0-9]{{3}}(?:{_GROUP_GAP}[0-9]{{4}}){{2}})"
    r"(?![\w@*•\-\u2010\u2011])"
)
# Do not take three groups out of a longer separated number or masked value.
_NUMBER_BEFORE = re.compile(rf"(?:[\d*•]|\b[xX]{{2,}}){_GROUP_GAP}\Z")
_NUMBER_AFTER = re.compile(rf"{_GROUP_GAP}(?:[\d*•]|[xX]{{2,}}\b)")

_UPI = re.compile(
    r"(?<![\w.%+@/#-])"
    r"(?=[A-Za-z0-9._-]{1,64}@)[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*"
    r"@[A-Za-z][A-Za-z0-9]{1,31}"
    r"(?![\w%+@-]|[.#/][\w.%+@/-])"
)

_FIELD_GAP = rf"[{_HSPACE_CHARS}:#=\"'“”‘’()\[\]{{}}\-–—]*"
_CONTEXT_LIMIT = 64


def _context_patterns(
    cue: str, before: str, after: str, *, left_gap: str = _FIELD_GAP,
) -> tuple[re.Pattern[str], re.Pattern[str]]:
    """Allow a few linking words between a value and its label or action."""
    return (
        re.compile(
            rf"(?<![\w@.])\b(?:{cue})\b"
            rf"(?:{_FIELD_GAP}(?:{before})(?:\b|(?<=\.))){{0,5}}{left_gap}\Z",
            re.IGNORECASE,
        ),
        re.compile(
            rf"{_FIELD_GAP}(?:(?:{after})\b{_FIELD_GAP}){{0,5}}\b(?:{cue})\b(?!@|\.\w)",
            re.IGNORECASE,
        ),
    )


_AADHAAR_CONTEXT = _context_patterns(
    r"a{1,2}dh?a{1,2}r",
    r"number|no\.?|id|card|field|entry|form|confirm(?:ation|ed)?|details|is|was|hai|ka|ki|ke|mein|"
    r"verify|enter(?:ed)?|to|unlink|update|as|the|full|i",
    r"is|was|as|my|the|mera|meri|yeh?|full",
    left_gap=rf"{_FIELD_GAP}(?:,{_FIELD_GAP})?",
)
_OTHER_NUMBER_CONTEXT = _context_patterns(
    r"order|(?:bank[ \t]+)?account|khat[ae]|serial|sku|tracking|invoice|pickup[ \t]+code",
    r"field|number|no\.?|id|ref(?:erence)?|is|was|hai|ka|ki|ke",
    r"is|was|my|the|mera|meri",
)
_PAYMENT_CONTEXT = _context_patterns(
    r"upi|vpa|(?:virtual[ \t]+)?payment[ \t]+address|collect[ \t]+request|wallet|payments?|paid|pay",
    r"id|handle|address|details|is|was|hai|as|to|from|for|at|on|via|through|made|sent|appeared|went|"
    r"received|transfer|pe|par|ko|ke|tha|thi|woh?|use|using|this|mera|meri|my|the",
    r"is|was|as|for|to|via|pe|par|ka|ki|ke|liye|se|my|the|mera|meri|yeh?|got|received",
)
_NON_PAYMENT_CONTEXT = _context_patterns(
    r"e-?mail|inbox|tags?|username|nickname|placeholder|sample|example|dummy|literal|demo",
    r"upi|vpa|payment|id|handle|address|value|is|was|as|the|a|an|only",
    r"here|yahan|delivery|status|test|is|was|a|an|the|mera|meri|only|just|sirf|ka|ki|as",
)


def _local_context(text: str, start: int, end: int) -> tuple[str, str]:
    return text[max(0, start - _CONTEXT_LIMIT):start], text[end:end + _CONTEXT_LIMIT]


def _has_context(patterns: tuple[re.Pattern[str], re.Pattern[str]], left: str, right: str) -> bool:
    before, after = patterns
    return before.search(left) is not None or after.match(right) is not None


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
    for match in _AADHAAR.finditer(text):
        start, end = match.span()
        left, right = _local_context(text, start, end)
        if _NUMBER_BEFORE.search(left) or _NUMBER_AFTER.match(right):
            continue
        if _has_context(_AADHAAR_CONTEXT, left, right) and not _has_context(_OTHER_NUMBER_CONTEXT, left, right):
            spans.append(Span("AADHAAR", start, end))

    for match in _UPI.finditer(text):
        start, end = match.span()
        left, right = _local_context(text, start, end)
        if _has_context(_PAYMENT_CONTEXT, left, right) and not _has_context(_NON_PAYMENT_CONTEXT, left, right):
            spans.append(Span("UPI", start, end))

    spans.sort(key=lambda span: (span.start, -(span.end - span.start), span.category))
    return spans
