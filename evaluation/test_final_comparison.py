import sys
from collections import Counter

import pytest

from app import main, transformation
from app.provider import mock_chat_completion
from evaluation import final_comparison as final
from evaluation.compare_hybrid import detection_cells, entity_cells
from evaluation.evaluate import MessageResult, load_frozen_jsonl
from evaluation.scoring import EvaluationError


@pytest.mark.parametrize("flags", [
    ["--split", "heldout"],
    ["--confirm-heldout"],
    ["--split", "heldout", "--confirm-heldout"],
])
def test_heldout_selection_is_rejected_before_any_dataset_access(monkeypatch, flags):
    monkeypatch.setattr(sys, "argv", ["final_comparison", *flags])
    monkeypatch.setattr(final, "load_frozen_jsonl", lambda *args: pytest.fail("unexpected dataset access"))
    with pytest.raises(SystemExit) as error:
        final.cli()
    assert error.value.code == 2


def test_frozen_loader_verifies_bytes_before_parsing(tmp_path):
    sample = tmp_path / "synthetic.jsonl"
    sample.write_bytes(b"deliberately invalid JSON")
    with pytest.raises(EvaluationError, match="SHA-256 differs"):
        load_frozen_jsonl(sample, "0" * 64)


def test_gateway_totals_separate_calls_and_outcomes_and_allow_empty_metric_rows():
    results = [
        MessageResult("block", "en", "clean", Counter(), Counter(), status=403, error_code="request_blocked"),
        MessageResult("denied", "en", "clean", Counter(), Counter(), status=403, error_code="consent_denied"),
        MessageResult("reply", "en", "clean", Counter(), Counter(), calls=1, status=403,
                      exposure=[], error_code="reply_blocked"),
        MessageResult("failed", "en", "clean", Counter(), Counter(), calls=2, status=502, error_code="provider_failure"),
    ]
    assert final.gateway_totals(results) == Counter(
        attempted=4, reached=2, calls=3, request_blocked=1, consent_denied=1, reply_withheld=1,
        other_failure=1, unverified=1,
    )
    assert detection_cells({}) == ("0/0/0", "N/A", "N/A", "N/A")
    assert detection_cells({"fn": 1}) == ("0/0/1", "N/A", "0.00%", "0.00%")
    assert entity_cells({}) == ("0/0/0", "0/0 (N/A)")


def test_reply_failure_preserves_verified_exposure_and_prevents_report(monkeypatch, tmp_path, capsys):
    records = [{
        "id": "synthetic", "language": "en", "kind": "single", "text": "a@example.com",
        "entities": [{"category": "EMAIL", "start": 0, "end": 13}],
    }]
    original = transformation.detect
    reply = mock_chat_completion({})["content"]

    def detect(text):
        if text == reply:
            raise RuntimeError("synthetic failure")
        return original(text)

    monkeypatch.setattr(transformation, "detect", detect)
    monkeypatch.setenv(main.DETECTION_MODE_ENV, "invalid")
    monkeypatch.setenv(main.CATEGORY_POLICY_ENV, '{"EMAIL":"block"}')
    run = final.collect(records, "rules")
    assert run["gateway"]["All"]["reply_withheld"] == 1
    assert run["verified_exposure"] == Counter(forwarded=1, protected=1)
    assert run["verified_messages"] == [1, 0]

    report = tmp_path / "comparison.md"
    monkeypatch.setattr(sys, "argv", ["final_comparison", "--output", str(report)])
    monkeypatch.setattr(final, "environment_details", lambda: "synthetic environment")
    monkeypatch.setattr(final, "load_frozen_jsonl", lambda *args: (records, "synthetic digest"))
    monkeypatch.setattr(final, "EXPECTED_SIZE", {"development": (1, 1)})
    monkeypatch.setattr(final, "run_worker", lambda mode, records: {**run, "mode": mode})
    with pytest.raises(SystemExit) as error:
        final.cli()
    assert error.value.code == 1
    assert not report.exists()
    diagnostics = capsys.readouterr().err
    assert "| synthetic | 500 | 1 | reply_processing_failed |" in diagnostics
    assert "Verified outbound subset only." in diagnostics
