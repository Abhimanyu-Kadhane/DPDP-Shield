"""Detect identifier candidates in one string with structural and local context rules."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

Category = Literal["EMAIL", "MOBILE", "PAN", "AADHAAR", "UPI", "BANK_ACCOUNT", "PERSON"]


@dataclass(frozen=True)
class Span:
    category: Category
    start: int
    end: int


Detector = Callable[[str], list[Span]]


def span_sort_key(span: Span) -> tuple[int, int, Category]:
    return span.start, -(span.end - span.start), span.category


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
# Do not take a digit run out of a longer separated number or masked value.
_NUMBER_BEFORE = re.compile(rf"(?:[\d*•]|\b[xX]{{2,}}){_GROUP_GAP}\Z")
_NUMBER_AFTER = re.compile(rf"{_GROUP_GAP}(?:[\d*•]|[xX]{{2,}}\b)")

_BANK_ACCOUNT = re.compile(
    r"(?<![\w@+*•\-\u2010\u2011])(?<!\d[./])"
    # A complete contiguous field cannot also be a group in a longer value.
    rf"(?:[0-9]{{9,18}}|[0-9]{{1,8}}(?:{_GROUP_GAP}[0-9]{{1,8}}){{1,8}})"
    r"(?![\w@+*•\-\u2010\u2011]|[./]\d)"
)

_UPI = re.compile(
    r"(?<![\w.%+@/#-])"
    r"(?=[A-Za-z0-9._-]{1,64}@)[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*"
    r"@[A-Za-z][A-Za-z0-9]{1,31}"
    r"(?![\w%+@-]|[.#/][\w.%+@/-])"
)

_FIELD_GAP = rf"[{_HSPACE_CHARS}:#=\"'“”‘’()\[\]{{}}\-–—]*"
_CONTEXT_LIMIT = 64


def _context_patterns(
    cue: str, before: str, after: str, *, left_gap: str = _FIELD_GAP, right_gap: str = _FIELD_GAP,
) -> tuple[re.Pattern[str], re.Pattern[str]]:
    """Allow a few linking words between a value and its label or action."""
    return (
        re.compile(
            rf"(?<![\w@.])\b(?:{cue})\b"
            rf"(?:{_FIELD_GAP}(?:{before})(?:\b|(?<=\.))){{0,5}}{left_gap}\Z",
            re.IGNORECASE,
        ),
        re.compile(
            rf"{right_gap}(?:(?:{after})\b{_FIELD_GAP}){{0,5}}\b(?:{cue})\b(?!@|\.\w)",
            re.IGNORECASE,
        ),
    )


_AADHAAR_LABEL = r"a{1,2}dha{1,2}r"
_AADHAAR_CONTEXT = _context_patterns(
    _AADHAAR_LABEL,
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

_ACCOUNT_LABEL = r"account|acct|a/c|khat[ae]"
_ACCOUNT_BEFORE = r"number|no\.?|field|is|was|hai|ka|ki|ke|at|with|for|my|our|the|bank|neft|imps|rtgs"
_ACCOUNT_AFTER = r"is|was|as|my|our|the|business|mera|meri|yeh?|wal[aei]"
_BANK_ACCOUNT_CONTEXT = _context_patterns(
    rf"(?:bank|savings|current|settlement|checking){_HSPACE}+(?:{_ACCOUNT_LABEL})",
    _ACCOUNT_BEFORE,
    _ACCOUNT_AFTER,
)
_GENERIC_ACCOUNT_CONTEXT = _context_patterns(_ACCOUNT_LABEL, _ACCOUNT_BEFORE, _ACCOUNT_AFTER)
_BANKING_CUE = re.compile(
    r"(?<![\w@.])\b(?:bank|mandate|auto[ -]?debit|neft|imps|rtgs)\b(?!@|\.\w)", re.IGNORECASE,
)
_CLAUSE_BREAK = re.compile(
    r"[,;!?|\r\n\v\f\x85\u2028\u2029]|(?<!\bno)\.|\b(?:but|whereas|while|lekin)\b", re.IGNORECASE,
)
_NON_BANK_NUMBER_CONTEXT = _context_patterns(
    rf"order|invoice|tracking|serial|sku|pickup{_HSPACE}+code|{_AADHAAR_LABEL}|mobile|phone|otp|"
    rf"(?:customer|app(?:lication)?|user|profile|login){_HSPACE}+(?:account|acct|a/c|id)",
    r"field|number|no\.?|id|ref(?:erence)?|code|is|was|hai|ka|ki|ke",
    r"is|was|it(?:[’']s)?|my|the|a|an|mera|meri|yeh?|actually",
    right_gap=rf"{_FIELD_GAP}(?:,{_FIELD_GAP}(?:actually|but|it[’']s|it{_HSPACE}+is|darasal)\b{_FIELD_GAP})?",
)
_NEXT_LABELED_NUMBER = re.compile(
    rf"{_FIELD_GAP}(?:(?:number|no\.?|id|ref(?:erence)?|code|field|is|hai)(?:\b|(?<=\.)){_FIELD_GAP}){{0,3}}[0-9]",
    re.IGNORECASE,
)


def _local_context(text: str, start: int, end: int) -> tuple[str, str]:
    return text[max(0, start - _CONTEXT_LIMIT):start], text[end:end + _CONTEXT_LIMIT]


def _has_context(patterns: tuple[re.Pattern[str], re.Pattern[str]], left: str, right: str) -> bool:
    before, after = patterns
    return before.search(left) is not None or after.match(right) is not None


def _has_number_label(patterns: tuple[re.Pattern[str], re.Pattern[str]], left: str, right: str) -> bool:
    before, after = patterns
    if before.search(left):
        return True
    label = after.match(right)
    # A label followed by another number belongs to the next field.
    return label is not None and _NEXT_LABELED_NUMBER.match(right, label.end()) is None


def _has_bank_account_context(left: str, right: str) -> bool:
    if _has_number_label(_NON_BANK_NUMBER_CONTEXT, left, right):
        return False
    if _has_number_label(_BANK_ACCOUNT_CONTEXT, left, right):
        return True

    # A generic account label needs banking evidence on the same side and in the same clause.
    left = _CLAUSE_BREAK.split(left)[-1]
    right = _CLAUSE_BREAK.split(right, maxsplit=1)[0]
    return _has_number_label(
        _GENERIC_ACCOUNT_CONTEXT,
        left if _BANKING_CUE.search(left) else "",
        right if _BANKING_CUE.search(right) else "",
    )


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

    for match in _BANK_ACCOUNT.finditer(text):
        if not 9 <= sum(char.isdigit() for char in match[0]) <= 18:
            continue
        start, end = match.span()
        left, right = _local_context(text, start, end)
        if _NUMBER_BEFORE.search(left) or _NUMBER_AFTER.match(right):
            continue
        if _has_bank_account_context(left, right):
            spans.append(Span("BANK_ACCOUNT", start, end))

    spans.sort(key=span_sort_key)
    return spans
