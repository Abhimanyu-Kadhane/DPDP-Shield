from unittest.mock import Mock, call

import pytest

from app import main, transformation

CHAT_URL = "/v1/chat/completions"
PROVIDER_FAILURE_MARKER = "Provider failure checkpoint amber-sparrow"
PROVIDER_FAILURE_EMAIL = "phase3-provider-error@example.com"
PROVIDER_FAILURE_DETAIL = f"{PROVIDER_FAILURE_MARKER}: {PROVIDER_FAILURE_EMAIL}"


@pytest.fixture
def provider(monkeypatch, caplog):
    caplog.set_level("DEBUG")
    spy = Mock()
    monkeypatch.setattr(main, "mock_chat_completion", spy)
    return spy


@pytest.fixture
def gateway(provider, granted_client):
    with granted_client as client:
        yield client, provider


def post_user_message(client, content):
    return client.post(
        CHAT_URL, json={"model": "mock", "messages": [{"role": "user", "content": content}]}
    )


def assert_logs_exclude(caplog, *private_text):
    log_text = caplog.text
    for text in private_text:
        assert text not in log_text
    assert "Traceback (most recent call last)" not in log_text
    assert all(record.exc_info is None and not record.exc_text for record in caplog.records)


def assert_error_excludes(response, caplog, *private_text):
    for text in private_text:
        assert text not in response.text
    assert_logs_exclude(caplog, *private_text)


def fail_detection_on(monkeypatch, failing_text, detail):
    detect = transformation.detect
    completed = []

    def detect_or_fail(text):
        if text == failing_text:
            raise RuntimeError(detail)
        spans = detect(text)
        completed.append(text)
        return spans

    detector = Mock(side_effect=detect_or_fail)
    monkeypatch.setattr(transformation, "detect", detector)
    return detector, completed


def test_round_trip_transforms_all_roles_and_reuses_tokens_in_reply(gateway, caplog):
    client, provider = gateway
    request_marker = "Refund checkpoint cedar-orbit."
    reply_marker = "Reply checkpoint cobalt-kite"
    pan = "ABCDE1234F"
    mobile = "9876543210"
    owner = "phase3-owner@example.com"
    backup = "phase3-backup@example.com"
    new_contact = "phase3-reply@example.com"
    metadata_contact = "phase3-metadata@example.com"
    metadata_model = "provider-private-metadata-ember"
    reply_text = f"{reply_marker} for ORD-4721: ask [EMAIL_2], {owner}, or {new_contact}."
    sanitized_reply = f"{reply_marker} for ORD-4721: ask [EMAIL_2], [EMAIL_1], or [EMAIL_3]."
    provider.return_value = {
        "role": "assistant",
        "content": reply_text,
        "metadata": {"model": metadata_model, "contact": metadata_contact},
    }
    messages = [
        {"role": "system", "content": f"{request_marker} Customer PAN is {pan}."},
        {"role": "user", "content": f"I emailed {owner} twice."},
        {"role": "assistant", "content": f"Did {owner} reply?"},
        {"role": "user", "content": f"No. Ask {backup} or call {mobile} about ORD-4721."},
    ]
    provider_messages = [
        {"role": "system", "content": f"{request_marker} Customer PAN is [PAN_1]."},
        {"role": "user", "content": "I emailed [EMAIL_1] twice."},
        {"role": "assistant", "content": "Did [EMAIL_1] reply?"},
        {"role": "user", "content": "No. Ask [EMAIL_2] or call [MOBILE_1] about ORD-4721."},
    ]

    response = client.post(CHAT_URL, json={"model": "mock", "messages": messages})

    provider.assert_called_once_with({"model": "mock", "messages": provider_messages})
    assert response.status_code == 200
    assert response.json() == {
        "model": "mock",
        "choices": [{"message": {"role": "assistant", "content": sanitized_reply}}],
    }
    assert_logs_exclude(
        caplog,
        *(message["content"] for message in messages + provider_messages),
        request_marker,
        pan,
        mobile,
        owner,
        backup,
        "ORD-4721",
        reply_marker,
        reply_text,
        sanitized_reply,
        new_contact,
        metadata_contact,
        metadata_model,
        "[PAN_1]",
        "[MOBILE_1]",
        "[EMAIL_1]",
        "[EMAIL_2]",
        "[EMAIL_3]",
    )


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


@pytest.mark.parametrize("mode, pan_label", [("mask", "[PAN]"), ("tokenize", "[PAN_1]")])
def test_category_actions_override_global_mode_and_reuse_tokens(
    monkeypatch, provider, granted_client, mode, pan_label,
):
    monkeypatch.setenv(main.CATEGORY_POLICY_ENV, '{"EMAIL":"mask","MOBILE":"tokenize"}')
    monkeypatch.setattr(main, "TRANSFORMATION_MODE", mode)
    provider.return_value = {
        "role": "assistant", "content": "Email a@example.com. Call 9876543210 or 8765432109.",
    }
    messages = [
        {"role": "system", "content": "Customer PAN is ABCDE1234F."},
        {"role": "user", "content": "Email a@example.com or call 9876543210."},
        {"role": "assistant", "content": "Did 9876543210 respond?"},
    ]

    with granted_client as client:
        response = client.post(CHAT_URL, json={"model": "mock", "messages": messages})

    provider.assert_called_once_with({
        "model": "mock",
        "messages": [
            {"role": "system", "content": f"Customer PAN is {pan_label}."},
            {"role": "user", "content": "Email [EMAIL] or call [MOBILE_1]."},
            {"role": "assistant", "content": "Did [MOBILE_1] respond?"},
        ],
    })
    assert response.status_code == 200
    assert response.json() == {
        "model": "mock",
        "choices": [{"message": {
            "role": "assistant", "content": "Email [EMAIL]. Call [MOBILE_1] or [MOBILE_2].",
        }}],
    }


@pytest.mark.parametrize("blocked_index", [0, 1, 2], ids=["system", "assistant", "final-user"])
def test_blocked_message_prevents_provider_call(monkeypatch, provider, granted_client, caplog, blocked_index):
    monkeypatch.setenv(main.CATEGORY_POLICY_ENV, '{"EMAIL":"mask","PAN":"block"}')
    detector = Mock(wraps=transformation.detect)
    monkeypatch.setattr(transformation, "detect", detector)
    request_marker = "Request checkpoint amber-lark"
    blocked_marker = "Blocked checkpoint birch-slate"
    email = "phase5-request@example.com"
    pan = "ABCDE1234F"
    messages = [
        {"role": "system", "content": f"{request_marker}: email {email}."},
        {"role": "assistant", "content": "The refund is pending."},
        {"role": "user", "content": "Check ORD-4721."},
    ]
    messages[blocked_index]["content"] += f" {blocked_marker}: PAN {pan}."
    attempted_override = '{"PAN":"mask"}'

    with granted_client as client:
        response = client.post(
            CHAT_URL,
            json={"model": "mock", "messages": messages},
            params={"category_policy": attempted_override},
            headers={"X-DPDP-Category-Policy": attempted_override},
        )

    assert detector.call_args_list == [call(message["content"]) for message in messages[:blocked_index + 1]]
    provider.assert_not_called()
    assert response.status_code == 403
    assert response.json() == {
        "error": {"code": "request_blocked", "message": "Request blocked by local policy."},
    }
    assert_error_excludes(
        response, caplog, request_marker, blocked_marker, email, pan, "[EMAIL]",
        *(message["content"] for message in messages),
    )


def test_blocked_provider_reply_withholds_text_and_metadata(monkeypatch, provider, granted_client, caplog):
    monkeypatch.setenv(main.CATEGORY_POLICY_ENV, '{"EMAIL":"mask","PAN":"block"}')
    request_marker = "Request checkpoint indigo-dune"
    reply_marker = "Reply checkpoint copper-fern"
    email = "phase5-dispatch@example.com"
    pan = "ABCDE1234F"
    metadata = "phase5-provider-metadata@example.com"
    request_text = f"{request_marker}: ask {email}."
    reply_text = f"{reply_marker}: PAN {pan}."
    provider.return_value = {"role": "assistant", "content": reply_text, "metadata": metadata}

    with granted_client as client:
        response = post_user_message(client, request_text)

    provider.assert_called_once_with({
        "model": "mock", "messages": [{"role": "user", "content": f"{request_marker}: ask [EMAIL]."}],
    })
    assert response.status_code == 403
    assert response.json() == {
        "error": {"code": "reply_blocked", "message": "Provider reply withheld by local policy."},
    }
    assert_error_excludes(
        response, caplog, request_text, reply_text, request_marker, reply_marker, email, pan, metadata, "[EMAIL]",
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
    "mode, aadhaar_label, upi_label, new_upi_label",
    [
        ("tokenize", "[AADHAAR_1]", "[UPI_1]", "[UPI_2]"),
        ("mask", "[AADHAAR]", "[UPI]", "[UPI]"),
    ],
)
def test_aadhaar_and_upi_transform_request_and_reply(
    gateway, monkeypatch, mode, aadhaar_label, upi_label, new_upi_label,
):
    client, provider = gateway
    monkeypatch.setattr(main, "TRANSFORMATION_MODE", mode)
    aadhaar = "2735 8104 6297"
    upi = "jute.6@cinderway"
    provider.return_value = {
        "role": "assistant",
        "content": f"Aadhaar: {aadhaar}. VPA: {upi}. Pay gully@cinderway.",
    }

    response = post_user_message(client, f"Aadhaar: ({aadhaar}). Pay {upi}. VPA: {upi}.")

    provider.assert_called_once_with({
        "model": "mock",
        "messages": [{
            "role": "user",
            "content": f"Aadhaar: ({aadhaar_label}). Pay {upi_label}. VPA: {upi_label}.",
        }],
    })
    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"] == (
        f"Aadhaar: {aadhaar_label}. VPA: {upi_label}. Pay {new_upi_label}."
    )


def test_bank_account_round_trip_reuses_exact_request_token(gateway, caplog):
    client, provider = gateway
    number = "004275193618"
    new_number = "9247 1552 4831"
    text = f"Order reference {number}; bank account {number}."
    reply = f"Bank khata {number} confirmed. Savings account {new_number} is pending."
    provider.return_value = {"role": "assistant", "content": reply}

    response = post_user_message(client, text)

    provider.assert_called_once_with({
        "model": "mock",
        "messages": [{"role": "user", "content": f"Order reference {number}; bank account [BANK_ACCOUNT_1]."}],
    })
    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"] == (
        "Bank khata [BANK_ACCOUNT_1] confirmed. Savings account [BANK_ACCOUNT_2] is pending."
    )
    assert_logs_exclude(caplog, number, new_number, text, reply)


@pytest.mark.parametrize(
    "reply, error",
    [
        pytest.param(None, RuntimeError(PROVIDER_FAILURE_DETAIL), id="exception"),
        pytest.param(None, None, id="missing-message"),
        pytest.param({"role": "user", "content": PROVIDER_FAILURE_DETAIL}, None, id="wrong-role"),
        pytest.param(
            {"role": "assistant", "content": [PROVIDER_FAILURE_DETAIL]}, None, id="non-text"
        ),
        pytest.param(
            {"role": "assistant", "content": PROVIDER_FAILURE_DETAIL + "\ud800"},
            None,
            id="invalid-unicode",
        ),
    ],
)
def test_provider_failure_returns_fixed_gateway_error(gateway, caplog, reply, error):
    client, provider = gateway
    provider.return_value = reply
    provider.side_effect = error
    request_marker = "Request checkpoint maple-quartz"
    request_text = f"{request_marker} for ORD-4721."

    response = post_user_message(client, request_text)

    provider.assert_called_once_with(
        {"model": "mock", "messages": [{"role": "user", "content": request_text}]}
    )
    assert response.status_code == 502
    assert response.json() == {
        "error": {
            "code": "provider_failure",
            "message": "Provider failed to return a usable reply.",
        }
    }
    assert_error_excludes(
        response,
        caplog,
        request_marker,
        request_text,
        PROVIDER_FAILURE_MARKER,
        PROVIDER_FAILURE_EMAIL,
        PROVIDER_FAILURE_DETAIL,
    )


def test_detector_failure_in_final_message_prevents_provider_call(gateway, monkeypatch, caplog):
    client, provider = gateway
    first_marker = "Earlier scan checkpoint amber-lark"
    final_marker = "Final scan checkpoint birch-slate"
    first_email = "phase3-earlier-scan@example.com"
    final_email = "phase3-final-scan@example.com"
    error_email = "phase3-final-error@example.com"
    error_detail = f"Final detector raised with private detail {error_email}"
    first = f"{first_marker}: email {first_email}."
    second = "The refund is pending for ORD-4721."
    final = f"{final_marker}: email {final_email}."
    detector, completed = fail_detection_on(monkeypatch, final, error_detail)

    response = client.post(
        CHAT_URL,
        json={
            "model": "mock",
            "messages": [
                {"role": "system", "content": first},
                {"role": "assistant", "content": second},
                {"role": "user", "content": final},
            ],
        },
    )

    assert detector.call_args_list == [call(first), call(second), call(final)]
    assert completed == [first, second]
    provider.assert_not_called()
    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "request_processing_failed",
            "message": "Could not process the chat request.",
        }
    }
    assert_error_excludes(
        response,
        caplog,
        first,
        second,
        final,
        first_marker,
        final_marker,
        first_email,
        final_email,
        error_email,
        error_detail,
        "[EMAIL_1]",
    )


def test_detector_failure_in_reply_withholds_provider_text(gateway, monkeypatch, caplog):
    client, provider = gateway
    request_marker = "Dispatch checkpoint indigo-dune"
    reply_marker = "Reply scan checkpoint copper-fern"
    request_email = "phase3-dispatch@example.com"
    reply_email = "phase3-reply-scan@example.com"
    error_email = "phase3-reply-error@example.com"
    error_detail = f"Reply detector raised with private detail {error_email}"
    request_text = f"{request_marker}: ask {request_email}."
    reply_text = f"{reply_marker}: ask {reply_email} about ORD-4721."
    provider.return_value = {"role": "assistant", "content": reply_text}
    detector, completed = fail_detection_on(monkeypatch, reply_text, error_detail)

    response = post_user_message(client, request_text)

    assert detector.call_args_list == [call(request_text), call(reply_text)]
    assert completed == [request_text]
    provider.assert_called_once_with(
        {
            "model": "mock",
            "messages": [{"role": "user", "content": f"{request_marker}: ask [EMAIL_1]."}],
        }
    )
    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "reply_processing_failed",
            "message": "Could not process the provider reply.",
        }
    }
    assert_error_excludes(
        response,
        caplog,
        request_text,
        reply_text,
        request_marker,
        reply_marker,
        request_email,
        reply_email,
        error_email,
        error_detail,
        "ORD-4721",
        "[EMAIL_1]",
    )
