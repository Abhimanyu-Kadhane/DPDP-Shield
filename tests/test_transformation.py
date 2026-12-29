from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import Mock

import pytest

from app import transformation
from app.detection import Span
from app.policy import PolicyBlocked
from app.schemas import ChatMessage
from app.transformation import Mode, Transformer, _resolve_overlaps


@pytest.mark.parametrize(
    "mode, first, repeated, second",
    [
        ("tokenize", "[EMAIL_1]", "[EMAIL_1]", "[EMAIL_2]"),
        ("mask", "[EMAIL]", "[EMAIL]", "[EMAIL]"),
    ],
)
def test_transforms_complete_refund_conversation(
    mode: Mode, first: str, repeated: str, second: str
):
    messages = [
        ChatMessage(role="system", content="Summarize the refund issue."),
        ChatMessage(role="user", content="I emailed a@example.com twice."),
        ChatMessage(role="assistant", content="Did a@example.com reply?"),
        ChatMessage(role="user", content="No. Ask b@example.com about ORD-4721."),
    ]
    original = [message.model_copy() for message in messages]

    transformed = Transformer(mode).transform_messages(messages)

    assert transformed == [
        ChatMessage(role="system", content="Summarize the refund issue."),
        ChatMessage(role="user", content=f"I emailed {first} twice."),
        ChatMessage(role="assistant", content=f"Did {repeated} reply?"),
        ChatMessage(role="user", content=f"No. Ask {second} about ORD-4721."),
    ]
    assert messages == original
    assert transformed is not messages
    for source, result in zip(messages, transformed, strict=True):
        assert result is not source


def test_tokenizes_refund_example_in_one_message():
    text = (
        "Refund abhi tak nahi aaya. I emailed a@example.com twice. "
        "Please ask a@example.com to check with b@example.com."
    )

    assert Transformer().transform_text(text) == (
        "Refund abhi tak nahi aaya. I emailed [EMAIL_1] twice. "
        "Please ask [EMAIL_1] to check with [EMAIL_2]."
    )


@pytest.mark.parametrize(
    "mode, expected",
    [
        (
            "tokenize",
            ["[PAN_1], [MOBILE_1], [EMAIL_1].", "[EMAIL_2], [MOBILE_1], [PAN_1]."],
        ),
        ("mask", ["[PAN], [MOBILE], [EMAIL].", "[EMAIL], [MOBILE], [PAN]."]),
    ],
)
def test_transforms_multiple_categories_including_system_messages(
    mode: Mode, expected: list[str]
):
    messages = [
        ChatMessage(role="system", content="ABCDE1234F, 9876543210, a@example.com."),
        ChatMessage(role="user", content="b@example.com, 9876543210, ABCDE1234F."),
    ]

    transformed = Transformer(mode).transform_messages(messages)

    assert [message.content for message in transformed] == expected


def test_tokenization_uses_exact_mobile_format():
    text = "9876543210 / +91 9876543210 / 9876543210"

    assert Transformer().transform_text(text) == "[MOBILE_1] / [MOBILE_2] / [MOBILE_1]"


@pytest.mark.parametrize(
    "text, expected",
    [
        (
            " \t😕 Refund ₹500.\nEmail (a@example.com), order ORD-4721.\n"
            "Call +91-98765-43210!  ",
            " \t😕 Refund ₹500.\nEmail ([EMAIL_1]), order ORD-4721.\n"
            "Call [MOBILE_1]!  ",
        ),
        ("", ""),
        (
            " \nCheck ORD-4721 (₹500) and [EMAIL_1].  ",
            " \nCheck ORD-4721 (₹500) and [EMAIL_1].  ",
        ),
    ],
)
def test_reconstructs_original_text_around_replacements(text: str, expected: str):
    assert Transformer().transform_text(text) == expected


def test_resolves_overlap_unions_and_keeps_adjacent_spans_separate():
    spans = [
        Span("EMAIL", 0, 8),
        Span("EMAIL", 0, 8),
        Span("PAN", 1, 3),
        Span("MOBILE", 5, 10),
        Span("PAN", 9, 12),
        Span("EMAIL", 12, 15),
        Span("EMAIL", 14, 17),
        Span("EMAIL", 17, 19),
    ]
    original = spans.copy()

    regions = _resolve_overlaps(spans)

    assert [(region.start, region.end, region.categories) for region in regions] == [
        (0, 12, frozenset({"EMAIL", "PAN", "MOBILE"})),
        (12, 17, frozenset({"EMAIL"})),
        (17, 19, frozenset({"EMAIL"})),
    ]
    assert spans == original


@pytest.mark.parametrize(
    "blocked_span",
    [Span("PAN", 4, 8), Span("PAN", 6, 12)],
    ids=["contained", "extends-past-first-span"],
)
def test_block_checks_original_candidates_before_resolving_overlaps(monkeypatch, blocked_span):
    text = "abcdefghijkl"
    detector = Mock(return_value=[Span("EMAIL", 0, 8), blocked_span])
    resolve = Mock(wraps=_resolve_overlaps)
    monkeypatch.setattr(transformation, "_resolve_overlaps", resolve)
    transformer = Transformer(detector=detector, policy={"EMAIL": "mask", "PAN": "block"})

    with pytest.raises(PolicyBlocked) as error:
        transformer.transform_text(text)

    assert error.value.args == ()
    detector.assert_called_once_with(text)
    resolve.assert_not_called()


def test_nonblocked_mixed_policy_overlap_redacts_union_without_allocating_tokens():
    text = "|abcdefghijklmn,op|"
    spans = [Span("EMAIL", 1, 9), Span("PAN", 7, 13), Span("PAN", 13, 15), Span("EMAIL", 16, 18)]
    transformer = Transformer(detector=lambda _: spans, policy={"EMAIL": "mask", "PAN": "tokenize"})

    assert transformer.transform_text(text) == "|[REDACTED][PAN_1],[EMAIL]|"
    assert transformer._tokens == {("PAN", "mn"): "[PAN_1]"}


@pytest.mark.parametrize(
    "mode, expected",
    [
        ("tokenize", "[REDACTED], [EMAIL_1], [PAN_1]."),
        ("mask", "[REDACTED], [EMAIL], [PAN]."),
    ],
)
def test_redacts_full_conflicting_overlap_without_using_token_numbers(
    mode: Mode, expected: str
):
    text = "ABCDE1234F@example.com, a@example.com, ABCDE1234F."

    assert Transformer(mode).transform_text(text) == expected


@pytest.mark.parametrize("mode, label", [("tokenize", "[UPI_1]"), ("mask", "[UPI]")])
def test_upi_with_pan_local_part_redacts_the_full_union(mode: Mode, label: str):
    text = "Pay QTFPR3847K@copperrail. VPA: jade@copperrail."

    assert Transformer(mode).transform_text(text) == f"Pay [REDACTED]. VPA: {label}."


@pytest.mark.parametrize("mode, label", [("tokenize", "[BANK_ACCOUNT_1]"), ("mask", "[BANK_ACCOUNT]")])
def test_bank_account_mobile_overlap_preserves_full_union_in_both_modes(mode: Mode, label: str):
    text = "Bank account: 84632-59715. Savings account: 004519283."

    assert Transformer(mode).transform_text(text) == f"Bank account: [REDACTED]. Savings account: {label}."


def test_transformer_retains_state_across_calls():
    transformer = Transformer()
    assert transformer.transform_text("a@example.com") == "[EMAIL_1]"

    messages = [ChatMessage(role="assistant", content="a@example.com or b@example.com?")]
    assert transformer.transform_messages(messages) == [
        ChatMessage(role="assistant", content="[EMAIL_1] or [EMAIL_2]?")
    ]

    assert transformer.transform_text("c@example.com and a@example.com") == (
        "[EMAIL_3] and [EMAIL_1]"
    )
    assert transformer.transform_text("c@example.com") == "[EMAIL_3]"
    assert Transformer().transform_text("c@example.com") == "[EMAIL_1]"


def test_simultaneous_conversations_have_independent_numbering():
    first_turns_done = Barrier(2, timeout=5)

    def transform_conversation(first: str, second: str) -> list[ChatMessage]:
        transformer = Transformer()
        opening = transformer.transform_messages(
            [ChatMessage(role="user", content=f"First {first}.")]
        )
        first_turns_done.wait()
        followup = transformer.transform_messages(
            [ChatMessage(role="assistant", content=f"Then {second} and {first}.")]
        )
        return opening + followup

    with ThreadPoolExecutor(max_workers=2) as executor:
        left = executor.submit(transform_conversation, "a@example.com", "b@example.com")
        right = executor.submit(transform_conversation, "b@example.com", "a@example.com")

        for conversation in (left, right):
            assert conversation.result(timeout=10) == [
                ChatMessage(role="user", content="First [EMAIL_1]."),
                ChatMessage(role="assistant", content="Then [EMAIL_2] and [EMAIL_1]."),
            ]


def test_rejects_unsupported_mode():
    with pytest.raises(ValueError, match="mode must be 'mask' or 'tokenize'"):
        Transformer("replace")
