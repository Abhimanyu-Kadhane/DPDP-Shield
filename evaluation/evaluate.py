"""Evaluate the current detector and gateway on the frozen development split."""

import argparse
import hashlib
import json
import os
import platform
import subprocess
from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from app import consent, detection, main, transformation
from app.provider import mock_chat_completion
from evaluation.build_dataset import CATEGORIES, KINDS, LANGUAGES, ROOT
from evaluation.scoring import EvaluationError, SpanKey, exact_counts, exact_totals, rate, span_summary, table
from evaluation.validate_dataset import FROZEN_SHA256

ORIGINAL_REVISION = "de4986e"
MODEL = "mock"
MODE = "tokenize"
CHAT_URL = "/v1/chat/completions"
CONSENT_HEADERS = {"X-DPDP-Subject-ID": "demo_001", "X-DPDP-Purpose": "support_summary"}
SUPPORTED = ("EMAIL", "MOBILE", "PAN")
DETERMINISTIC = (*SUPPORTED, "AADHAAR", "UPI", "BANK_ACCOUNT")
DEVELOPMENT = ROOT / "data" / "development.jsonl"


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
    request_seconds: float | None = None
    error_code: str | None = None
    forwarded_text: str | None = None
    detection_valid: bool = True


def detector_totals(results: list[MessageResult], categories: tuple[str, ...]) -> Counter:
    if any(not result.detection_valid for result in results):
        raise EvaluationError("Detection totals require valid predictions for every message")
    return exact_totals(
        (
            Counter({span: count for span, count in result.expected.items() if span[0] in categories}),
            Counter({span: count for span, count in result.predicted.items() if span[0] in categories}),
        )
        for result in results
    )


def clean_counts(results: list[MessageResult], kind: str | None = None) -> tuple[int, int, int]:
    clean = [result for result in results if not result.expected and (kind is None or result.kind == kind)]
    return len(clean), sum(bool(result.predicted) for result in clean), sum(r.predicted.total() for r in clean)


class TracingTransformer(transformation.Transformer):
    """Record the production transformer’s actual replacement operations during a replay."""

    def __init__(self, detector: detection.Detector | None = None) -> None:
        super().__init__(MODE, detector)
        self.edits: list[tuple[int, int, str]] = []

    def _replacement(self, text: str, region: transformation._ResolvedRegion) -> str:
        replacement = super()._replacement(text, region)
        self.edits.append((region.start, region.end, replacement))
        return replacement


def verified_coverage(
    text: str, forwarded: list[str], detector: detection.Detector | None = None,
) -> list[tuple[int, int]]:
    replay = TracingTransformer(detector)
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


def request_payload(text: str) -> dict:
    return {"model": MODEL, "messages": [{"role": "user", "content": text}]}


def gateway_error_code(response) -> str | None:
    try:
        body = response.json()
    except ValueError:
        return None
    error = body.get("error") if isinstance(body, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    return code if isinstance(code, str) else None


def evaluate(
    records: list[dict], *, warmup: tuple[str, ...] = (), frozen_mode: main.DetectionMode | None = None,
) -> list[MessageResult]:
    if main.TRANSFORMATION_MODE != MODE:
        raise EvaluationError(f"Expected gateway transformation mode {MODE}")
    results = []
    provider = Mock(wraps=mock_chat_completion)
    with TemporaryDirectory() as directory, ExitStack() as contexts:
        database = Path(directory).resolve() / "consent.sqlite3"
        environment = {consent.DB_PATH_ENV: str(database)}
        if frozen_mode is not None:
            environment.update({
                main.DETECTION_MODE_ENV: frozen_mode,
                main.CATEGORY_POLICY_ENV: "{}",
                consent.RETENTION_DAYS_ENV: "30",
            })
        contexts.enter_context(patch.dict(os.environ, environment))
        contexts.enter_context(patch.object(main, "mock_chat_completion", provider))
        client = contexts.enter_context(
            TestClient(main.app, raise_server_exceptions=False, headers=CONSENT_HEADERS.copy())
        )
        if frozen_mode is not None and (
            main.get_detection_mode() != frozen_mode or main.MODEL != MODEL
            or main.app.state.category_policy != {} or main.app.state.consent_db != database
            or main.app.state.consent_retention_seconds != 30 * consent.SECONDS_PER_DAY
        ):
            raise EvaluationError("Effective gateway configuration differs from the final protocol")
        consent.set_decision(
            consent.database_path(), CONSENT_HEADERS["X-DPDP-Subject-ID"],
            CONSENT_HEADERS["X-DPDP-Purpose"], "granted",
        )
        detector = main.app.state.detector
        for text in warmup:
            provider.reset_mock()
            response = client.post(CHAT_URL, json=request_payload(text))
            if response.status_code != 200 or provider.call_count != 1:
                raise EvaluationError("Gateway warm-up must return HTTP 200 and call the provider once")
            provider_content(provider.call_args.args, provider.call_args.kwargs)

        for record in records:
            text = record["text"]
            result = MessageResult(
                record["id"], record["language"], record["kind"],
                Counter((entity["category"], entity["start"], entity["end"]) for entity in record["entities"]),
                Counter(),
            )
            provider.reset_mock()
            payload = request_payload(text)
            try:
                start_time = perf_counter() if frozen_mode is None else None
                response = client.post(CHAT_URL, json=payload)
                if start_time is not None:
                    result.request_seconds = perf_counter() - start_time
                result.status = response.status_code
                if result.status != 200:
                    result.error_code = gateway_error_code(response)
                    result.errors.append(f"HTTP {result.status}")
            except Exception as error:
                result.errors.append(f"TestClient failed ({type(error).__name__})")

            try:
                result.predicted = Counter((span.category, span.start, span.end) for span in detector(text))
                result.detection_valid = not any(
                    category not in CATEGORIES or not 0 <= start < end <= len(text)
                    for category, start, end in result.predicted
                )
                if not result.detection_valid:
                    result.errors.append("Detector returned an invalid span")
            except Exception as error:
                result.detection_valid = False
                result.errors.append(f"Independent detection failed ({type(error).__name__})")

            result.calls = provider.call_count
            if result.calls != 1:
                result.errors.append(f"expected one provider call, observed {result.calls}")
            if result.calls:
                try:
                    captured = [provider_content(call.args, call.kwargs) for call in provider.call_args_list]
                    removed = verified_coverage(text, captured, detector)
                    result.exposure = [(span, exposure_for(span, removed)) for span in result.expected.elements()]
                    result.forwarded_text = captured[0]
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


def failure_examples(results: list[MessageResult]) -> str:
    examples = {}
    for result in results:
        if not result.expected and result.predicted:
            category = next(iter(result.predicted))[0]
            examples.setdefault(("false positive", category), (
                result.id, "None", span_summary(result.predicted.elements()),
                "Zero-entity message received an unmatched candidate.",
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
                note = "An original-category occurrence remained fully exposed."
            else:
                note = "An occurrence outside the original three remained fully exposed."
            examples.setdefault((outcome, category), (result.id, span_summary([span]), span_summary(nearby), note))
    return table(("Development ID", "Expected", "Predicted at occurrence", "Observation"),
                 examples.values())


def overlap_rows(results: list[MessageResult]) -> list[tuple[str, str, str]]:
    overlaps = []
    for result in results:
        candidates = sorted((detection.Span(*span) for span in result.predicted), key=detection.span_sort_key)
        for region in transformation._resolve_overlaps(candidates):
            if len(region.categories) > 1:
                overlaps.append((result.id, f"[{region.start}:{region.end}]", ", ".join(sorted(region.categories))))
    return overlaps


def overlap_section(results: list[MessageResult]) -> str:
    overlaps = overlap_rows(results)
    messages = len({record_id for record_id, _, _ in overlaps})
    summary = f"## Mixed-category overlaps\n\n{len(overlaps)} union regions across {messages} development messages."
    if overlaps:
        summary += "\n\n" + table(("Development ID", "Union span", "Categories"), overlaps[:5])
    return summary


def render_report(results: list[MessageResult], dataset_hash: str, revision: str, detector_hash: str) -> str:
    groups = [("All", results), *((language, [r for r in results if r.language == language]) for language in LANGUAGES)]
    combined = [("Original three", SUPPORTED), ("Six deterministic", DETERMINISTIC), ("All eight", CATEGORIES)]
    views = [(category, (category,)) for category in CATEGORIES] + combined
    counts = {(group, view): detector_totals(rows, categories)
              for group, rows in groups for view, categories in views}
    for view, _ in views:
        if counts["All", view] != sum((counts[language, view] for language in LANGUAGES), Counter()):
            raise EvaluationError("Detection language totals do not reconcile")
    for group, _ in groups:
        for total_view, categories in combined:
            if counts[group, total_view] != sum((counts[group, category] for category in categories), Counter()):
                raise EvaluationError("Detection category totals do not reconcile")

    sections = [
        "# DPDP Shield development evaluation",
        f"- Original production baseline commit `{ORIGINAL_REVISION}`\n"
        f"- Repository HEAD for this run `{revision}`\n"
        f"- `app/detection.py` SHA-256 `{detector_hash}`\n"
        f"- Development JSONL SHA-256 `{dataset_hash}`\n"
        f"- Python `{platform.python_version()}`\n"
        f"- Detection mode `{main.get_detection_mode()}`\n"
        f"- Transformation mode `{MODE}`\n"
        "- Reproduce with `python -m evaluation.evaluate` from the repository root using the project environment.",
        "## Dataset\n\n" + table(
            ("Language", "Messages", *KINDS, "Sensitive", "Zero entities", "Gold entities", "Original three", "Six deterministic"),
            [(name, len(rows), *(sum(r.kind == kind for r in rows) for kind in KINDS),
              sum(bool(r.expected) for r in rows), sum(not r.expected for r in rows),
              counts[name, "All eight"]["support"], counts[name, "Original three"]["support"],
              counts[name, "Six deterministic"]["support"])
             for name, rows in groups],
        ),
        "## Exact-span detection\n\n"
        "Predictions and labels are matched as per-message multisets of `(category, start, end)`. "
        "Combined rows micro-average counts. The original-three and six-deterministic views retain every message "
        "and filter both sides to their category sets. The original set is EMAIL, MOBILE and PAN. The expanded set "
        "adds AADHAAR, UPI and BANK_ACCOUNT. Undefined ratios are `N/A`.",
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
    sections.append(overlap_section(results))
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
                   for name, counts in [*by_category, ("Original three", exposure_totals(results, SUPPORTED)),
                                        ("Six deterministic", exposure_totals(results, DETERMINISTIC)), *by_language]]
    message_rows = []
    for name, rows in groups:
        sensitive = [result for result in rows if result.calls and result.expected]
        leaking = sum(any(outcome != "protected" for _, outcome in result.exposure) for result in sensitive)
        message_rows.append((name, len(sensitive), leaking, rate(leaking, len(sensitive))))
    return ["## Forwarded leakage\n\n" + table(
        ("View", "Gold forwarded", "Fully protected", "Partially exposed", "Fully exposed", "Entity leakage rate"), entity_rows,
    ), table(("Language", "Forwarded sensitive messages", "Leaking messages", "Message leakage rate"), message_rows)]


def load_frozen_jsonl(path: Path, expected_digest: str) -> tuple[list[dict], str]:
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected_digest:
        raise EvaluationError(f"{path.name} SHA-256 differs from the frozen hash")
    records = [json.loads(line) for line in data.decode("utf-8").removesuffix("\n").split("\n")]
    return records, digest


def load_development() -> tuple[list[dict], str]:
    return load_frozen_jsonl(DEVELOPMENT, FROZEN_SHA256["development"])


def cli() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write a new Markdown report instead of printing it")
    args = parser.parse_args()
    try:
        if args.output and (args.output.suffix != ".md" or args.output.exists()):
            raise EvaluationError("Report output must be a new .md file")
        records, digest = load_development()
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
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Evaluation failed: {error}\n")


if __name__ == "__main__":
    cli()
