from collections import Counter
from types import SimpleNamespace

import pytest

from evaluation.evaluate_ner import VIEWS, address_coverage, extract_spans, map_predictions
from evaluation.scoring import EvaluationError, exact_totals


def test_original_offsets_after_emoji_and_combining_mark():
    original = "🧾 Cafe\u0301 report for Alex."
    entity = SimpleNamespace(start_char=19, end_char=23, label_="PERSON", text="Alex")

    assert extract_spans(original, [entity]) == [("PERSON", 19, 23)]
    entity.start_char -= 1
    with pytest.raises(EvaluationError, match="does not match the original text"):
        extract_spans(original, [entity])


def test_model_label_mapping_and_exact_scoring_keep_partial_and_wrong_labels_distinct():
    raw = [("PERSON", 0, 4), ("FAC", 10, 15), ("LOC", 15, 20), ("GPE", 25, 30), ("ORG", 35, 40)]
    mapped = [map_predictions(raw, target, labels) for _, target, labels in VIEWS]
    person, narrow, broad = mapped

    assert person == Counter([("PERSON", 0, 4)])
    assert narrow == Counter([("ADDRESS", 10, 15)])
    assert broad == Counter([("ADDRESS", 10, 15), ("ADDRESS", 15, 20), ("ADDRESS", 25, 30)])
    gold = Counter([("ADDRESS", 10, 20), ("ADDRESS", 25, 30), ("ADDRESS", 35, 40)])
    assert exact_totals([(gold, broad), (Counter(), broad)]) == Counter(
        support=3, predictions=6, tp=1, fp=5, fn=2,
    )


def test_address_coverage_unions_overlap_and_counts_complete_partial_and_none():
    pairs = [
        (Counter([("ADDRESS", 2, 10)]), Counter([("ADDRESS", 0, 7), ("ADDRESS", 5, 9), ("ADDRESS", 9, 10)])),
        (Counter([("ADDRESS", 0, 10)]), Counter([("ADDRESS", 2, 6), ("ADDRESS", 4, 7)])),
        (Counter([("ADDRESS", 2, 6)]), Counter([("ADDRESS", 6, 9)])),
    ]

    assert address_coverage(pairs) == Counter({
        "complete": 1, "partial": 1, "none": 1, "covered characters": 13, "gold characters": 22,
    })
