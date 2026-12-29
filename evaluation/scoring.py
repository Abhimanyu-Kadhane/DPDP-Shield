"""Exact-span counts and Markdown formatting shared by local evaluations."""

from collections import Counter
from collections.abc import Iterable

SpanKey = tuple[str, int, int]
SpanCounts = Counter[SpanKey]


class EvaluationError(ValueError):
    pass


def exact_counts(expected: SpanCounts, predicted: SpanCounts) -> Counter[str]:
    return Counter(
        support=expected.total(), predictions=predicted.total(),
        tp=(expected & predicted).total(), fp=(predicted - expected).total(),
        fn=(expected - predicted).total(),
    )


def exact_totals(pairs: Iterable[tuple[SpanCounts, SpanCounts]]) -> Counter[str]:
    totals = Counter()
    for expected, predicted in pairs:
        totals.update(exact_counts(expected, predicted))
    if totals["support"] != totals["tp"] + totals["fn"] or totals["predictions"] != totals["tp"] + totals["fp"]:
        raise EvaluationError("Exact-span totals do not reconcile")
    return totals


def rate(numerator: int, denominator: int) -> str:
    return f"{numerator / denominator:.2%}" if denominator else "N/A"


def table(headers: tuple[str, ...], rows) -> str:
    def line(values) -> str:
        return "| " + " | ".join(str(value) for value in values) + " |"

    return "\n".join([line(headers), line(("---",) * len(headers)), *(line(row) for row in rows)])


def span_summary(spans: Iterable[SpanKey]) -> str:
    return ", ".join(f"`{category} [{start}:{end}]`" for category, start, end in sorted(spans)) or "None"
