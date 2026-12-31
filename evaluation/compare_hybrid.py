"""Compare the production rules and hybrid gateways in separate local processes."""

import argparse
import hashlib
import json
import math
import os
import platform
import subprocess
import sys
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

from app import main, person
from evaluation.evaluate import (
    CATEGORIES, DETERMINISTIC, SUPPORTED, MessageResult, clean_counts, detector_totals,
    evaluate, exposure_totals, failure_examples, load_development, overlap_rows,
)
from evaluation.evaluate_ner import WARMUP, memory_mib
from evaluation.scoring import EvaluationError, rate, table

MODES = ("rules", "hybrid")
GROUPS = (("All", None), ("English", "en"), ("Hinglish", "hinglish"))
VIEWS = tuple((category, (category,)) for category in CATEGORIES) + (
    ("Original three", SUPPORTED), ("Six deterministic", DETERMINISTIC), ("All eight", CATEGORIES),
)
CLEAN_GROUPS = (("All zero-entity", None), ("Ordinary clean", "clean"), ("Challenge negatives", "challenge"))


def group_results(results: list[MessageResult]):
    for name, language in GROUPS:
        yield name, results if language is None else [r for r in results if r.language == language]


def message_leakage(results: list[MessageResult]) -> list[int]:
    sensitive = [r for r in results if r.calls and r.expected]
    leaking = sum(any(outcome != "protected" for _, outcome in r.exposure) for r in sensitive)
    return [len(sensitive), leaking]


def summarize(results: list[MessageResult]) -> dict:
    groups = {}
    for name, rows in group_results(results):
        entity = {view: dict(exposure_totals(rows, categories)) for view, categories in VIEWS}
        regions = overlap_rows(rows)
        groups[name] = {
            "detection": {view: dict(detector_totals(rows, categories)) for view, categories in VIEWS},
            "entity": entity,
            "message": message_leakage(rows),
            "clean": {label: clean_counts(rows, kind) for label, kind in CLEAN_GROUPS},
            "false_positive_messages": sum(bool(r.predicted - r.expected) for r in rows),
            "gateway": [len(rows), sum(r.calls > 0 for r in rows), sum(r.calls for r in rows),
                        sum(r.status == 200 for r in rows), sum(r.status != 200 for r in rows)],
            "overlap": [len(regions), len({region[0] for region in regions})],
        }
    for measure in ("detection", "entity"):
        for view, _ in VIEWS:
            combined = sum((Counter(groups[name][measure][view]) for name in ("English", "Hinglish")), Counter())
            if Counter(groups["All"][measure][view]) != combined:
                raise EvaluationError(f"Language totals do not reconcile for {view} {measure}")
    for group in groups.values():
        for measure in ("detection", "entity"):
            for view, categories in VIEWS[len(CATEGORIES):]:
                combined = sum((Counter(group[measure][category]) for category in categories), Counter())
                if Counter(group[measure][view]) != combined:
                    raise EvaluationError(f"Category totals do not reconcile for {view} {measure}")
    for measure in ("message", "gateway"):
        combined = [sum(counts) for counts in zip(groups["English"][measure], groups["Hinglish"][measure], strict=True)]
        if groups["All"][measure] != combined:
            raise EvaluationError(f"Language totals do not reconcile for {measure}")
    for label, _ in CLEAN_GROUPS:
        english, hinglish = (groups[name]["clean"][label] for name in ("English", "Hinglish"))
        if groups["All"]["clean"][label] != tuple(a + b for a, b in zip(english, hinglish, strict=True)):
            raise EvaluationError(f"Language totals do not reconcile for {label}")
    return groups


def deterministic_digest(results: list[MessageResult]) -> str:
    predictions = [
        (r.id, sorted((span, count) for span, count in r.predicted.items() if span[0] in DETERMINISTIC))
        for r in results
    ]
    return hashlib.sha256(json.dumps(predictions).encode()).hexdigest()


def collect() -> dict:
    records, digest = load_development()
    mode = main.get_detection_mode()
    initial_rss, _ = memory_mib()
    startup_times = []
    load_recognizer = main.load_person_recognizer

    def timed_load():
        start = perf_counter()
        recognizer = load_recognizer()
        startup_times.append(perf_counter() - start)
        return recognizer

    with patch.object(main, "load_person_recognizer", timed_load):
        results = evaluate(records, warmup=WARMUP)
    final_rss, peak_rss = memory_mib()
    errors = [(r.id, r.errors) for r in results if r.errors]
    if errors:
        raise EvaluationError(f"{mode} provider or gateway checks failed: {errors[:5]}")
    if len(startup_times) != (1 if mode == "hybrid" else 0):
        raise EvaluationError(f"Unexpected number of model initializations in {mode} mode")
    if mode == "rules" and "spacy" in sys.modules:
        raise EvaluationError("Rules-only evaluation unexpectedly imported spaCy")
    timings = sorted(r.request_seconds for r in results if r.request_seconds is not None)
    if len(timings) != len(records):
        raise EvaluationError(f"Missing HTTP timings in {mode} mode")
    return {
        "mode": mode,
        "dataset": digest,
        "deterministic_digest": deterministic_digest(results),
        "groups": summarize(results),
        "median_ms": 1000 * median(timings),
        "p95_ms": 1000 * timings[math.ceil(0.95 * len(timings)) - 1],
        "startup_ms": 1000 * startup_times[0] if startup_times else None,
        "rss_initial": initial_rss,
        "rss_final": final_rss,
        "rss_peak": peak_rss,
        "errors": failure_examples(results),
        "example_overlaps": overlap_rows(results)[:5],
    }


def detection_cells(counts: dict) -> tuple[str, str, str, str]:
    tp, fp, fn = (counts.get(key, 0) for key in ("tp", "fp", "fn"))
    return f"{tp}/{fp}/{fn}", rate(tp, tp + fp), rate(tp, tp + fn), rate(2 * tp, 2 * tp + fp + fn)


def entity_cells(counts: dict) -> tuple[str, str]:
    protected, partial, exposed = (counts.get(key, 0) for key in ("protected", "partial", "exposed"))
    forwarded = counts.get("forwarded", 0)
    return f"{protected}/{partial}/{exposed}", f"{partial + exposed}/{forwarded} ({rate(partial + exposed, forwarded)})"


def render_comparison(rules: dict, hybrid: dict) -> str:
    if rules["dataset"] != hybrid["dataset"] or (rules["mode"], hybrid["mode"]) != MODES:
        raise EvaluationError("Comparison must use both configured modes on the same development dataset")
    unchanged = rules["deterministic_digest"] == hybrid["deterministic_digest"]
    if not unchanged:
        raise EvaluationError("Deterministic predictions changed between configurations")

    exact, clean, entities, messages, gateway = [], [], [], [], []
    for name, _ in GROUPS:
        left, right = (run["groups"][name] for run in (rules, hybrid))
        for view, _ in VIEWS:
            a, b = left["detection"][view], right["detection"][view]
            exact.append((name, view, a["support"], *detection_cells(a), *detection_cells(b)))
            if name == "All" or view in ("All eight", "PERSON"):
                entities.append((name, view, *entity_cells(left["entity"][view]), *entity_cells(right["entity"][view])))
        for label, _ in CLEAN_GROUPS:
            a, b = left["clean"][label], right["clean"][label]
            clean.append((name, label, a[0], a[1], a[2], rate(a[1], a[0]), b[1], b[2], rate(b[1], b[0])))
        a, b = left["message"], right["message"]
        messages.append((name, f"{a[1]}/{a[0]} ({rate(a[1], a[0])})", f"{b[1]}/{b[0]} ({rate(b[1], b[0])})"))
        for mode, group in zip(MODES, (left, right), strict=True):
            gateway.append((name, mode, *group["gateway"], group["false_positive_messages"], *group["overlap"]))

    performance = []
    for label, key, unit in (
        ("Warm HTTP median", "median_ms", "ms"), ("Warm HTTP p95", "p95_ms", "ms"),
        ("Model import, load and startup check", "startup_ms", "ms"),
        ("Process RSS before gateway startup", "rss_initial", "MiB"),
        ("Process RSS after the evaluation pass", "rss_final", "MiB"),
        ("Peak process RSS through the pass", "rss_peak", "MiB"),
    ):
        a, b = rules[key], hybrid[key]
        performance.append((label, "N/A" if a is None else f"{a:.3f} {unit}", f"{b:.3f} {unit}",
                            "N/A" if a is None else f"{b-a:+.3f} {unit}"))

    sections = [
        "# Task 4.3B · Rules and hybrid gateway comparison",
        "## Environment and reproduction\n\n"
        f"- Python `{platform.python_version()}` on `{platform.platform()}`. FastAPI `{version('fastapi')}`, "
        f"Starlette `{version('starlette')}`, HTTPX2 `{version('httpx2')}`.\n"
        f"- spaCy `{version('spacy')}` and `{person.MODEL}` `{version(person.MODEL)}` on CPU in hybrid mode. "
        "The tokenizer and NER with its internal encoder run locally. Rules mode leaves spaCy unloaded.\n"
        f"- Frozen development JSONL SHA-256 `{rules['dataset']}`. Revisions `f0bc976` (expanded rules) and "
        "`1ace922` (standalone model evaluation) precede the integration.\n\n"
        "```sh\npython3.12 -m venv evaluation/.venv\n"
        "evaluation/.venv/bin/python -m pip install --only-binary=:all: -r requirements.txt -r evaluation/requirements-ner.txt\n"
        "evaluation/.venv/bin/python -m evaluation.compare_hybrid\n```",
        "## Exact-span detection\n\nEvery deterministic candidate was identical at the record level. Each mode uses "
        "the same per-message exact category and boundary scoring. Language labels group results after inference.\n\n" + table(
            ("Language", "View", "Gold", "Rules TP/FP/FN", "P", "R", "F1", "Hybrid TP/FP/FN", "P", "R", "F1"), exact,
        ),
        "## Zero-entity false positives\n\n" + table(
            ("Language", "Group", "Messages", "Rules flagged", "FP spans", "Flag rate",
             "Hybrid flagged", "FP spans", "Flag rate"), clean,
        ),
        "## Captured provider exposure\n\n" + table(
            ("Language", "View", "Rules protected/partial/exposed", "Rules leakage",
             "Hybrid protected/partial/exposed", "Hybrid leakage"), entities,
        ),
        table(("Language", "Rules leaking sensitive messages", "Hybrid leaking sensitive messages"), messages),
        "## Gateway execution and candidate overlaps\n\n" + table(
            ("Language", "Mode", "Attempted", "Reached mock", "Provider calls", "HTTP 200", "HTTP failures",
             "Messages with any FP", "Mixed unions", "Messages with mixed unions"), gateway,
        ),
        "## Warm request timing and process memory\n\n" + table(("Measure", "Rules", "Hybrid", "Hybrid − rules"), performance),
        f"Each mode ran in a fresh process on the same interpreter and made {len(WARMUP)} synthetic warm-up requests "
        "before 240 measured tokenize requests. `perf_counter()` surrounds only `TestClient.post`. Direct detector "
        "calls, provider verification, transformation replay, scoring and dataset loading are outside the timer. "
        "The p95 uses nearest rank. TestClient measures the in-process route, including reply scanning. "
        "The startup figure includes the optional package import and one local model check. RSS and peak RSS use "
        "the same process-level method as the standalone experiment and include the evaluator and its workload.",
        "## Representative hybrid failures\n\n" + hybrid["errors"],
    ]
    if hybrid["example_overlaps"]:
        sections.append("## Example mixed-category unions\n\n" + table(
            ("Development ID", "Union span", "Categories"), hybrid["example_overlaps"],
        ))
    sections.append(
        "## Provider attribution and limits\n\nEach request sent one user message to the actual gateway and the "
        "same fixed in-process mock. The evaluator verified model, message fields, role, and content against a "
        "position-preserving replay using the same configured detector. A coverage mismatch aborts the comparison. "
        "The leakage counts measure annotated positions remaining in the captured outbound text. Overlapping or "
        "wrong-boundary candidates can remove some or all of a missed exact span. Source coverage does not measure "
        "identity inference, and these synthetic results do not establish real-traffic performance or deployment latency."
    )
    return "\n\n".join(sections) + "\n"


def run_worker(mode: str) -> dict:
    completed = subprocess.run(
        [sys.executable, "-m", "evaluation.compare_hybrid", "--worker"],
        env={**os.environ, main.DETECTION_MODE_ENV: mode}, capture_output=True, text=True,
    )
    if completed.returncode:
        raise EvaluationError(f"{mode} evaluation failed: {completed.stderr.strip()}")
    return json.loads(completed.stdout)


def cli() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write a new Markdown comparison instead of printing")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.output and (args.output.suffix != ".md" or args.output.exists()):
        parser.error("report output must be a new .md file")
    try:
        if args.worker:
            print(json.dumps(collect()))
            return
        report = render_comparison(*(run_worker(mode) for mode in MODES))
        if args.output:
            with args.output.open("x", encoding="utf-8", newline="\n") as output:
                output.write(report)
        else:
            print(report, end="")
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Comparison failed: {error}\n")


if __name__ == "__main__":
    cli()
