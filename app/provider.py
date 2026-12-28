def mock_chat_completion(request: dict[str, object]) -> dict[str, str]:
    """Return a fixed synthetic assistant reply for any chat request."""
    return {
        "role": "assistant",
        "content": "The customer is waiting for a refund.",
    }
