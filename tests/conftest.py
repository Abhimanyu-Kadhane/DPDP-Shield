import pytest
from fastapi.testclient import TestClient

from app import consent, main


@pytest.fixture
def consent_db(tmp_path, monkeypatch):
    path = tmp_path / "runtime" / "consent.sqlite3"
    monkeypatch.setenv(consent.DB_PATH_ENV, str(path))
    monkeypatch.delenv(consent.RETENTION_DAYS_ENV, raising=False)
    return path


@pytest.fixture
def granted_client(consent_db):
    consent.initialize_database(consent_db)
    consent.set_decision(consent_db, "demo_001", "support_summary", "granted")
    return TestClient(main.app, headers={
        "X-DPDP-Subject-ID": "demo_001",
        "X-DPDP-Purpose": "support_summary",
    })
