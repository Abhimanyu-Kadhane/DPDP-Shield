"""Evaluate the current detector and gateway on the frozen development split."""

import argparse
import hashlib
import json
import platform
import subprocess
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from app import detection, main, transformation
from app.provider import mock_chat_completion
from evaluation.build_dataset import CATEGORIES, KINDS, LANGUAGES, ROOT
from evaluation.validate_dataset import FROZEN_SHA256

ORIGINAL_REVISION = "de4986e"
MODEL = "mock"
MODE = "tokenize"
SUPPORTED = ("EMAIL", "MOBILE", "PAN")
DEVELOPMENT = ROOT / "data" / "development.jsonl"
SpanKey = tuple[str, int, int]


class EvaluationError(ValueError):
    pass


@dataclass
class MessageResult:
    id: str
    language: str
    kind: str
    expected: Counter[SpanKey]
    predicted: Counter[SpanKey]
    calls: int = 0
    status: int | None = None
    exposure: list[tuple[SpanKey, str]] | None = None
    errors: list[str] = field(default_factory=list)


def exact_counts(expected: Counter[SpanKey], predicted: Counter[SpanKey]) -> Counter:
    return Counter(
        support=expected.total(), predictions=predicted.total(),
        tp=(expected & predicted).total(), fp=(predicted - expected).total(),
        fn=(expected - predicted).total(),
    )


def detector_totals(results: list[MessageResult], categories: tuple[str, ...]) -> Counter:
    totals = Counter()
    for result in results:
        expected = Counter({span: count for span, count in result.expected.items() if span[0] in categories})
        predicted = Counter({span: count for span, count in result.predicted.items() if span[0] in categories})
        totals.update(exact_counts(expected, predicted))
    if totals["support"] != totals["tp"] + totals["fn"] or totals["predictions"] != totals["tp"] + totals["fp"]:
        raise EvaluationError("Exact-span totals do not reconcile")
    return totals


def rate(numerator: int, denominator: int) -> str:
    return f"{numerator / denominator:.2%}" if denominator else "N/A"


def clean_counts(results: list[MessageResult], kind: str | None = None) -> tuple[int, int, int]:
    clean = [result for result in results if not result.expected and (kind is None or result.kind == kind)]
    return len(clean), sum(bool(result.predicted) for result in clean), sum(r.predicted.total() for r in clean)


class TracingTransformer(transformation.Transformer):
    """Record the production transformer’s actual replacement operations during a replay."""

    def __init__(self) -> None:
        super().__init__(MODE)
        self.edits: list[tuple[int, int, str]] = []

    def _replacement(self, text: str, region: transformation._ResolvedRegion) -> str:
        replacement = super()._replacement(text, region)
        self.edits.append((region.start, region.end, replacement))
        return replacement


def verified_coverage(text: str, forwarded: list[str]) -> list[tuple[int, int]]:
    replay = TracingTransformer()
    replayed_text = replay.transform_text(text)
    parts = []
    cursor = 0
    for start, end, replacement in replay.edits:
        if not cursor <= start < end <= len(text):
            raise EvaluationError("Replay reported an invalid replacement region")
        parts.extend((text[cursor:start], replacement))
        cursor = end
    parts.append(text[cursor:])
    if replayed_text != "".join(parts):
        raise EvaluationError("Replay cannot be reconstructed from its replacement regions")
    if not forwarded or any(captured != replayed_text for captured in forwarded):
        raise EvaluationError("Captured provider content differs from the reconstructed transformation")
    return [(start, end) for start, end, _ in replay.edits]


def exposure_for(span: SpanKey, removed: list[tuple[int, int]]) -> str:
    _, start, end = span
    covered = sum(max(0, min(end, right) - max(start, left)) for left, right in removed)
    if covered == end - start:
        return "protected"
    return "partial" if covered else "exposed"


def provider_content(args: tuple, kwargs: dict) -> str:
    if kwargs or len(args) != 1 or not isinstance(args[0], dict):
        raise EvaluationError("Provider must receive exactly one positional request object")
    payload = args[0]
    if payload.keys() != {"model", "messages"} or payload["model"] != MODEL:
        raise EvaluationError("Provider request has unexpected fields or model")
    messages = payload["messages"]
    if not isinstance(messages, list) or len(messages) != 1:
        raise EvaluationError("Provider request must contain exactly one message")
    message = messages[0]
    if (not isinstance(message, dict) or message.keys() != {"role", "content"}
            or message["role"] != "user" or not isinstance(message["content"], str)):
        raise EvaluationError("Provider message has unexpected fields, role or content type")
    return message["content"]


def evaluate(records: list[dict]) -> list[MessageResult]:
    if main.TRANSFORMATION_MODE != MODE:
        raise EvaluationError(f"Expected gateway transformation mode {MODE}")
    results = []
    provider = Mock(wraps=mock_chat_completion)
    with (
        patch.object(main, "mock_chat_completion", provider),
        TestClient(main.app, raise_server_exceptions=False) as client,
    ):
        for record in records:
            text = record["text"]
            try:
                predictions = Counter((span.category, span.start, span.end) for span in detection.detect(text))
            except Exception as error:
                raise EvaluationError(f"{record['id']}: detector failed ({type(error).__name__})") from None
            result = MessageResult(
                record["id"], record["language"], record["kind"],
                Counter((entity["category"], entity["start"], entity["end"]) for entity in record["entities"]),
                predictions,
            )
            if any(category not in CATEGORIES or not 0 <= start < end <= len(text)
                   for category, start, end in result.predicted):
                raise EvaluationError(f"{result.id}: detector returned an invalid span")

            provider.reset_mock()
            try:
                response = client.post("/v1/chat/completions", json={
                    "model": MODEL, "messages": [{"role": "user", "content": text}],
                })
                result.status = response.status_code
                if result.status != 200:
                    result.errors.append(f"HTTP {result.status}")
            except Exception as error:
                result.errors.append(f"TestClient failed ({type(error).__name__})")

            result.calls = provider.call_count
            if result.calls != 1:
                result.errors.append(f"expected one provider call, observed {result.calls}")
            if result.calls:
                try:
                    captured = [provider_content(call.args, call.kwargs) for call in provider.call_args_list]
                    removed = verified_coverage(text, captured)
                    result.exposure = [(span, exposure_for(span, removed)) for span in result.expected.elements()]
                except EvaluationError as error:
                    result.errors.append(str(error))
                except Exception as error:
                    result.errors.append(f"Transformer replay failed ({type(error).__name__})")
            results.append(result)
    provider.reset_mock()
    return results


def exposure_totals(results: list[MessageResult], categories: tuple[str, ...]) -> Counter:
    totals = Counter()
    for result in results:
        if not result.calls:
            continue
        if result.exposure is None:
            raise EvaluationError(f"{result.id}: missing source coverage for a forwarded message")
        totals["forwarded"] += sum(count for span, count in result.expected.items() if span[0] in categories)
        totals.update(outcome for span, outcome in result.exposure if span[0] in categories)
    if totals["forwarded"] != totals["protected"] + totals["partial"] + totals["exposed"]:
        raise EvaluationError("Forwarded entity totals do not reconcile")
    return totals


def table(headers: tuple[str, ...], rows) -> str:
    def line(values) -> str:
        return "| " + " | ".join(str(value) for value in values) + " |"

    return "\n".join([line(headers), line(("---",) * len(headers)), *(line(row) for row in rows)])


def span_summary(spans) -> str:
    return ", ".join(f"`{category} [{start}:{end}]`" for category, start, end in sorted(spans)) or "None"


def failure_examples(results: list[MessageResult]) -> str:
    examples = {}
    for result in results:
        if not result.expected and result.predicted:
            examples.setdefault("Zero-entity message flagged by a structural rule.", (
                result.id, "None", span_summary(result.predicted.elements()),
            ))
        misses = result.expected - result.predicted
        for span, outcome in result.exposure or ():
            if span not in misses:
                continue
            category, start, end = span
            nearby = [prediction for prediction in result.predicted.elements()
                      if prediction[1] < end and start < prediction[2]]
            if outcome == "partial":
                note = "An overlapping replacement left part of the occurrence exposed."
            elif outcome == "protected":
                note = "The occurrence was fully removed despite the exact-span miss."
            elif category in SUPPORTED:
                note = "A supported category was missed and the occurrence remained fully exposed."
            else:
                note = "A future-category occurrence remained fully exposed."
            examples.setdefault(note, (result.id, span_summary([span]), span_summary(nearby)))
    return table(("Development ID", "Expected", "Predicted at occurrence", "Observation"),
                 [(*values, note) for note, values in examples.items()])


def render_report(results: list[MessageResult], dataset_hash: str, revision: str, detector_hash: str) -> str:
    groups = [("All", results), *((language, [r for r in results if r.language == language]) for language in LANGUAGES)]
    views = [(category, (category,)) for category in CATEGORIES] + [("Original three", SUPPORTED), ("All eight", CATEGORIES)]
    counts = {(group, view): detector_totals(rows, categories)
              for group, rows in groups for view, categories in views}
    for view, _ in views:
        if counts["All", view] != sum((counts[language, view] for language in LANGUAGES), Counter()):
            raise EvaluationError("Detection language totals do not reconcile")
    for group, _ in groups:
        for total_view, categories in [("All eight", CATEGORIES), ("Original three", SUPPORTED)]:
            if counts[group, total_view] != sum((counts[group, category] for category in categories), Counter()):
                raise EvaluationError("Detection category totals do not reconcile")

    sections = [
        "# DPDP Shield development evaluation",
        f"- Original production baseline commit `{ORIGINAL_REVISION}`\n"
        f"- Repository HEAD for this run `{revision}`\n"
        f"- `app/detection.py` SHA-256 `{detector_hash}`\n"
        f"- Development JSONL SHA-256 `{dataset_hash}`\n"
        f"- Python `{platform.python_version()}`\n"
        f"- Transformation mode `{MODE}`\n"
        "- Reproduce with `python -m evaluation.evaluate` from the repository root using the project environment.",
        "## Dataset\n\n" + table(
            ("Language", "Messages", *KINDS, "Sensitive", "Zero entities", "Gold entities", "Original three", "Future five"),
            [(name, len(rows), *(sum(r.kind == kind for r in rows) for kind in KINDS),
              sum(bool(r.expected) for r in rows), sum(not r.expected for r in rows),
              counts[name, "All eight"]["support"], counts[name, "Original three"]["support"],
              counts[name, "All eight"]["support"] - counts[name, "Original three"]["support"])
             for name, rows in groups],
        ),
        "## Exact-span detection\n\n"
        "Predictions and labels are matched as per-message multisets of `(category, start, end)`. "
        "Combined rows micro-average counts. The original-three view retains every message and filters both sides "
        "to EMAIL, MOBILE and PAN. Undefined ratios are `N/A`.",
    ]
    for group, _ in groups:
        rows = []
        for view, _ in views:
            metric = counts[group, view]
            tp, fp, fn = metric["tp"], metric["fp"], metric["fn"]
            rows.append((view, metric["support"], metric["predictions"], tp, fp, fn,
                         rate(tp, tp + fp), rate(tp, tp + fn), rate(2 * tp, 2 * tp + fp + fn)))
        sections.append(f"### {group}\n\n" + table(
            ("View", "Support", "Predictions", "TP", "FP", "FN", "Precision", "Recall", "F1"), rows,
        ))

    clean_rows = []
    for name, kind in [("All zero-entity", None), ("Ordinary clean", "clean"), ("Challenge negatives", "challenge")]:
        clean, flagged, spans = clean_counts(results, kind)
        clean_rows.append((name, clean, flagged, rate(flagged, clean), spans))
    sections.append("## Clean-message false positives\n\n" + table(
        ("Group", "Messages", "Flagged", "False-positive rate", "False-positive spans"), clean_rows,
    ))

    sections.append("## Gateway execution\n\n" + table(("Measure", "Count"), [
        ("Requests attempted", len(results)),
        ("Requests reaching provider", sum(r.calls > 0 for r in results)),
        ("Total provider calls", sum(r.calls for r in results)),
        ("Requests reaching provider exactly once", sum(r.calls == 1 for r in results)),
        ("Successful gateway responses (HTTP 200)", sum(r.status == 200 for r in results)),
        ("Requests with zero provider calls", sum(r.calls == 0 for r in results)),
        ("Requests with unexpected call counts (including zero)", sum(r.calls != 1 for r in results)),
        ("HTTP or request execution failures", sum(r.status != 200 for r in results)),
        ("Forwarded requests with unverified provider arguments or coverage", sum(r.calls > 0 and r.exposure is None for r in results)),
    ]))
    errors = [f"- `{result.id}` · {error}" for result in results for error in result.errors]
    if errors:
        sections.append("### Evaluation errors\n\n" + "\n".join(errors))

    if any(r.calls and r.exposure is None for r in results):
        sections.append("## Forwarded leakage\n\nLeakage rates are unavailable because source coverage could not be verified for every forwarded request.")
    else:
        sections.extend(leakage_sections(results, groups))
    sections.append("## Representative failures\n\n" + failure_examples(results))
    sections.append(
        "## Method and limitations\n\n"
        "Each request sends one user message to the existing FastAPI route and starts a fresh token mapping. "
        "The in-process mock returns the same synthetic assistant reply. The harness verifies the "
        "provider argument’s model, fields, message count and role. A fresh production transformer replays the "
        "request and records the original intervals it replaces. Unchanged source gaps plus the actual replacements "
        "must reconstruct the exact captured provider text. This assumes deterministic, position-preserving "
        "transformation for one input message.\n\n"
        "A forwarded occurrence is fully protected when all its source characters were removed, partially exposed "
        "when some survived, and fully exposed when all survived. Each occurrence is measured independently. "
        "Coverage uses merged replacement regions and is independent of the replacement category. If a reply fails "
        "after the mock call, the outbound exposure still counts when the provider argument can be verified. "
        "Requests that never reach the provider are outside leakage denominators. Message-level leakage is the "
        "share of forwarded sensitive messages with at least one exposed or partially exposed occurrence. "
        "Source-character coverage does not measure residual identity inference from context or tokens. "
        "The synthetic development corpus provides no estimate of real traffic or held-out performance."
    )
    return "\n\n".join(sections) + "\n"


def leakage_sections(results: list[MessageResult], groups) -> list[str]:
    by_category = [(category, exposure_totals(results, (category,))) for category in CATEGORIES]
    by_language = [(name, exposure_totals(rows, CATEGORIES)) for name, rows in groups]
    overall = by_language[0][1]
    if (sum((total for _, total in by_category), Counter()) != overall
            or sum((total for _, total in by_language[1:]), Counter()) != overall):
        raise EvaluationError("Leakage category or language totals do not reconcile")
    entity_rows = [(name, counts["forwarded"], counts["protected"], counts["partial"], counts["exposed"],
                    rate(counts["partial"] + counts["exposed"], counts["forwarded"]))
                   for name, counts in [*by_category, ("Original three", exposure_totals(results, SUPPORTED)), *by_language]]
    message_rows = []
    for name, rows in groups:
        sensitive = [result for result in rows if result.calls and result.expected]
        leaking = sum(any(outcome != "protected" for _, outcome in result.exposure) for result in sensitive)
        message_rows.append((name, len(sensitive), leaking, rate(leaking, len(sensitive))))
    return ["## Forwarded leakage\n\n" + table(
        ("View", "Gold forwarded", "Fully protected", "Partially exposed", "Fully exposed", "Entity leakage rate"), entity_rows,
    ), table(("Language", "Forwarded sensitive messages", "Leaking messages", "Message leakage rate"), message_rows)]


def cli() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write a new Markdown report instead of printing it")
    args = parser.parse_args()
    try:
        if args.output and (args.output.suffix != ".md" or args.output.exists()):
            raise EvaluationError("Report output must be a new .md file")
        data = DEVELOPMENT.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest != FROZEN_SHA256["development"]:
            raise EvaluationError("Development dataset SHA-256 differs from the frozen hash")
        records = [json.loads(line) for line in data.decode("utf-8").removesuffix("\n").split("\n")]
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT.parent, text=True).strip()
        detector_hash = hashlib.sha256(Path(detection.__file__).read_bytes()).hexdigest()
        results = evaluate(records)
        report = render_report(results, digest, revision, detector_hash)
        if any(result.errors for result in results):
            print(report, end="")
            parser.exit(1, "Evaluation encountered gateway or attribution errors. See the report above.\n")
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x", encoding="utf-8", newline="\n") as output:
                output.write(report)
        else:
            print(report, end="")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Evaluation failed: {error}\n")


if __name__ == "__main__":
    cli()
