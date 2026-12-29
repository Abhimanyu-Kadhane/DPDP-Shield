import json
from unittest.mock import Mock

import pytest

from app import main
from app.schemas import ChatRequest

CHAT_URL = "/v1/chat/completions"
JSON_HEADERS = {"Content-Type": "application/json"}
VALIDATION_MARKER = "Validation checkpoint willow-tide."
NESTED_FIELD_VALUE = "phase3-extra-field@example.com"
REFUND_REQUEST = {
    "model": "mock",
    "messages": [
        {"role": "system", "content": f"{VALIDATION_MARKER} Summarize the refund issue."},
        {"role": "user", "content": "I emailed a@example.com twice."},
        {"role": "assistant", "content": "Did a@example.com reply?"},
        {
            "role": "user",
            "content": "  No. Ask b@example.com about ORD-4721.\nRefund of ₹500.  ",
        },
    ],
}


@pytest.fixture
def client(granted_client):
    with granted_client as test_client:
        yield test_client


@pytest.fixture
def provider(monkeypatch, caplog):
    caplog.set_level("DEBUG")
    spy = Mock()
    monkeypatch.setattr(main, "mock_chat_completion", spy)
    return spy


def assert_invalid_request(response):
    assert response.status_code == 400
    assert response.json() == {
        "error": {"code": "invalid_request", "message": "Invalid chat request."}
    }


def assert_validation_logs(caplog, *private_text):
    log_text = caplog.text
    for text in private_text:
        assert text not in log_text
    assert "validation error for ChatRequest" not in log_text
    assert "Traceback (most recent call last)" not in log_text
    assert all(record.exc_info is None and not record.exc_text for record in caplog.records)


@pytest.mark.parametrize(
    "headers", [JSON_HEADERS, {"CONTENT-TYPE": "Application/JSON; charset=utf-8"}]
)
def test_valid_conversation_returns_mock_completion(client, headers):
    response = client.post(CHAT_URL, headers=headers, json=REFUND_REQUEST)

    assert response.status_code == 200
    assert response.json() == {
        "model": "mock",
        "choices": [
            {"message": {"role": "assistant", "content": "The customer is waiting for a refund."}}
        ],
    }


def test_schema_preserves_message_roles_text_and_order():
    validated = ChatRequest.model_validate_json(json.dumps(REFUND_REQUEST))

    assert validated.model_dump() == REFUND_REQUEST


def test_accepts_empty_text_and_custom_role_order_without_a_user_message(client):
    messages = [{"role": "assistant", "content": ""}, {"role": "system", "content": " "}]

    response = client.post(CHAT_URL, json=REFUND_REQUEST | {"messages": messages})

    assert response.status_code == 200


def test_image_in_final_message_invalidates_the_entire_conversation(client, provider, caplog):
    image_message = {
        "role": "user",
        "content": [
            {"type": "text", "text": "Here is the receipt."},
            {"type": "image_url", "image_url": {"url": "https://example.com/receipt.png"}},
        ],
    }
    messages = [*REFUND_REQUEST["messages"], image_message]

    response = client.post(CHAT_URL, json=REFUND_REQUEST | {"messages": messages})

    assert_invalid_request(response)
    provider.assert_not_called()
    assert_validation_logs(caplog, VALIDATION_MARKER, "Here is the receipt.", "receipt.png")


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(REFUND_REQUEST | {"stream": False}, id="stream-false"),
        pytest.param(REFUND_REQUEST | {"tools": []}, id="tools"),
        pytest.param(REFUND_REQUEST | {"subject_id": "demo_001"}, id="subject-in-body"),
        pytest.param(REFUND_REQUEST | {"purpose": "support_summary"}, id="purpose-in-body"),
        pytest.param(REFUND_REQUEST | {"model": "other"}, id="unknown-model"),
        pytest.param(REFUND_REQUEST | {"messages": []}, id="empty-messages"),
        pytest.param(REFUND_REQUEST | {"messages": {}}, id="messages-object"),
        pytest.param({"messages": REFUND_REQUEST["messages"]}, id="missing-model"),
        pytest.param({"model": "mock"}, id="missing-messages"),
    ],
)
def test_rejects_invalid_request_fields(client, payload, provider, caplog):
    assert_invalid_request(client.post(CHAT_URL, json=payload))
    provider.assert_not_called()
    assert_validation_logs(caplog, VALIDATION_MARKER, "a@example.com", "ORD-4721")


@pytest.mark.parametrize(
    "message",
    [
        pytest.param({"role": "tool", "content": "Refund?"}, id="invalid-role"),
        pytest.param(
            {"role": "assistant", "content": "Refund?", "name": NESTED_FIELD_VALUE},
            id="extra-field",
        ),
        pytest.param({"content": "Refund?"}, id="missing-role"),
        pytest.param({"role": "system"}, id="missing-content"),
    ],
)
def test_rejects_invalid_fields_in_conversation_history(client, message, provider, caplog):
    messages = REFUND_REQUEST["messages"].copy()
    messages[2] = message

    assert_invalid_request(client.post(CHAT_URL, json=REFUND_REQUEST | {"messages": messages}))
    provider.assert_not_called()
    assert_validation_logs(caplog, VALIDATION_MARKER, NESTED_FIELD_VALUE, "ORD-4721")


@pytest.mark.parametrize("content", [42, False, None, {"text": "Refund?"}, ["Refund?"]])
def test_rejects_non_string_content(client, content, provider):
    messages = [{"role": "user", "content": content}]

    assert_invalid_request(client.post(CHAT_URL, json=REFUND_REQUEST | {"messages": messages}))
    provider.assert_not_called()


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(b"{", id="malformed-json"),
        pytest.param(
            b'{"model":"mock","messages":[{"role":"user","content":"\xff"}]}',
            id="invalid-utf8",
        ),
        pytest.param(b"[]", id="top-level-array"),
        pytest.param(b'"refund"', id="top-level-string"),
        pytest.param(b"null", id="top-level-null"),
    ],
)
def test_rejects_invalid_json_bodies(client, body, provider):
    assert_invalid_request(client.post(CHAT_URL, headers=JSON_HEADERS, content=body))
    provider.assert_not_called()


@pytest.mark.parametrize(
    "headers", [{}, {"Content-Type": "text/plain"}, {"Content-Type": "application/problem+json"}]
)
@pytest.mark.parametrize(
    "body", [b"{", json.dumps(REFUND_REQUEST)], ids=["malformed-json", "valid-json"]
)
def test_rejects_unsupported_media_types(client, headers, body, provider, caplog):
    response = client.post(CHAT_URL, headers=headers, content=body)

    assert response.status_code == 415
    assert response.json() == {
        "error": {
            "code": "unsupported_media_type",
            "message": "Content-Type must be application/json.",
        }
    }
    provider.assert_not_called()
    assert_validation_logs(caplog, VALIDATION_MARKER, "a@example.com", "ORD-4721")


def test_invalid_request_keeps_submitted_content_out_of_responses_and_logs(client, provider, caplog):
    identifier = "phase3-validation-error@example.com"
    marker = "Rejected body checkpoint silver-acorn"
    body_text = f"{marker}: refund for {identifier}."
    messages = [{"role": "user", "content": {"text": body_text}}]

    response = client.post(CHAT_URL, json=REFUND_REQUEST | {"messages": messages})

    assert_invalid_request(response)
    provider.assert_not_called()
    assert identifier not in response.text
    assert marker not in response.text
    assert_validation_logs(caplog, identifier, marker, body_text)
