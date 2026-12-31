"""Measure direct mock and gateway latency on the frozen development workload."""

import argparse
import json
import os
import platform
import shlex
import sqlite3
import subprocess
import sys
from contextlib import ExitStack, nullcontext
from functools import partial
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
from math import ceil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import consent, main, person
from app.provider import mock_chat_completion
from evaluation.evaluate import CHAT_URL, CONSENT_HEADERS, MODE, MODEL, ROOT, load_development, request_payload
from evaluation.scoring import EvaluationError, table

APPLICATION_BASELINE = "66af756"
PROTOCOL_REVISION = "40b325a"
CONFIGURATIONS = ("direct", "rules", "hybrid")
LABELS = {"direct": "Direct mock", "rules": "Rules gateway", "hybrid": "Hybrid gateway"}
WORKLOAD_SIZE = 240
WARMUP_CALLS = 20
PASSES = 5


def latency_stats(samples: list[int]) -> tuple[float, int]:
    if not samples or any(type(sample) is not int or sample < 0 for sample in samples):
        raise EvaluationError("Expected nonnegative integer nanosecond observations")
    ordered = sorted(samples)
    return median(samples), ordered[ceil(0.95 * len(ordered)) - 1]


def summarize_passes(passes: list[list[int]], samples_per_pass: int = WORKLOAD_SIZE) -> tuple:
    if len(passes) != PASSES or any(len(samples) != samples_per_pass for samples in passes):
        raise EvaluationError(f"Expected {PASSES} complete passes of {samples_per_pass} observations each")
    pooled = [sample for samples in passes for sample in samples]
    return latency_stats(pooled), [latency_stats(samples) for samples in passes], pooled.count(0)


def validate_gateway_reply(response) -> None:
    if response.status_code != 200:
        raise EvaluationError(f"Gateway returned HTTP {response.status_code}")
    try:
        body = response.json()
    except ValueError:
        raise EvaluationError("Gateway returned invalid JSON") from None
    if not isinstance(body, dict) or body.keys() != {"model", "choices"} or body["model"] != MODEL:
        raise EvaluationError("Gateway returned an invalid chat response")
    choices = body["choices"]
    if (not isinstance(choices, list) or len(choices) != 1
            or not isinstance(choices[0], dict) or choices[0].keys() != {"message"}):
        raise EvaluationError("Gateway returned invalid chat choices")
    message = choices[0]["message"]
    if (not isinstance(message, dict) or message.keys() != {"role", "content"}
            or message["role"] != "assistant" or not isinstance(message["content"], str)):
        raise EvaluationError("Gateway returned an invalid assistant message")


def call_mock(payload: dict, measured: bool) -> int | None:
    if measured:
        start = perf_counter_ns()
        reply = mock_chat_completion(payload)
        elapsed = perf_counter_ns() - start
    else:
        reply = mock_chat_completion(payload)
        elapsed = None
    if reply != {"role": "assistant", "content": "The customer is waiting for a refund."}:
        raise EvaluationError("Direct mock returned an unexpected assistant reply")
    return elapsed


def call_gateway(client: TestClient, payload: dict, measured: bool) -> int | None:
    if measured:
        start = perf_counter_ns()
        response = client.post(CHAT_URL, json=payload)
        elapsed = perf_counter_ns() - start
    else:
        response = client.post(CHAT_URL, json=payload)
        elapsed = None
    validate_gateway_reply(response)
    return elapsed


def measure_workload(payloads: list[dict], call) -> dict:
    def checked_call(payload, pass_number, position):
        try:
            return call(payload, measured=pass_number > 0)
        except Exception as error:
            phase = f"pass {pass_number}" if pass_number else "warm-up"
            reason = str(error) if isinstance(error, EvaluationError) else type(error).__name__
            raise EvaluationError(f"{phase}, workload position {position}: {reason}") from None

    warmed = 0
    for position, payload in enumerate(payloads[:WARMUP_CALLS], 1):
        checked_call(payload, 0, position)
        warmed += 1
    passes = [
        [checked_call(payload, pass_number, position) for position, payload in enumerate(payloads, 1)]
        for pass_number in range(1, PASSES + 1)
    ]
    return {"warmup": warmed, "passes_ns": passes}


def measure_gateway(mode: str, payloads: list[dict]) -> dict:
    load_recognizer = main.load_person_recognizer
    load_times = []

    def timed_load():
        start = perf_counter_ns()
        recognizer = load_recognizer()
        load_times.append(perf_counter_ns() - start)
        return recognizer

    with TemporaryDirectory(prefix="dpdp-latency-") as directory, ExitStack() as client_lifespan:
        database = Path(directory).resolve() / "consent.sqlite3"
        settings = {
            main.DETECTION_MODE_ENV: mode,
            main.CATEGORY_POLICY_ENV: "{}",
            consent.RETENTION_DAYS_ENV: "30",
            consent.DB_PATH_ENV: str(database),
        }
        client_lifespan.enter_context(patch.dict(os.environ, settings))
        client = TestClient(main.app, headers=CONSENT_HEADERS.copy())
        startup_patch = patch.object(main, "load_person_recognizer", timed_load) if mode == "hybrid" else nullcontext()
        with startup_patch:
            start = perf_counter_ns()
            client_lifespan.enter_context(client)
            startup_ns = perf_counter_ns() - start

        state = main.app.state
        if (main.get_detection_mode() != mode or main.TRANSFORMATION_MODE != MODE or main.MODEL != MODEL
                or state.category_policy != {} or state.consent_db != database
                or state.consent_retention_seconds != 30 * consent.SECONDS_PER_DAY):
            raise EvaluationError("Effective gateway configuration differs from the frozen protocol")
        loads = load_recognizer.cache_info()
        expected_loads = int(mode == "hybrid")
        if (len(load_times) != expected_loads or loads.misses != expected_loads or loads.hits
                or (mode == "rules" and "spacy" in sys.modules)):
            raise EvaluationError(f"Unexpected recognizer initialization in {mode} mode")

        consent.set_decision(database, CONSENT_HEADERS["X-DPDP-Subject-ID"],
                             CONSENT_HEADERS["X-DPDP-Purpose"], "granted")
        result = measure_workload(payloads, partial(call_gateway, client))
        if load_recognizer.cache_info() != loads:
            raise EvaluationError("Recognizer loader was invoked during the request workload")
    return {**result, "startup_ns": startup_ns, "model_ns": load_times[0] if load_times else None}


def collect(mode: str) -> dict:
    records, digest = load_development()
    if len(records) != WORKLOAD_SIZE:
        raise EvaluationError(f"Expected {WORKLOAD_SIZE} development records")
    payloads = [request_payload(record["text"]) for record in records]
    if mode == "direct":
        result = {**measure_workload(payloads, call_mock), "startup_ns": None, "model_ns": None}
    else:
        result = measure_gateway(mode, payloads)
    return {**result, "mode": mode, "dataset": digest}


def run_worker(mode: str) -> dict:
    completed = subprocess.run(
        [sys.executable, "-m", "evaluation.benchmark_latency", "--worker", mode],
        capture_output=True, encoding="utf-8", cwd=ROOT.parent,
    )
    if completed.returncode:
        raise EvaluationError(f"{mode} worker failed ({completed.returncode})\n{completed.stderr.strip()}")
    result = json.loads(completed.stdout)
    if result["mode"] != mode or result["warmup"] != WARMUP_CALLS:
        raise EvaluationError(f"Unexpected configuration or warm-up count for {mode}")
    return result


def hardware_details() -> str:
    if sys.platform == "darwin":
        query = subprocess.run(
            ["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string", "hw.model", "hw.physicalcpu", "hw.memsize"],
            capture_output=True, text=True,
        )
        fields = query.stdout.splitlines()
        if query.returncode == 0 and len(fields) == 4:
            cpu, model, cores, memory = fields
            return f"{model}, {cpu}, {cores} physical cores, {int(memory) / 2**30:g} GiB RAM"
    return f"{platform.processor() or platform.machine()} processor"


def environment_details() -> str:
    if sys.version_info[:2] != (3, 12):
        raise EvaluationError("The benchmark requires the native Python 3.12 evaluation environment")
    if (version("spacy"), version(person.MODEL)) != (person.SPACY_VERSION, person.MODEL_VERSION):
        raise EvaluationError("Installed spaCy or model version differs from the frozen protocol")
    git = ["git", "-C", str(ROOT.parent)]
    for revision, path in ((APPLICATION_BASELINE, "app/"), (PROTOCOL_REVISION, "evaluation/final-protocol.md")):
        if subprocess.run([*git, "diff", "--quiet", revision, "--", path], check=False).returncode:
            raise EvaluationError(f"Cannot verify {path} against {revision}")
    head = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    fingerprint = sha256(Path(__file__).read_bytes()).hexdigest()
    libraries = ("fastapi", "starlette", "httpx2", "anyio", "pydantic", "spacy", person.MODEL)
    versions = ", ".join(f"{name} `{version(name)}`" for name in libraries)
    return (f"- Application baseline `{APPLICATION_BASELINE}`. Protocol commit `{PROTOCOL_REVISION}`. Run HEAD `{head}`.\n"
            f"- `benchmark_latency.py` SHA-256 `{fingerprint}`.\n"
            f"- {hardware_details()}. `{platform.platform()}`, `{platform.machine()}`. Python `{platform.python_version()}`.\n"
            f"- {versions}, SQLite `{sqlite3.sqlite_version}`.")


def format_ms(duration_ns: float, mode: str) -> str:
    return f"{duration_ns / 1_000_000:.{6 if mode == 'direct' else 3}f}"


def startup_cells(duration_ns: int | None) -> tuple[str, int]:
    if duration_ns is None:
        return "N/A", 0
    if type(duration_ns) is not int or duration_ns < 0:
        raise EvaluationError("Expected a nonnegative integer startup observation")
    return format_ms(duration_ns, "rules"), 1


def render_report(runs: list[dict], environment: str, command: str) -> str:
    if len({run["dataset"] for run in runs}) != 1:
        raise EvaluationError("Benchmark configurations used different development data")
    overall_rows, pass_columns, startup_rows = [], [], []
    for run in runs:
        mode = run["mode"]
        overall, by_pass, zeros = summarize_passes(run["passes_ns"])
        measured = sum(map(len, run["passes_ns"]))
        overall_rows.append((LABELS[mode], run["warmup"], measured, *(format_ms(n, mode) for n in overall), 0, zeros))
        pass_columns.append([" / ".join(format_ms(n, mode) for n in pair) for pair in by_pass])
        startup_rows.append((LABELS[mode], *startup_cells(run["startup_ns"]), *startup_cells(run["model_ns"])))
    total_warmup = sum(row[1] for row in overall_rows)
    total_measured = sum(row[2] for row in overall_rows)
    sections = [
        "# DPDP Shield · Latency benchmark",
        "## Run and workload\n\n" + environment + "\n"
        f"- Frozen `development.jsonl` SHA-256 `{runs[0]['dataset']}`. Each worker loaded the same {WORKLOAD_SIZE} records in source order.\n"
        f"- One native process per configuration, run sequentially at concurrency one. The first {WARMUP_CALLS} records warmed each configuration. "
        f"Each of the {PASSES} measured passes used the full workload in the same order.\n"
        f"- {total_warmup:,} warm-up calls and {total_measured:,} measured calls, {total_warmup + total_measured:,} calls in total.\n\n"
        "Run from the repository root with the existing evaluation environment.\n\n"
        f"```sh\n{command}\n```",
        "## Measurement boundaries\n\n"
        "Each request dictionary was prepared before timing. The direct baseline times only the call to the fixed local "
        "`mock_chat_completion(payload)` function. Gateway timings cover `TestClient.post` to `/v1/chat/completions`, "
        "including TestClient HTTP and framework handling, validation, SQLite consent lookup, scanning, transformation, "
        "the mock and reply processing. Hybrid scans requests and replies on CPU with the pinned PERSON model.\n\n"
        "Each gateway used one TestClient lifespan, tokenize mode, an empty category policy, and a temporary SQLite "
        "database with 30-day retention and an explicit grant for `demo_001` and `support_summary`. Reply checks ran "
        "after timing. Direct replies matched the fixed mock response. Gateway calls returned HTTP 200 and a valid "
        "assistant response schema. The run retained every integer-nanosecond sample from `perf_counter_ns()`.",
        "## Steady-state latency\n\n"
        "Overall median and nearest-rank p95 use the complete raw sample from each configuration. "
        "The p95 is the 1,140th sorted observation. Display units are milliseconds.\n\n" + table(
            ("Configuration", "Warm-up", "Measured", "Median (ms)", "p95 (ms)", "Failed calls", "Zero durations"), overall_rows,
        ),
        "### Per-pass median / p95 (ms)\n\n" + table(
            ("Pass", *(LABELS[mode] for mode in CONFIGURATIONS)),
            [(index, *values) for index, values in enumerate(zip(*pass_columns, strict=True), 1)],
        ),
        "## Startup observations\n\n"
        "Gateway startup times entering the TestClient context until the application lifespan is ready, including "
        "SQLite initialization. It excludes client construction, the consent grant, shutdown, and OS process startup. "
        "Hybrid startup includes recognizer initialization, timed separately around the loader call, including its "
        "startup check. The table shows individual observations.\n\n" + table(
            ("Configuration", "Gateway startup (ms)", "Observations", "Recognizer initialization (ms)", "Observations"), startup_rows,
        ),
        "## Limits\n\n"
        "Results apply to this native machine, environment and synthetic development workload. They measure a local "
        "mock and sequential in-process requests. Production network latency, external LLMs and concurrent workloads "
        "are outside the measurement. Differences from the direct baseline include TestClient, framework and consent "
        "costs alongside detector and transformation work.",
    ]
    return "\n\n".join(sections) + "\n"


def cli() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="New Markdown report, default evaluation/results/latency.md")
    parser.add_argument("--worker", choices=CONFIGURATIONS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker and args.output:
        parser.error("benchmark workers do not write reports")
    output = args.output or ROOT / "results" / "latency.md"
    if not args.worker and (output.suffix != ".md" or os.path.lexists(output) or not output.parent.is_dir()):
        parser.error("report output must be a new .md file in an existing directory")
    try:
        if args.worker:
            print(json.dumps(collect(args.worker)))
            return
        environment = environment_details()
        command = [os.path.relpath(sys.executable, ROOT.parent), "-m", "evaluation.benchmark_latency"]
        if args.output:
            command.extend(("--output", os.path.relpath(output.resolve(), ROOT.parent)))
        runs = [run_worker(mode) for mode in CONFIGURATIONS]
        report = render_report(runs, environment, shlex.join(command))
        with output.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(report)
    except (OSError, PackageNotFoundError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Benchmark failed: {error}\n")


if __name__ == "__main__":
    cli()
