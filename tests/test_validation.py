import json
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app import main
from app.schemas import ChatRequest

CHAT_URL = "/v1/chat/completions"
JSON_HEADERS = {"Content-Type": "application/json"}
REFUND_REQUEST = {
    "model": "mock",
    "messages": [
        {"role": "system", "content": "Summarize the refund issue."},
        {"role": "user", "content": "I emailed a@example.com twice."},
        {"role": "assistant", "content": "Did a@example.com reply?"},
        {
            "role": "user",
            "content": "  No. Ask b@example.com about ORD-4721.\nRefund of ₹500.  ",
        },
    ],
}


@pytest.fixture
def client():
    with TestClient(main.app) as test_client:
        yield test_client


def assert_invalid_request(response):
    assert response.status_code == 400
    assert response.json() == {
        "error": {"code": "invalid_request", "message": "Invalid chat request."}
    }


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


def test_image_in_final_message_invalidates_the_entire_conversation(client, monkeypatch):
    provider = Mock()
    monkeypatch.setattr(main, "mock_chat_completion", provider)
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


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(REFUND_REQUEST | {"stream": False}, id="stream-false"),
        pytest.param(REFUND_REQUEST | {"tools": []}, id="tools"),
        pytest.param(REFUND_REQUEST | {"model": "other"}, id="unknown-model"),
        pytest.param(REFUND_REQUEST | {"messages": []}, id="empty-messages"),
        pytest.param(REFUND_REQUEST | {"messages": {}}, id="messages-object"),
        pytest.param({"messages": REFUND_REQUEST["messages"]}, id="missing-model"),
        pytest.param({"model": "mock"}, id="missing-messages"),
    ],
)
def test_rejects_invalid_request_fields(client, payload):
    assert_invalid_request(client.post(CHAT_URL, json=payload))


@pytest.mark.parametrize(
    "message",
    [
        pytest.param({"role": "tool", "content": "Refund?"}, id="invalid-role"),
        pytest.param({"role": "assistant", "content": "Refund?", "name": "agent"}, id="extra-field"),
        pytest.param({"content": "Refund?"}, id="missing-role"),
        pytest.param({"role": "system"}, id="missing-content"),
    ],
)
def test_rejects_invalid_fields_in_conversation_history(client, message):
    messages = REFUND_REQUEST["messages"].copy()
    messages[2] = message

    assert_invalid_request(client.post(CHAT_URL, json=REFUND_REQUEST | {"messages": messages}))


@pytest.mark.parametrize("content", [42, False, None, {"text": "Refund?"}, ["Refund?"]])
def test_rejects_non_string_content(client, content):
    messages = [{"role": "user", "content": content}]

    assert_invalid_request(client.post(CHAT_URL, json=REFUND_REQUEST | {"messages": messages}))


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
def test_rejects_invalid_json_bodies(client, body):
    assert_invalid_request(client.post(CHAT_URL, headers=JSON_HEADERS, content=body))


@pytest.mark.parametrize(
    "headers", [{}, {"Content-Type": "text/plain"}, {"Content-Type": "application/problem+json"}]
)
@pytest.mark.parametrize(
    "body", [b"{", json.dumps(REFUND_REQUEST)], ids=["malformed-json", "valid-json"]
)
def test_rejects_unsupported_media_types(client, headers, body):
    response = client.post(CHAT_URL, headers=headers, content=body)

    assert response.status_code == 415
    assert response.json() == {
        "error": {
            "code": "unsupported_media_type",
            "message": "Content-Type must be application/json.",
        }
    }


def test_invalid_request_keeps_submitted_identifiers_out_of_responses_and_logs(client, caplog):
    caplog.set_level("DEBUG")
    identifier = "dpdp-task12-refund-4711@example.com"
    messages = [{"role": "user", "content": {"text": identifier}}]

    response = client.post(CHAT_URL, json=REFUND_REQUEST | {"messages": messages})

    assert_invalid_request(response)
    assert identifier not in response.text
    assert identifier not in caplog.text
