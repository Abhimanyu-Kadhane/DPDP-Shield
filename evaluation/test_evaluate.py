from collections import Counter

import pytest

from app import main, transformation
from app.detection import Span
from app.provider import mock_chat_completion
from evaluation.evaluate import (
    EvaluationError,
    MessageResult,
    clean_counts,
    detector_totals,
    evaluate,
    exact_counts,
    exposure_for,
    exposure_totals,
    rate,
    verified_coverage,
)


@pytest.mark.parametrize(
    "prediction, copies, expected_counts",
    [
        (("EMAIL", 0, 13), 1, (1, 0, 0)),
        (("EMAIL", 0, 12), 1, (0, 1, 1)),
        (("PAN", 0, 13), 1, (0, 1, 1)),
        (("EMAIL", 0, 13), 2, (1, 1, 0)),
    ],
)
def test_exact_occurrence_matching(prediction, copies, expected_counts):
    counts = exact_counts(Counter({("EMAIL", 0, 13): 1}), Counter({prediction: copies}))
    assert (counts["tp"], counts["fp"], counts["fn"]) == expected_counts
    assert (counts["support"], counts["predictions"]) == (1, copies)


def test_matching_stays_within_each_message_and_clean_counts_include_challenge_negatives():
    span = Counter({("EMAIL", 0, 13): 1})
    results = [
        MessageResult("one", "en", "single", span, Counter()),
        MessageResult("two", "en", "challenge", Counter(), span),
        MessageResult("three", "en", "clean", Counter(), Counter()),
    ]
    assert detector_totals(results, ("EMAIL",)) == Counter(support=1, predictions=1, fp=1, fn=1)
    assert clean_counts(results) == (2, 1, 1)
    assert clean_counts(results, "clean") == (1, 0, 0)
    assert clean_counts(results, "challenge") == (1, 1, 1)
    assert rate(0, 0) == "N/A"
    assert rate(0, 2) == "0.00%"


def test_coverage_distinguishes_identical_occurrences_and_checks_captured_text():
    original = "a@example.com .a@example.com"
    captured = "[EMAIL_1] .a@example.com"
    removed = verified_coverage(original, [captured])
    assert exposure_for(("EMAIL", 0, 13), removed) == "protected"
    assert exposure_for(("EMAIL", 15, 28), removed) == "exposed"
    with pytest.raises(EvaluationError, match="Captured provider content differs"):
        verified_coverage(original, [captured, original])


def test_coverage_handles_partial_and_overlapping_replacements():
    mobile = "+91\u00a07826140937"
    removed = verified_coverage(mobile, ["+91\u00a0[MOBILE_1]"])
    assert exposure_for(("MOBILE", 0, len(mobile)), removed) == "partial"

    email = "ABCDE1234F@example.com"
    assert len(transformation.detect(email)) == 2
    removed = verified_coverage(email, ["[REDACTED]"])
    assert removed == [(0, len(email))]
    assert exposure_for(("EMAIL", 0, len(email)), removed) == "protected"
    assert exposure_for(("PERSON", 0, 10), removed) == "protected"


def test_reply_failure_retains_verified_outbound_exposure(monkeypatch):
    original_detect = transformation.detect
    reply = mock_chat_completion({})["content"]

    def fail_on_reply(text):
        if text == reply:
            raise RuntimeError("synthetic reply-processing failure")
        return original_detect(text)

    monkeypatch.setattr(transformation, "detect", fail_on_reply)
    results = evaluate([{
        "id": "one", "language": "en", "kind": "single", "text": "a@example.com",
        "entities": [{"category": "EMAIL", "start": 0, "end": 13}],
    }])
    assert (results[0].status, results[0].calls, results[0].errors) == (500, 1, ["HTTP 500"])
    assert exposure_totals(results, ("EMAIL",)) == Counter(forwarded=1, protected=1)


def test_hybrid_evaluation_uses_configured_detector_for_predictions_and_replay(monkeypatch):
    monkeypatch.setenv(main.DETECTION_MODE_ENV, "hybrid")
    monkeypatch.setattr(main, "load_person_recognizer", lambda: lambda text: (
        [Span("PERSON", 0, 4)] if text == "Zoya" else []
    ))
    results = evaluate([{
        "id": "example", "language": "hinglish", "kind": "single", "text": "Zoya",
        "entities": [{"category": "PERSON", "start": 0, "end": 4}],
    }], warmup=("Warm-up request.",))

    result, = results
    assert (result.calls, result.status, result.errors) == (1, 200, [])
    assert result.predicted == Counter({("PERSON", 0, 4): 1})
    assert result.exposure == [(("PERSON", 0, 4), "protected")]
    assert result.request_seconds is not None and result.request_seconds > 0
