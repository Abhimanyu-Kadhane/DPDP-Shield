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
    bank_prefix = prefix + value + "), bank account "
    bank_number = "412795080356"
    text = bank_prefix + bank_number + " and stock serial 468159087621."

    assert detect(text) == [
        Span("AADHAAR", len(prefix), len(prefix) + len(value)),
        Span("BANK_ACCOUNT", len(bank_prefix), len(bank_prefix) + len(bank_number)),
    ]


def test_adar_is_not_an_aadhaar_label():
    assert detect("Adar 456712349012") == []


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


@pytest.mark.parametrize(
    "prefix, number, suffix",
    [
        ("🧾 Settlement a/c no. (", "004519283", "), please."),
        ("Savings account ", "0445\u202f9208-6137", "."),
        ("“", "006431870269541285", "” mera bank khata hai."),
        ("The mandate is for acct ", "512087316924", "."),
    ],
)
def test_detect_bank_account_with_local_context_and_original_offsets(prefix, number, suffix):
    text = prefix + number + suffix
    assert detect(text) == [Span("BANK_ACCOUNT", len(prefix), len(prefix) + len(number))]


def test_same_digits_as_bank_account_order_and_corrected_field():
    number = "006314882793"
    prefix = "Bank account "

    assert detect(prefix + number + ".") == [Span("BANK_ACCOUNT", len(prefix), len(prefix) + len(number))]
    assert detect(f"Order reference {number}.") == []
    assert detect(prefix + number + ", but it's an order reference.") == []


def test_bank_account_label_belongs_to_its_own_numeric_field():
    prefix = "Stock serial 512087316924 bank account: "
    number = "0037 4562 9118"
    text = prefix + number + ", tracking ID 403892701650."

    assert detect(text) == [Span("BANK_ACCOUNT", len(prefix), len(prefix) + len(number))]


@pytest.mark.parametrize(
    "text",
    [
        "Please use the customer account 012005976328 for this refund.",
        "The bank app lists profile account 012005976328 under settings.",
        "My bank confirmed the transfer. Account number 012005976328 is optional.",
        "Bank account: •••• 1048.",
        "Bank account: XXXX 004519283.",
        "Bank account: 0045192837218336279.",
        "Bank account: 004519283 4517.",
        "Bank account: 0037 4562\n9118.",
        "Bank account: 004519283/19.",
    ],
)
def test_bank_account_rejects_ambiguous_partial_or_extended_numbers(text):
    assert detect(text) == []


def test_mobile_shaped_bank_account_retains_both_candidates():
    text = "Bank account: 84632-59715."

    assert detect(text) == [Span("BANK_ACCOUNT", 14, 25), Span("MOBILE", 14, 25)]
