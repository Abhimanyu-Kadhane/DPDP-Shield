import re
import sys
from functools import partial
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app import main, person
from app.detection import Span

CHAT_URL = "/v1/chat/completions"


def message(role, text):
    return {"role": role, "content": text}


def payload(*messages):
    return {"model": "mock", "messages": list(messages)}


def entity(label, start, end, text):
    return SimpleNamespace(label_=label, start_char=start, end_char=end, text=text)


def test_default_rules_never_load_optional_recognizer(monkeypatch, granted_client):
    monkeypatch.delenv(main.DETECTION_MODE_ENV, raising=False)
    loader = Mock(side_effect=AssertionError("Rules mode tried to load a model"))
    provider = Mock(wraps=main.mock_chat_completion)
    monkeypatch.setattr(main, "load_person_recognizer", loader)
    monkeypatch.setattr(main, "mock_chat_completion", provider)

    with granted_client as client:
        response = client.post(CHAT_URL, json=payload(message("user", "Email a@example.com.")))

    assert response.status_code == 200
    provider.assert_called_once_with(payload(message("user", "Email [EMAIL_1].")))
    loader.assert_not_called()


def test_invalid_mode_fails_startup_without_echoing_value(monkeypatch, consent_db):
    monkeypatch.setenv(main.DETECTION_MODE_ENV, "invalid-synthetic-setting")
    with pytest.raises(RuntimeError, match="DPDP_DETECTION_MODE must be") as error:
        with TestClient(main.app):
            pytest.fail("Unexpected successful startup")
    assert "invalid-synthetic-setting" not in str(error.value)


@pytest.mark.parametrize("missing", ["spacy", "model"])
def test_hybrid_startup_fails_safely_for_missing_dependency(monkeypatch, consent_db, caplog, missing):
    monkeypatch.setenv(main.DETECTION_MODE_ENV, "hybrid")
    detail = "Synthetic unavailable model detail a@example.com"
    fake_spacy = SimpleNamespace(
        __version__=person.SPACY_VERSION,
        require_cpu=Mock(),
        load=Mock(side_effect=OSError(detail)),
    )
    monkeypatch.setitem(sys.modules, "spacy", None if missing == "spacy" else fake_spacy)

    with pytest.raises(RuntimeError, match="Hybrid detection requires a usable spaCy") as error:
        with TestClient(main.app):
            pytest.fail("Unexpected successful startup")

    assert detail not in str(error.value) and detail not in caplog.text
    assert error.value.__suppress_context__
    assert fake_spacy.load.call_count == int(missing == "model")


def test_person_adapter_checks_unicode_offsets_and_ignores_other_labels():
    prefix = "🍃 Cafe\u0301 for "
    text = prefix + "Nila Shah."
    start = len(prefix)
    name = entity("PERSON", start, start + 9, "Nila Shah")
    model = Mock(return_value=SimpleNamespace(text=text, ents=[entity("GPE", 2, 7, "Cafe\u0301"), name]))

    assert person.person_spans(text, model) == [Span("PERSON", start, start + 9)]
    model.assert_called_once_with(text)

    name.text = "Different"
    with pytest.raises(ValueError, match="invalid source span"):
        person.person_spans(text, model)
    name.end_char = len(text) + 1
    with pytest.raises(ValueError, match="invalid source span"):
        person.person_spans(text, model)


@pytest.mark.parametrize("mode", ["tokenize", "mask"])
def test_hybrid_shares_model_and_scans_all_roles_with_request_local_tokens(monkeypatch, granted_client, mode):
    monkeypatch.setenv(main.DETECTION_MODE_ENV, "hybrid")
    monkeypatch.setattr(main, "TRANSFORMATION_MODE", mode)

    def pipeline(text):
        names = [entity("PERSON", match.start(), match.end(), match[0])
                 for match in re.finditer(r"Ivo Rao|Zoya Dass|Nila abc@example\.com", text)]
        return SimpleNamespace(text=text, ents=names)

    loader = Mock(return_value=partial(person.person_spans, pipeline=pipeline))
    reply = message("assistant", "Status for Ivo Rao. Ask Zoya Dass.")
    provider = Mock(return_value=reply)
    monkeypatch.setattr(main, "load_person_recognizer", loader)
    monkeypatch.setattr(main, "mock_chat_completion", provider)
    first, second, email = ("[PERSON_1]", "[PERSON_2]", "[EMAIL_1]") if mode == "tokenize" else (
        "[PERSON]", "[PERSON]", "[EMAIL]",
    )

    with granted_client as client:
        raw = "Email a@example.com or ask Nila abc@example.com."
        spans = main.app.state.detector(raw)
        assert [span.category for span in spans] == ["EMAIL", "PERSON", "EMAIL"]
        response = client.post(CHAT_URL, json=payload(
            message("system", "Resume for Ivo Rao."), message("assistant", "Ivo Rao followed up."),
            message("user", raw),
        ))
        provider.assert_called_once_with(payload(
            message("system", f"Resume for {first}."), message("assistant", f"{first} followed up."),
            message("user", f"Email {email} or ask [REDACTED]."),
        ))
        assert response.status_code == 200
        assert response.json()["choices"][0]["message"]["content"] == f"Status for {first}. Ask {second}."

        provider.reset_mock()
        response = client.post(CHAT_URL, json=payload(message("user", "Ask Zoya Dass.")))
        provider.assert_called_once_with(payload(message("user", f"Ask {first}.")))
        assert response.status_code == 200
        assert response.json()["choices"][0]["message"]["content"] == f"Status for {second}. Ask {first}."

    loader.assert_called_once_with()


@pytest.mark.parametrize("failure", ["request", "reply"])
def test_hybrid_inference_failure_hides_private_details(monkeypatch, granted_client, caplog, failure):
    monkeypatch.setenv(main.DETECTION_MODE_ENV, "hybrid")
    original = "Customer note zephyr a@example.com."
    reply = "Provider note saffron b@example.com."
    detail = "Raw inference detail iris c@example.com"

    def recognize(text):
        if text == (original if failure == "request" else reply):
            raise RuntimeError(detail)
        return []

    monkeypatch.setattr(main, "load_person_recognizer", lambda: recognize)
    provider = Mock(return_value=message("assistant", reply))
    monkeypatch.setattr(main, "mock_chat_completion", provider)

    with granted_client as client:
        response = client.post(CHAT_URL, json=payload(message("system", "Support."), message("user", original)))

    assert response.status_code == 500
    if failure == "request":
        provider.assert_not_called()
        assert response.json()["error"]["code"] == "request_processing_failed"
    else:
        provider.assert_called_once_with(payload(
            message("system", "Support."), message("user", "Customer note zephyr [EMAIL_1]."),
        ))
        assert response.json()["error"]["code"] == "reply_processing_failed"
    assert all(value not in response.text and value not in caplog.text for value in (original, reply, detail))
    assert all(record.exc_info is None and record.exc_text is None for record in caplog.records)
