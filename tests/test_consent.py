import sqlite3
import subprocess
import sys
import traceback
from contextlib import ExitStack, closing
from pathlib import Path
from time import time
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app import consent, main, transformation

CHAT_URL = "/v1/chat/completions"
SUBJECT = "X-DPDP-Subject-ID"
PURPOSE = "X-DPDP-Purpose"
HEADERS = {SUBJECT: "demo_001", PURPOSE: "support_summary"}
BODY_MARKER = "Consent checkpoint violet-pine"
EMAIL = "task6-consent@example.com"
REPLY = "Synthetic reply checkpoint coral-petal."
CHAT = {
    "model": "mock",
    "messages": [{"role": "user", "content": f"{BODY_MARKER}. Email {EMAIL}."}],
}
FORWARDED = {
    "model": "mock",
    "messages": [{"role": "user", "content": "Consent checkpoint violet-pine. Email [EMAIL_1]."}],
}
DENIED = {"error": {"code": "consent_denied", "message": "Consent is required for this purpose."}}
UNAVAILABLE = {"error": {"code": "consent_unavailable", "message": "Could not verify consent."}}
BAD_CONTEXT = {"error": {"code": "invalid_consent_context", "message": "Invalid consent context."}}


@pytest.fixture
def provider(monkeypatch, caplog):
    caplog.set_level("DEBUG")
    spy = Mock(return_value={"role": "assistant", "content": REPLY})
    monkeypatch.setattr(main, "mock_chat_completion", spy)
    return spy


def assert_private(caplog, *outputs, extra=()):
    for value in (*HEADERS.values(), BODY_MARKER, EMAIL, REPLY, "[EMAIL_1]", *extra):
        assert value not in caplog.text
        for output in outputs:
            assert value not in output
    assert all(record.exc_info is None and not record.exc_text for record in caplog.records)


@pytest.mark.parametrize(
    "grant_purpose, subject_id, purpose, status",
    [
        pytest.param("support_summary", "demo_001", "support_summary", 200, id="exact-support"),
        pytest.param("feedback_analysis", "demo_001", "feedback_analysis", 200, id="exact-feedback"),
        pytest.param("support_summary", "demo_001", "feedback_analysis", 403, id="different-purpose"),
        pytest.param("support_summary", "demo_002", "support_summary", 403, id="different-subject"),
        pytest.param(None, "demo_001", "support_summary", 403, id="missing"),
    ],
)
def test_consent_applies_to_exact_subject_and_purpose(
    consent_db, provider, monkeypatch, caplog, grant_purpose, subject_id, purpose, status,
):
    detect = Mock(wraps=transformation.detect)
    monkeypatch.setattr(transformation, "detect", detect)
    with TestClient(main.app) as client:
        if grant_purpose is not None:
            consent.set_decision(consent_db, "demo_001", grant_purpose, "granted")
        response = client.post(CHAT_URL, json=CHAT, headers={SUBJECT: subject_id, PURPOSE: purpose})

    assert response.status_code == status
    if status == 200:
        provider.assert_called_once_with(FORWARDED)
        assert response.json()["choices"][0]["message"] == {"role": "assistant", "content": REPLY}
        assert_private(caplog, extra=(subject_id, purpose))
    else:
        assert response.json() == DENIED
        detect.assert_not_called()
        provider.assert_not_called()
        assert_private(caplog, response.text, extra=(subject_id, purpose))


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param([], id="missing-both"),
        pytest.param([(PURPOSE, "support_summary")], id="missing-subject"),
        pytest.param([(SUBJECT, "demo_001")], id="missing-purpose"),
        pytest.param([(SUBJECT, ""), (PURPOSE, "support_summary")], id="empty-subject"),
        pytest.param([(SUBJECT, "demo_001"), (PURPOSE, "")], id="empty-purpose"),
        pytest.param([(SUBJECT, "context-marker@example.com"), (PURPOSE, "support_summary")], id="email"),
        pytest.param([(SUBJECT, "demo_0001"), (PURPOSE, "support_summary")], id="subject-format"),
        pytest.param([(SUBJECT, "Demo_001"), (PURPOSE, "support_summary")], id="subject-case"),
        pytest.param([(SUBJECT, "demo_001 "), (PURPOSE, "support_summary")], id="subject-whitespace"),
        pytest.param([(SUBJECT, "demo_001"), (PURPOSE, "billing_summary")], id="unsupported-purpose"),
        pytest.param([(SUBJECT, "demo_001"), (PURPOSE, "SUPPORT_SUMMARY")], id="purpose-case"),
        pytest.param([(SUBJECT, "demo_001"), (PURPOSE, " support_summary")], id="purpose-whitespace"),
        pytest.param([*HEADERS.items(), (SUBJECT.lower(), "demo_001")], id="duplicate-subject"),
        pytest.param([*HEADERS.items(), (PURPOSE.lower(), "feedback_analysis")], id="duplicate-purpose"),
        pytest.param([(SUBJECT, "demo_001"), (PURPOSE, "support_summary, feedback_analysis")], id="merged"),
    ],
)
def test_invalid_consent_headers_stop_before_lookup(granted_client, provider, monkeypatch, caplog, headers):
    lookup = Mock(wraps=consent.lookup_decision)
    monkeypatch.setattr(consent, "lookup_decision", lookup)
    with granted_client as client:
        client.headers.clear()  # The test supplies the complete set of consent headers.
        response = client.post(CHAT_URL, json=CHAT, headers=headers)

    assert response.status_code == 400
    assert response.json() == BAD_CONTEXT
    lookup.assert_not_called()
    provider.assert_not_called()
    assert_private(caplog, response.text, extra=tuple(value for _, value in headers if value))


@pytest.mark.parametrize(
    "content_type, status, code",
    [("text/plain", 415, "unsupported_media_type"), ("application/json", 400, "invalid_request")],
)
def test_media_type_and_complete_conversation_take_priority_over_consent(
    consent_db, provider, monkeypatch, content_type, status, code,
):
    lookup = Mock(wraps=consent.lookup_decision)
    monkeypatch.setattr(consent, "lookup_decision", lookup)
    history = [{"role": "system", "content": "Support."}, *CHAT["messages"]]
    messages = [*history, {"role": "assistant", "content": ["Invalid final message."]}]
    with TestClient(main.app) as client:
        response = client.post(CHAT_URL, headers={"Content-Type": content_type}, json=CHAT | {"messages": messages})

    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    lookup.assert_not_called()
    provider.assert_not_called()


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "app.consent", *args], cwd=Path(__file__).resolve().parents[1],
        capture_output=True, text=True, timeout=10,
    )


def test_cli_changes_current_consent_live_and_grant_survives_restart(consent_db, provider, caplog):
    subject = HEADERS[SUBJECT]
    purpose = HEADERS[PURPOSE]
    before_grant = int(time())
    assert run_cli("grant", subject, purpose).returncode == 0
    with closing(sqlite3.connect(consent_db)) as database:
        fields = database.execute("PRAGMA table_info(consent_records)").fetchall()
        assert [(field[1], field[2], field[3], field[5]) for field in fields] == [
            ("subject_id", "TEXT", 1, 1), ("purpose", "TEXT", 1, 2),
            ("decision", "TEXT", 1, 0), ("updated_at", "INTEGER", 1, 0),
        ]
        assert database.execute("SELECT name FROM sqlite_schema WHERE type = 'table'").fetchall() == [
            ("consent_records",),
        ]
        initial, = database.execute("SELECT * FROM consent_records").fetchall()
        assert initial[:3] == (subject, purpose, "granted")
        assert type(initial[3]) is int and before_grant <= initial[3] <= int(time())

        with TestClient(main.app, headers=HEADERS.copy()) as client:
            assert client.post(CHAT_URL, json=CHAT).status_code == 200
            provider.assert_called_once_with(FORWARDED)
            provider.reset_mock()
            with database:
                database.execute("UPDATE consent_records SET updated_at = 1")

            assert run_cli("withdraw", subject, purpose).returncode == 0
            response = client.post(CHAT_URL, json=CHAT)
            assert (response.status_code, response.json()) == (403, DENIED)
            provider.assert_not_called()
            withdrawn, = database.execute("SELECT * FROM consent_records").fetchall()
            assert withdrawn[:3] == (subject, purpose, "withdrawn") and withdrawn[3] > 1

            assert run_cli("grant", subject, purpose).returncode == 0
            assert client.post(CHAT_URL, json=CHAT).status_code == 200
            provider.assert_called_once_with(FORWARDED)
            regranted, = database.execute("SELECT * FROM consent_records").fetchall()
            assert regranted[:3] == (subject, purpose, "granted") and regranted[3] >= withdrawn[3]

        provider.reset_mock()
        with TestClient(main.app, headers=HEADERS.copy()) as restarted:
            assert restarted.post(CHAT_URL, json=CHAT).status_code == 200
            provider.assert_called_once_with(FORWARDED)
        assert database.execute("SELECT * FROM consent_records").fetchall() == [regranted]

    stored_bytes = consent_db.read_bytes()
    for value in (BODY_MARKER, EMAIL, REPLY, "[EMAIL_1]"):
        assert value.encode() not in stored_bytes
    assert_private(caplog, response.text, extra=(str(consent_db), "SELECT", "UPDATE"))


@pytest.mark.parametrize("failure", ["missing-file", "locked-file", "invalid-decision", "invalid-timestamp"])
def test_storage_lookup_fails_closed(granted_client, consent_db, provider, caplog, failure):
    detail = "invalid-stored-marker@example.com"
    with granted_client as client, ExitStack() as stack:
        if failure == "missing-file":
            consent_db.unlink()
        else:
            database = stack.enter_context(closing(sqlite3.connect(consent_db)))
            if failure == "locked-file":
                database.execute("BEGIN EXCLUSIVE")
            else:
                database.execute("PRAGMA ignore_check_constraints = ON")
                with database:
                    if failure == "invalid-decision":
                        database.execute("UPDATE consent_records SET decision = ?", (detail,))
                    else:
                        database.execute("UPDATE consent_records SET updated_at = ?", (detail,))

        response = client.post(CHAT_URL, json=CHAT)

    assert (response.status_code, response.json()) == (503, UNAVAILABLE)
    provider.assert_not_called()
    assert_private(caplog, response.text, extra=(str(consent_db), detail, "OperationalError", "database is locked"))
    if failure == "missing-file":
        assert not consent_db.exists()


def test_startup_and_cli_handle_unusable_storage_safely(consent_db, caplog):
    consent_db.parent.touch()  # The required directory is a file.
    with pytest.raises(RuntimeError, match=r"^Could not initialize consent storage\.$") as error:
        with TestClient(main.app):
            pytest.fail("Unexpected successful startup")

    assert error.value.__suppress_context__
    rendered_error = "".join(traceback.format_exception(error.value))
    cli = run_cli("grant", "demo_001", "support_summary")
    assert (cli.returncode, cli.stdout, cli.stderr) == (1, "", "Could not update consent.\n")
    assert_private(caplog, rendered_error, cli.stderr, extra=(str(consent_db.parent), "FileExistsError"))


@pytest.mark.parametrize("path", ["", ":memory:", "file:private-memory-marker?mode=memory"], ids=[
    "empty", "memory", "memory-uri",
])
def test_rejects_nonpersistent_database_configuration(consent_db, tmp_path, monkeypatch, path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(consent.DB_PATH_ENV, path)
    with pytest.raises(RuntimeError, match=r"^Could not initialize consent storage\.$"):
        with TestClient(main.app):
            pytest.fail("Unexpected successful startup")


@pytest.mark.parametrize("args", [
    ("invalid-action@example.com", "demo_001", "support_summary"),
    ("grant", "invalid-subject@example.com", "support_summary"),
    ("grant", "demo_００１", "support_summary"),
    ("withdraw", "demo_001", "invalid-purpose@example.com"),
    ("grant", "demo_001", "support_summary", "unexpected@example.com"),
])
def test_cli_invalid_arguments_are_safe_and_do_not_initialize_storage(consent_db, args):
    cli = run_cli(*args)

    assert (cli.returncode, cli.stdout, cli.stderr) == (
        2, "", "Invalid arguments. Run python -m app.consent --help.\n",
    )
    assert not consent_db.parent.exists()
