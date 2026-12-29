from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app import main
from app.detection import Span


@pytest.mark.parametrize("setting", [None, "{}"], ids=["unset", "empty-object"])
def test_policy_can_have_no_overrides(monkeypatch, consent_db, setting):
    if setting is None:
        monkeypatch.delenv(main.CATEGORY_POLICY_ENV, raising=False)
    else:
        monkeypatch.setenv(main.CATEGORY_POLICY_ENV, setting)

    with TestClient(main.app):
        assert main.app.state.category_policy == {}


@pytest.mark.parametrize(
    "setting",
    [
        pytest.param("", id="empty-string"),
        pytest.param('{"EMAIL":"private-setting@example.com"', id="malformed"),
        pytest.param("[]", id="non-object"),
        pytest.param('{"FAX":"mask"}', id="unknown-category"),
        pytest.param('{"ADDRESS":"block"}', id="unsupported-address"),
        pytest.param('{"email":"mask"}', id="lowercase-category"),
        pytest.param('{"EMAIL":"MASK"}', id="uppercase-action"),
        pytest.param('{"EMAIL":"private-setting@example.com"}', id="unknown-action"),
        pytest.param('{"EMAIL":["mask"]}', id="non-string-action"),
        pytest.param('{"EMAIL":"mask","EMAIL":"mask"}', id="duplicate-key"),
        pytest.param('{"EMAIL":"mask","EMAIL":"block"}', id="conflicting-duplicate-key"),
        pytest.param('{"PERSON":"mask"}', id="person-in-rules"),
    ],
)
def test_invalid_policy_prevents_startup_without_disclosing_setting(monkeypatch, consent_db, caplog, setting):
    monkeypatch.setenv(main.DETECTION_MODE_ENV, "rules")
    monkeypatch.setenv(main.CATEGORY_POLICY_ENV, setting)

    with pytest.raises(RuntimeError, match=r"^DPDP_CATEGORY_POLICY must be a JSON object") as error:
        with TestClient(main.app):
            pytest.fail("Unexpected successful startup")

    assert "PERSON requires DPDP_DETECTION_MODE=hybrid" in str(error.value)
    assert error.value.__context__ is None
    if setting:
        assert setting not in str(error.value) and setting not in caplog.text
    assert "private-setting@example.com" not in str(error.value) + caplog.text


def test_hybrid_applies_read_only_person_policy_loaded_at_startup(monkeypatch, granted_client):
    monkeypatch.setenv(main.DETECTION_MODE_ENV, "hybrid")
    monkeypatch.setenv(main.CATEGORY_POLICY_ENV, '{"PERSON":"mask"}')
    prefix, name = "Ask ", "Nila Shah"
    recognizer = Mock(side_effect=[[Span("PERSON", len(prefix), len(prefix + name))], []])
    loader = Mock(return_value=recognizer)
    provider = Mock(wraps=main.mock_chat_completion)
    monkeypatch.setattr(main, "load_person_recognizer", loader)
    monkeypatch.setattr(main, "mock_chat_completion", provider)

    with granted_client as client:
        assert main.app.state.category_policy == {"PERSON": "mask"}
        with pytest.raises(TypeError):
            main.app.state.category_policy["PERSON"] = "block"
        monkeypatch.setenv(main.CATEGORY_POLICY_ENV, '{"PERSON":"block"}')
        response = client.post("/v1/chat/completions", json={
            "model": "mock", "messages": [{"role": "user", "content": f"{prefix}{name}."}],
        })

    assert response.status_code == 200
    loader.assert_called_once_with()
    provider.assert_called_once_with({
        "model": "mock", "messages": [{"role": "user", "content": "Ask [PERSON]."}],
    })
