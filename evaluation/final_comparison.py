"""Run the frozen rules and hybrid comparison, using development data by default."""

import argparse
import hashlib
import json
import platform
import subprocess
import sys
from collections import Counter
from html import escape
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from unittest.mock import patch

from app import main, person
from evaluation.compare_hybrid import (
    CLEAN_GROUPS, GROUPS, MODES, VIEWS, detection_cells, deterministic_digest, entity_cells,
    group_results, message_leakage, summarize,
)
from evaluation.evaluate import CATEGORIES, ROOT, MessageResult, evaluate, exposure_totals, load_frozen_jsonl
from evaluation.evaluate_ner import overlapping
from evaluation.scoring import EvaluationError, rate, span_summary, table
from evaluation.validate_dataset import EXPECTED_SIZE, FROZEN_SHA256

APPLICATION_BASELINE = "66af756"
GATEWAY_COLUMNS = (
    ("attempted", "Attempted"), ("reached", "Reached mock"), ("calls", "Mock calls"),
    ("http_200", "HTTP 200"), ("request_blocked", "Request blocked"),
    ("consent_denied", "Consent denied"), ("reply_withheld", "Reply withheld"),
    ("other_failure", "Other failures"), ("unverified", "Unverified outbound"),
)


def gateway_outcome(result: MessageResult) -> str:
    if (result.status == 200 and result.calls == 1 and result.exposure is not None
            and result.detection_valid and not result.errors):
        return "completed"
    if not result.calls and result.error_code in ("request_blocked", "consent_denied"):
        return result.error_code
    if result.calls and result.error_code in ("reply_blocked", "reply_processing_failed"):
        return "reply_withheld"
    return "other_failure"


def gateway_totals(results: list[MessageResult]) -> Counter:
    totals = Counter(gateway_outcome(result) for result in results)
    totals.update(
        attempted=len(results), reached=sum(r.calls > 0 for r in results), calls=sum(r.calls for r in results),
        http_200=sum(r.status == 200 for r in results), unverified=sum(bool(r.calls) and r.exposure is None for r in results),
    )
    if (totals["completed"] + sum(totals[key] for key in ("request_blocked", "consent_denied", "reply_withheld", "other_failure"))
            != totals["attempted"] or totals["calls"] - totals["reached"] != sum(max(0, r.calls - 1) for r in results)):
        raise EvaluationError("Gateway outcome or call totals do not reconcile")
    return totals


def representative_failures(results: list[MessageResult], mode: str) -> list[tuple]:
    examples = []
    seen = set()
    for result in results:
        misses = result.expected - result.predicted
        false_predictions = result.predicted - result.expected
        exposure = result.exposure or []
        classes = (
            ("Missed identifier", any(span[0] != "ADDRESS" and not overlapping(span, result.predicted) for span in misses)),
            ("Partial exposure", any(outcome == "partial" for _, outcome in exposure)),
            ("Boundary or category error", any(overlapping(span, false_predictions) for span in misses)),
            ("Clean-message false positive", not result.expected and bool(false_predictions)),
            ("Unsupported ADDRESS exposure", any(span[0] == "ADDRESS" and outcome != "protected" for span, outcome in exposure)),
            ("PERSON recognition error", mode == "hybrid" and any(span[0] == "PERSON" for span in misses + false_predictions)),
            ("Hinglish false detection", result.language == "hinglish" and bool(false_predictions)),
        )
        labels = [label for label, observed in classes if observed and label not in seen]
        if labels:
            seen.update(labels)
            text = result.forwarded_text
            excerpt = "Unavailable"
            if text is not None:
                clipped = text if len(text) <= 160 else text[:159] + "…"
                excerpt = "<code>" + escape(json.dumps(clipped, ensure_ascii=False)).replace("|", "&#124;") + "</code>"
            examples.append((mode, result.id, result.language, ", ".join(labels),
                             span_summary(result.expected.elements()), span_summary(result.predicted.elements()), excerpt))
    return examples


def collect(records: list[dict], mode: main.DetectionMode) -> dict:
    with patch.object(main, "load_person_recognizer", wraps=main.load_person_recognizer) as load:
        results = evaluate(records, frozen_mode=mode)
    if load.call_count != (1 if mode == "hybrid" else 0) or (mode == "rules" and "spacy" in sys.modules):
        raise EvaluationError(f"Unexpected model loading in {mode} mode")
    ids = [result.id for result in results]
    if ids != [record["id"] for record in records]:
        raise EvaluationError(f"Record order or coverage changed in {mode} mode")
    gateway = {name: gateway_totals(rows) for name, rows in group_results(results)}
    if gateway["All"] != gateway["English"] + gateway["Hinglish"]:
        raise EvaluationError("Gateway language totals do not reconcile")

    diagnostics = [
        (r.id, r.status, r.calls, r.error_code or "—", ", ".join(r.errors) or "Unexpected gateway outcome")
        for r in results if gateway_outcome(r) != "completed"
    ]
    run = {"mode": mode, "ids": ids, "gateway": gateway, "diagnostics": diagnostics}
    if diagnostics:
        verified = [r for r in results if r.calls and r.exposure is not None]
        run["verified_exposure"] = exposure_totals(verified, CATEGORIES)
        run["verified_messages"] = message_leakage(verified)
    else:
        run.update(groups=summarize(results), deterministic_digest=deterministic_digest(results),
                   examples=representative_failures(results, mode))
    return run


def run_worker(mode: str, records: str) -> dict:
    # Workers receive the same records over stdin and never select or open a dataset.
    completed = subprocess.run(
        [sys.executable, "-m", "evaluation.final_comparison", "--worker", mode],
        input=records, capture_output=True, encoding="utf-8",
    )
    if completed.returncode:
        raise EvaluationError(f"{mode} worker failed ({completed.returncode})\n{completed.stderr.strip()}")
    return json.loads(completed.stdout)


def gateway_table(runs: tuple[dict, dict]) -> str:
    rows = []
    for name, _ in GROUPS:
        for run in runs:
            counts = run["gateway"][name]
            rows.append((name, run["mode"], *(counts.get(key, 0) for key, _ in GATEWAY_COLUMNS)))
    return table(("Language", "Mode", *(label for _, label in GATEWAY_COLUMNS)), rows)


def render_diagnostics(runs: tuple[dict, dict]) -> str:
    sections = ["# Incomplete comparison", gateway_table(runs)]
    for run in runs:
        if run["diagnostics"]:
            counts = run["verified_exposure"]
            sections.append(f"## {run['mode']} failures\n\n" + table(
                ("Record", "HTTP", "Mock calls", "Error code", "Issue"), run["diagnostics"],
            ))
            sections.append("Verified outbound subset only.\n\n" + table(
                ("Entities", "Fully protected", "Partially exposed", "Fully exposed", "Sensitive messages", "Leaking messages"),
                [(*(counts.get(key, 0) for key in ("forwarded", "protected", "partial", "exposed")),
                  *run["verified_messages"])],
            ))
    return "\n\n".join(sections) + "\n"


def render_comparison(runs: tuple[dict, dict], split: str, digest: str, environment: str) -> str:
    rules, hybrid = runs
    if rules["deterministic_digest"] != hybrid["deterministic_digest"]:
        raise EvaluationError("Deterministic predictions changed between the two modes")
    exact, clean, entities, messages = [], [], [], []
    for name, _ in GROUPS:
        left, right = (run["groups"][name] for run in runs)
        for view, _ in VIEWS:
            if view == "Original three":
                continue
            a, b = left["detection"][view], right["detection"][view]
            support = a.get("support", 0)
            if support != b.get("support", 0):
                raise EvaluationError(f"Annotated support differs for {name} {view}")
            exact.append((name, view, support, a.get("predictions", 0), *detection_cells(a),
                          b.get("predictions", 0), *detection_cells(b)))
            if name == "All" or view == "All eight":
                entities.append((name, view, *entity_cells(left["entity"][view]), *entity_cells(right["entity"][view])))
        for label, _ in CLEAN_GROUPS:
            a, b = left["clean"][label], right["clean"][label]
            if a[0] != b[0]:
                raise EvaluationError(f"Zero-entity message totals differ for {name} {label}")
            clean.append((name, label, a[0], a[1], a[2], rate(a[1], a[0]), b[1], b[2], rate(b[1], b[0])))
        messages.append((name, *(f"{leaking}/{forwarded} ({rate(leaking, forwarded)})"
                                 for forwarded, leaking in (left["message"], right["message"]))))

    examples = {}
    for run in runs:
        for mode, *example in run["examples"]:
            examples.setdefault(tuple(example), []).append(mode)
    sections = [
        f"# DPDP Shield · {'Development rehearsal' if split == 'development' else 'Held-out comparison'}",
        "## Environment and configuration\n\n" + environment + "\n"
        f"- Frozen `{split}` JSONL SHA-256 `{digest}`. Both modes processed the same {len(rules['ids'])} records in source order.\n"
        "- CPU-only expanded rules and expanded rules plus PERSON, one fresh process per mode. No language routing.\n"
        "- Tokenize, empty category policy, fixed local mock. One `user` message per `POST /v1/chat/completions`.\n"
        "- Isolated temporary SQLite per mode, explicit `demo_001` / `support_summary` grant, 30-day retention.",
        "## Exact-span detection\n\nCombined rows micro-average per-message category and boundary counts. "
        "The six deterministic predictions matched across modes record by record. Undefined ratios are `N/A`.\n\n" + table(
            ("Language", "View", "Support", "Rules predictions", "Rules TP/FP/FN", "P", "R", "F1",
             "Hybrid predictions", "Hybrid TP/FP/FN", "P", "R", "F1"), exact,
        ),
        "## Zero-entity false positives\n\n" + table(
            ("Language", "Group", "Messages", "Rules flagged", "FP spans", "Flag rate",
             "Hybrid flagged", "FP spans", "Flag rate"), clean,
        ),
        "## Forwarded entity leakage\n\n" + table(
            ("Language", "View", "Rules protected/partial/exposed", "Rules leakage",
             "Hybrid protected/partial/exposed", "Hybrid leakage"), entities,
        ),
        "## Forwarded message leakage\n\n" + table(
            ("Language", "Rules leaking sensitive messages", "Hybrid leaking sensitive messages"), messages,
        ),
        "## Gateway accounting\n\n" + gateway_table(runs),
        "## Representative observed failures\n\n" + (table(
            ("Mode", "Record", "Language", "Observation", "Annotations", "Predictions", "Verified mock text"),
            [(" and ".join(modes), *example) for example, modes in examples.items()],
        ) if examples else "No representative failures were observed."),
        "## Limitations\n\nLeakage counts surviving annotated source characters in the independently captured "
        "mock argument after verifying replay. Partial and full exposure both count as leakage. A wrong or overlapping "
        "candidate can protect an exact-span miss. ADDRESS is unsupported in both modes. The synthetic corpus and "
        "position coverage give no estimate of real traffic, identity inference, or production latency.",
    ]
    return "\n\n".join(sections) + "\n"


def environment_details() -> str:
    if sys.version_info[:2] != (3, 12):
        raise EvaluationError("The frozen protocol requires Python 3.12")
    if (version("spacy"), version(person.MODEL)) != (person.SPACY_VERSION, person.MODEL_VERSION):
        raise EvaluationError("Installed spaCy or model version differs from the final protocol")
    git = ["git", "-C", str(ROOT.parent)]
    if subprocess.run([*git, "diff", "--quiet", APPLICATION_BASELINE, "--", "app/"], check=False).returncode:
        raise EvaluationError(f"Cannot verify application files against {APPLICATION_BASELINE}")
    head = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    sources = ("final_comparison.py", "compare_hybrid.py", "evaluate.py", "evaluate_ner.py", "scoring.py",
               "build_dataset.py", "validate_dataset.py")
    fingerprint = hashlib.sha256()
    for name in sources:
        fingerprint.update(name.encode() + b"\0" + (ROOT / name).read_bytes() + b"\0")
    libraries = ("fastapi", "starlette", "httpx2", "spacy", person.MODEL)
    versions = ", ".join(f"{name} `{version(name)}`" for name in libraries)
    return (f"- Application baseline `{APPLICATION_BASELINE}`. Run HEAD `{head}`.\n"
            f"- Harness source SHA-256 `{fingerprint.hexdigest()}`.\n"
            f"- Python `{platform.python_version()}` on `{platform.platform()}`. {versions}.")


def cli() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--split", choices=FROZEN_SHA256, default="development")
    parser.add_argument("--confirm-heldout", action="store_true", help="Confirm separately authorized held-out access")
    parser.add_argument("--output", type=Path, help="Write a new Markdown report")
    parser.add_argument("--worker", choices=MODES, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker and (args.split != "development" or args.output or args.confirm_heldout):
        parser.error("workers only accept records over stdin")
    if (args.split == "heldout") != args.confirm_heldout:
        parser.error("held-out execution requires both --split heldout and --confirm-heldout")
    if args.split == "heldout" and not args.output:
        parser.error("held-out execution requires a new Markdown output path")
    if args.output and (args.output.suffix != ".md" or args.output.exists() or not args.output.parent.is_dir()):
        parser.error("report output must be a new .md file in an existing directory")
    try:
        if args.worker:
            print(json.dumps(collect(json.load(sys.stdin), args.worker)))
            return
        environment = environment_details()
        records, digest = load_frozen_jsonl(ROOT / "data" / f"{args.split}.jsonl", FROZEN_SHA256[args.split])
        if len(records) != EXPECTED_SIZE[args.split][0]:
            raise EvaluationError("Record count differs from the frozen split metadata")
        worker_input = json.dumps(records)
        runs = (run_worker("rules", worker_input), run_worker("hybrid", worker_input))
        if (tuple(run["mode"] for run in runs) != MODES
                or any(run["ids"] != [record["id"] for record in records] for run in runs)):
            raise EvaluationError("Workers must process identical records in source order in their assigned modes")
        if any(run["diagnostics"] for run in runs):
            print(render_diagnostics(runs), file=sys.stderr, end="")
            raise EvaluationError("Comparison encountered gateway or attribution failures. Report withheld.")
        report = render_comparison(runs, args.split, digest, environment)
        if args.output:
            with args.output.open("x", encoding="utf-8", newline="\n") as output:
                output.write(report)
        else:
            print(report, end="")
    except (OSError, PackageNotFoundError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Comparison failed: {error}\n")


if __name__ == "__main__":
    cli()
