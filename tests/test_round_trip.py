from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app import main

CHAT_URL = "/v1/chat/completions"


@pytest.fixture
def gateway(monkeypatch):
    provider = Mock()
    monkeypatch.setattr(main, "mock_chat_completion", provider)
    with TestClient(main.app) as client:
        yield client, provider


def post_user_message(client, content):
    return client.post(
        CHAT_URL, json={"model": "mock", "messages": [{"role": "user", "content": content}]}
    )


def test_round_trip_transforms_all_roles_and_reuses_tokens_in_reply(gateway):
    client, provider = gateway
    provider.return_value = {
        "role": "assistant",
        "content": "For ORD-4721, ask [EMAIL_2], a@example.com, or c@example.com.",
        "metadata": {"model": "internal", "contact": "metadata@example.com"},
    }

    response = client.post(
        CHAT_URL,
        json={
            "model": "mock",
            "messages": [
                {"role": "system", "content": "Customer PAN is ABCDE1234F."},
                {"role": "user", "content": "I emailed a@example.com twice."},
                {"role": "assistant", "content": "Did a@example.com reply?"},
                {
                    "role": "user",
                    "content": "No. Ask b@example.com or call 9876543210 about ORD-4721.",
                },
            ],
        },
    )

    provider.assert_called_once_with(
        {
            "model": "mock",
            "messages": [
                {"role": "system", "content": "Customer PAN is [PAN_1]."},
                {"role": "user", "content": "I emailed [EMAIL_1] twice."},
                {"role": "assistant", "content": "Did [EMAIL_1] reply?"},
                {
                    "role": "user",
                    "content": "No. Ask [EMAIL_2] or call [MOBILE_1] about ORD-4721.",
                },
            ],
        }
    )
    assert response.status_code == 200
    assert response.json() == {
        "model": "mock",
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": "For ORD-4721, ask [EMAIL_2], [EMAIL_1], or [EMAIL_3].",
                }
            }
        ],
    }


def test_local_mask_mode_applies_to_request_and_reply(gateway, monkeypatch):
    client, provider = gateway
    monkeypatch.setattr(main, "TRANSFORMATION_MODE", "mask")
    provider.return_value = {
        "role": "assistant",
        "content": "Ask b@example.com to check PAN ABCDE1234F or call 9876543210.",
    }

    response = post_user_message(client, "Email a@example.com or call 9876543210.")

    provider.assert_called_once_with(
        {
            "model": "mock",
            "messages": [{"role": "user", "content": "Email [EMAIL] or call [MOBILE]."}],
        }
    )
    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"] == (
        "Ask [EMAIL] to check PAN [PAN] or call [MOBILE]."
    )


def test_token_numbering_restarts_for_each_http_request(gateway):
    client, provider = gateway
    provider.return_value = {"role": "assistant", "content": "Ask c@example.com."}

    for email in ("a@example.com", "b@example.com"):
        response = post_user_message(client, f"I emailed {email}.")

        assert provider.call_args.args[0]["messages"] == [
            {"role": "user", "content": "I emailed [EMAIL_1]."}
        ]
        assert response.status_code == 200
        assert response.json()["choices"][0]["message"]["content"] == "Ask [EMAIL_2]."

    assert provider.call_count == 2


@pytest.mark.parametrize(
    "reply, error",
    [
        pytest.param(None, RuntimeError("Provider error: a@example.com"), id="exception"),
        pytest.param(None, None, id="missing-message"),
        pytest.param({"role": "user", "content": "a@example.com"}, None, id="wrong-role"),
        pytest.param({"role": "assistant", "content": ["a@example.com"]}, None, id="non-text"),
        pytest.param(
            {"role": "assistant", "content": "a@example.com\ud800"}, None, id="invalid-unicode"
        ),
    ],
)
def test_provider_failure_returns_fixed_gateway_error(gateway, reply, error):
    client, provider = gateway
    provider.return_value = reply
    provider.side_effect = error

    response = post_user_message(client, "Refund for ORD-4721.")

    assert provider.call_count == 1
    assert response.status_code == 502
    assert response.json() == {
        "error": {
            "code": "provider_failure",
            "message": "Provider failed to return a usable reply.",
        }
    }


@pytest.mark.parametrize(
    "failing_text, code, message, provider_calls",
    [
        pytest.param(
            "Ask a@example.com.",
            "request_processing_failed",
            "Could not process the chat request.",
            0,
            id="request",
        ),
        pytest.param(
            "Ask b@example.com.",
            "reply_processing_failed",
            "Could not process the provider reply.",
            1,
            id="reply",
        ),
    ],
)
def test_transformation_failures_return_stage_specific_errors(
    gateway, monkeypatch, failing_text, code, message, provider_calls
):
    client, provider = gateway
    provider.return_value = {"role": "assistant", "content": "Ask b@example.com."}
    transform_text = main.Transformer.transform_text

    def fail_on_selected_text(transformer, text):
        if text == failing_text:
            raise RuntimeError(text)
        return transform_text(transformer, text)

    monkeypatch.setattr(main.Transformer, "transform_text", fail_on_selected_text)

    response = post_user_message(client, "Ask a@example.com.")

    assert provider.call_count == provider_calls
    assert response.status_code == 500
    assert response.json() == {"error": {"code": code, "message": message}}
