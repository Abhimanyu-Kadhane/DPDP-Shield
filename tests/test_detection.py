import pytest

from app.detection import Category, Span, detect


@pytest.mark.parametrize(
    "category, identifier",
    [
        ("EMAIL", "a@example.com"),
        ("EMAIL", "first.last@example.com"),
        ("EMAIL", "support+refund@example.co.in"),
        ("EMAIL", "user_name@example.org"),
        ("MOBILE", "9876543210"),
        ("MOBILE", "+919876543210"),
        ("MOBILE", "+91 9876543210"),
        ("MOBILE", "+91-9876543210"),
        ("MOBILE", "98765 43210"),
        ("MOBILE", "98765-43210"),
        ("PAN", "ABCDE1234F"),
        ("PAN", "abcde1234f"),
        ("PAN", "AbCdE1234f"),
    ],
)
def test_detect_supported_format_with_punctuation(category: Category, identifier: str):
    text = f"({identifier}),"

    spans = detect(text)

    assert spans == [Span(category, 1, 1 + len(identifier))]
    assert text[spans[0].start : spans[0].end] == identifier


@pytest.mark.parametrize(
    "text, expected",
    [
        ("😕 Refund pending. Email a@example.com, order ORD-4721.", Span("EMAIL", 24, 37)),
        ("  Cafe\u0301 ☕ a@example.com", Span("EMAIL", 10, 23)),
    ],
)
def test_detect_uses_original_character_offsets(text: str, expected: Span):
    spans = detect(text)

    assert spans == [expected]
    assert text[spans[0].start : spans[0].end] == "a@example.com"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Refund pending for ORD-4721.",
        "a@example",
        "a@sub..example.com",
        "a@example.com..in",
        ".a@example.com",
        "a.@example.com",
        "a..b@example.com",
        "19876543210",
        "98765-432101",
        "5876543210",
        "9876543210REF",
        "REF+91-98765-43210",
        "XABCDE1234F",
        "ABCDE1234FX",
        "9８７６５４３２１０",
        "ABCDE１２３４F",
    ],
)
def test_detect_returns_no_spans_for_clean_or_unsupported_text(text: str):
    assert detect(text) == []


def test_detect_returns_multiple_categories_in_text_order():
    text = "ABCDE1234F; +91-98765 43210; a@example.com."

    assert detect(text) == [
        Span("PAN", 0, 10),
        Span("MOBILE", 12, 27),
        Span("EMAIL", 29, 42),
    ]


def test_detect_keeps_repeated_occurrences():
    assert detect("a@example.com, a@example.com") == [
        Span("EMAIL", 0, 13),
        Span("EMAIL", 15, 28),
    ]


def test_detect_keeps_overlapping_candidates_longest_first():
    assert detect("ABCDE1234F@example.com") == [
        Span("EMAIL", 0, 22),
        Span("PAN", 0, 10),
    ]
