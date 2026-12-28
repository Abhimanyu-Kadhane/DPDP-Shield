from copy import deepcopy
from unittest.mock import Mock

from app.provider import mock_chat_completion


def test_mock_chat_completion_accepts_refund_conversation():
    request: dict[str, object] = {
        "model": "mock",
        "messages": [
            {"role": "system", "content": "Summarize the refund issue."},
            {"role": "user", "content": "I emailed a@example.com twice."},
            {"role": "assistant", "content": "Did a@example.com reply?"},
            {"role": "user", "content": "No. Ask b@example.com about ORD-4721."},
        ],
    }
    original_request = deepcopy(request)
    provider = Mock(wraps=mock_chat_completion)

    reply = provider(request)

    assert reply == {
        "role": "assistant",
        "content": "The customer is waiting for a refund.",
    }
    assert provider.call_count == 1
    assert provider.call_args.args[0] is request
    assert request == original_request
