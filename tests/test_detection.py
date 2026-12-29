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


@pytest.mark.parametrize(
    "prefix, value, suffix",
    [
        ("🪪 Aadhaar no. (", "643826150972", "), please."),
        ("Please enter AADHAR: ", "6438-2615-0972", "!"),
        ("“", "6438 2615 0972", "” is my Aadhaar number."),
        ("Cafe\u0301 update: '", "6438\u00a02615\u202f0972", "' mera Adhar hai."),
    ],
)
def test_detect_aadhaar_with_local_label_and_exact_offsets(prefix, value, suffix):
    text = prefix + value + suffix
    spans = detect(text)

    assert spans == [Span("AADHAAR", len(prefix), len(prefix) + len(value))]
    assert text[spans[0].start : spans[0].end] == value


@pytest.mark.parametrize(
    "text",
    [
        "Aadhaar is pending. Stock serial 6438 2615 0972.",
        "The order reference 643826150972 is for Aadhaar verification.",
        "Aadhaar: account number 643826150972.",
        "Aadhaar 643826150972 is my order reference.",
        "Aadhaar number: XXXX-XXXX-0972.",
        "Aadhaar number: 6438261509727.",
        "Aadhaar number: 6438 2615 0972 1845.",
    ],
)
def test_aadhaar_skips_unrelated_partial_or_longer_numbers(text):
    assert detect(text) == []


def test_aadhaar_label_applies_to_its_field_among_other_numbers():
    prefix = "Order 351618074236, adhaar card: ("
    value = "6438 2615 0972"
    text = prefix + value + "), bank account 412795080356 and stock serial 468159087621."

    assert detect(text) == [Span("AADHAAR", len(prefix), len(prefix) + len(value))]


@pytest.mark.parametrize(
    "prefix, value, suffix",
    [
        ("🧾 VPA: ‘", "Rill.42_box-lid@quartzrail7", "’, thanks."),
        ("Wallet transfer to (", "tide_47@gliderdesk", ")."),
        ("", "reeds-12@pocketloom", " par payment bhejo."),
        ("The collect request went to ", "bay2@mintwharf", "."),
    ],
)
def test_detect_upi_with_local_payment_evidence(prefix, value, suffix):
    text = prefix + value + suffix
    spans = detect(text)

    assert spans == [Span("UPI", len(prefix), len(prefix) + len(value))]
    assert text[spans[0].start : spans[0].end] == value


@pytest.mark.parametrize(
    "text",
    [
        "Your payment failed. The delivery tag is dusk@platform.",
        "Payment is paused, dusk@platform is the shift tag.",
        "Shift tags dusk@wallet dawn@platform wallet@roster.",
        "Sample UPI ID: tide_47@gliderdesk.",
        "UPI: tide_47@gliderdesk is just a placeholder.",
        "UPI: tide..47@gliderdesk.",
        "UPI: tide_47@gliderdesk..invalid.",
        "UPI: tide_47@gliderdesk@elsewhere.",
        "UPI: tide_47@gliderdesk-name.",
        "UPI: tide_47@gliderdesk/receipt.",
    ],
)
def test_upi_skips_tags_examples_and_malformed_addresses(text):
    assert detect(text) == []


def test_payment_context_does_not_change_an_ordinary_email_to_upi():
    value = "receipts@example.org"
    prefix = "Payment receipt email: "

    assert detect(prefix + value + ".") == [Span("EMAIL", len(prefix), len(prefix) + len(value))]
